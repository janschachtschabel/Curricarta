"""The job align.choose (app/pipeline/n2_choose.py; plan M3c C4): the model chooses among the entries of the
cases the rules left open, each asked once a model and question. A model stands in (FunctionModel). Every
entry is invented."""

import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.alignment_lookup import due_sources
from app.db.alignments import AlignmentRow, alignments_of
from app.db.authority import Relation, active_release
from app.db.introductions import introductions_of
from app.domain.alignment import source_hash, target_iri
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.queue import account_lane, enqueue
from app.jobs.worker import Worker
from app.pipeline import n2_batches
from app.pipeline.alignment import ALIGNMENT_KEY, CHOOSE_KIND
from app.pipeline.prompts import n2
from app.usage.admission import MODEL_JOB_KINDS
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV
from tests.db.occupation_rows import FALTER, KNICKER, an_occupation, directory, of_esco
from tests.db.test_authority_search import entry, iri, load, skill
from tests.pipeline.n1_link_support import a_plan_of, sync
from tests.pipeline.n1_support import n1_context
from tests.pipeline.n2_support import (
    Chooser,
    choice,
    chosen,
    counted,
    first,
    homonyms,
    none_fits,
    noted,
    ruled,
)
from tests.pipeline.test_run import rows, setup
from tests.usage.test_admission import an_account

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures

FILM, KUNST = target_iri("wikidata", "Q900000001"), target_iri("wikidata", "Q900000002")
CONFIRMED = {"review_status_iri": CV + "rev_confirmed", "reviewed_by_role": "redaktion", "revision": 2}
REJECTED = CONFIRMED | {"review_status_iri": CV + "rev_rejected"}
ContextOf = Callable[[Any], JobContext]


@pytest.fixture
def db(setup: Any) -> psycopg.AsyncConnection:
    connection: psycopg.AsyncConnection = setup[1]
    return connection


@pytest.fixture
def context_of(setup: Any, tmp_path: Path, database_url: str) -> ContextOf:
    """The worker's context with this model."""
    return lambda model: n1_context(setup[0], tmp_path, model, database_url)


async def of(db: psycopg.AsyncConnection, concept: uuid.UUID) -> list[AlignmentRow]:
    return (await alignments_of(db, [concept]))[concept]


async def targets(db: psycopg.AsyncConnection, concept: uuid.UUID) -> list[str]:
    return [row.target_iri for row in await of(db, concept)]


def rename(sync: psycopg.Connection, concept: uuid.UUID, label: str) -> None:
    sync.execute(
        "UPDATE concept SET pref_label = %s, label_key = %s WHERE id = %s", (label, label.casefold(), concept)
    )


def meanwhile(model: Chooser, change: Callable[[], object]) -> Any:
    """The model, during whose first answer ``change`` is made."""

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not model.asked:
            change()
        return model(messages, info)

    return answer


async def test_the_model_chooses_among_the_candidates_of_an_open_case(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(lambda asked: choice(asked, 2, "broadMatch"))
    context = context_of(model)
    [concept] = await homonyms(db, sync, context, "Folge")

    ended, result = await chosen(db, context)

    assert (ended, counted(result), result["cases"], result["dropped"]) == ("done", {"chosen": 1}, 1, 0)
    assert [each.candidates for [each] in model.asked] == [("Folge (Film)", "Folge (Kunst)")]
    [row] = await of(db, concept)
    [(run, llm, prompt, raw)] = await rows(
        db, "SELECT id, model, prompt_version, raw_response_key FROM alignment_run WHERE model IS NOT NULL"
    )
    # an item is always close, whatever the answer says
    assert (row.target_iri, row.target_label, row.relation) == (KUNST, "Folge (Kunst)", CV + "rel_closeMatch")
    assert (row.origin, row.method, row.rule_id) == (CV + "orig_model", CV + "meth_llmChoice", None)
    assert (row.review_status, float(row.confidence or 0), row.candidate_rank, row.source_hash) == (
        CV + "rev_proposed", 0.7, 2, source_hash("Folge", ""),
    )  # fmt: skip
    assert await rows(db, "SELECT DISTINCT run_id FROM alignment") == [(run,)]
    assert (llm, prompt, raw) == ("gpt-6-luna", "n2/2", f"runs/{run}/n2")
    assert await context.storage.exists(f"runs/{run}/n2/1.json")
    [(progress,)] = await rows(db, "SELECT progress FROM job WHERE kind = %s", CHOOSE_KIND)
    assert progress == {"code": "align_choose", "params": {"done": 1, "total": 1}}


async def test_a_skill_keeps_the_relation_named_and_a_late_candidate_is_doubtful(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(lambda asked: choice(asked, 4, "narrowMatch"))
    context = context_of(model)
    content = add_concept(sync, None, "Reihe")
    concept = add_competency(sync, None, content, pref_label="Reihen erfinden", label_key="reihen erfinden")
    # an occupation is no skill
    others = [skill(9, "Reihen erfinden als Beruf", kind="occupation")]
    skills = [skill(number, f"erfundene Reihen ordnen {'x' * number}") for number in range(1, 5)]
    await load(db, "esco", *skills, *others)
    await ruled(db, context)

    assert (await chosen(db, context))[0] == "done"

    [[asked]] = model.asked
    assert len(asked.candidates) == 4
    [row] = await of(db, concept)
    assert (row.system, row.relation, float(row.confidence or 0), row.candidate_rank) == (
        "esco", CV + "rel_narrowMatch", 0.5, 4,
    )  # fmt: skip
    assert row.target_label == asked.candidates[3]


async def test_a_case_is_told_with_all_that_tells_it_from_others(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    [concept] = await homonyms(db, sync, context, "Folge")
    broader, proposal = add_concept(sync, None, "Analysis"), add_concept(sync, None, "Zusammengelegtes")
    merge(sync, proposal, broader, uuid.uuid4())
    sync.execute("UPDATE concept SET definition = 'Erfundene\nDefinition.' WHERE id = %s", (concept,))
    sync.execute("INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (concept, proposal))
    for label, language, role in (
        ("Abfolge", "de", "alt"),
        ("Sequence", "en", "alt"),
        ("Alt", "de", "hidden"),
    ):
        sync.execute(
            "INSERT INTO concept_label (concept_id, label, language, label_key, role)"
            " VALUES (%s, %s, %s, %s, %s)",
            (concept, label, language, label.casefold(), role),
        )

    await chosen(db, context)

    [[asked]] = model.asked
    assert asked.beside == "Alternativen: Abfolge\nOberbegriff: Analysis\nDefinition: Erfundene Definition.\n"


async def test_no_id_and_no_document_s_words_are_told(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    document = await a_plan_of(db, "Geheimer Wortlaut")
    [concept] = await homonyms(db, sync, context, "Folge")
    # a document's proposal is broader than the concept: its label is that document's
    proposal = add_concept(sync, document.id, "Vorschlag des Dokuments")
    sync.execute("INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (concept, proposal))
    competency = add_competency(sync, None, concept, pref_label="Folgen bilden", label_key="folgen bilden")
    await load(db, "esco", skill(1, "erfundene Folgen ordnen", description="Erfunden."))
    await ruled(db, context)

    await chosen(db, context)

    assert sorted(model.labels) == [["Folge"], ["Folgen bilden"]]
    told = "\n".join(model.prompts)
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", told)
    assert not re.search(r"https?:|Q\d", told)
    assert "Geheimer" not in told and "Vorschlag" not in told
    assert await targets(db, competency) == [iri(1)]


async def test_none_fits_is_not_asked_again(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(none_fits)
    context = context_of(model)
    [concept] = await homonyms(db, sync, context, "Folge")

    assert counted((await chosen(db, context))[1]) == {"none": 1}
    ended, result = await chosen(db, context)

    assert (ended, result["cases"], counted(result)) == ("done", 0, {})
    assert (model.labels, await of(db, concept)) == ([["Folge"]], [])
    assert await noted(db, concept) == ("open", "gpt-6-luna", "n2/2")


async def test_another_prompt_asks_again(
    db: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    context_of: ContextOf,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # what the model said before and nobody has seen gives way to what it says now
    context = context_of(Chooser())
    chosen_anew, given_up = await homonyms(db, sync, context, "Folge", "Reihe")
    await chosen(db, context)
    assert await targets(db, chosen_anew) == [FILM]
    monkeypatch.setattr(n2, "PROMPT_VERSION", "n2/another")
    again = Chooser(lambda asked: choice(asked, 2) if asked.label == "Folge" else choice(asked))

    assert counted((await chosen(db, context_of(again)))[1]) == {"chosen": 1, "none": 1}

    assert sorted(again.labels[0]) == ["Folge", "Reihe"]
    assert (await targets(db, chosen_anew), await targets(db, given_up)) == ([KUNST], [])


async def test_the_candidates_are_told_with_their_introductions(
    db: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    context_of: ContextOf,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    model = Chooser(lambda asked: choice(asked, 2))
    context = context_of(model)
    concept, _ = await homonyms(db, sync, context, "Folge", "Reihe")
    said = {"Q900000002": "Eine Folge ist erfundene Kunst.", "Q900000099": "Niemand fragte danach."}
    await load(
        db, "wikipedia",
        *(entry(item, "Ein Artikel", kind="article", description=text) for item, text in said.items()),
    )  # fmt: skip
    asked: list[list[str]] = []

    async def looked_up(connection: psycopg.AsyncConnection, items: Any) -> Any:
        asked.append(sorted(items))
        return await introductions_of(connection, items)

    monkeypatch.setattr(n2_batches, "introductions_of", looked_up)

    with caplog.at_level("DEBUG"):
        await chosen(db, context)

    # by the item and not by the article's title, which may be another by now
    [request] = model.asked
    assert {each.label: each.candidates for each in request} == {
        "Folge": ("Folge (Film)", "Folge (Kunst) — Eine Folge ist erfundene Kunst."),
        "Reihe": ("Reihe (Film)", "Reihe (Kunst)"),
    }
    # one look for the request, whatever its cases
    assert asked == [[f"Q90000000{number}" for number in range(1, 5)]]
    [row] = await of(db, concept)
    assert row.target_label == "Folge (Kunst)"
    assert "erfundene Kunst" not in caplog.text
    assert "erfundene Kunst" not in str(await rows(db, "SELECT to_jsonb(a) FROM alignment a"))


async def test_new_introductions_alone_ask_nothing_again(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(none_fits)
    context = context_of(model)
    await homonyms(db, sync, context, "Folge")
    await chosen(db, context)
    await load(db, "wikipedia", entry("Q900000001", "Folge", kind="article", description="Erfunden."))
    await ruled(db, context)

    assert (await chosen(db, context))[1]["cases"] == 0
    assert len(model.asked) == 1


async def test_a_new_release_alone_does_not(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(none_fits)
    context = context_of(model)
    [concept] = await homonyms(db, sync, context, "Folge")
    await chosen(db, context)
    titles = [entry(f"Q90000000{number}", f"Folge ({number})") for number in range(1, 5)]
    await load(db, "wikidata", *titles, version="2")
    await ruled(db, context)

    assert (await chosen(db, context))[1]["cases"] == 0
    assert len(model.asked) == 1

    # another label is another case, once the rules have looked it up
    rename(sync, concept, "die Folge")
    assert (await chosen(db, context))[1]["cases"] == 0
    await ruled(db, context)
    assert (await chosen(db, context))[1]["cases"] == 1


async def test_a_concept_renamed_while_the_model_answers_keeps_no_choice(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    concept, other = await homonyms(db, sync, context_of(model), "Folge", "Reihe")

    answer = meanwhile(model, lambda: rename(sync, concept, "Abfolge"))
    ended, result = await chosen(db, context_of(answer))

    assert (ended, counted(result)) == ("done", {"chosen": 1, "changed": 1})
    assert (await of(db, concept), len(await of(db, other))) == ([], 1)
    assert await noted(db, concept) == ("open", None, None)


@pytest.mark.parametrize("what", ["closed", "looked_up", "confirmed", "merged", "rejected", "gone"])
async def test_what_became_otherwise_while_the_model_answers_stays_so(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf, what: str
) -> None:
    model = Chooser()
    context = context_of(model)
    [concept] = await homonyms(db, sync, context, "Folge")
    target = add_concept(sync, None, "Ziel")

    def change() -> None:
        if what == "closed":  # by an editor: no entry fits
            sync.execute("UPDATE alignment_lookup SET outcome = 'none' WHERE source_id = %s", (concept,))
        elif what == "looked_up":  # renamed, and open under its new label too
            rename(sync, concept, "Abfolge")
            sync.execute("UPDATE alignment_lookup SET source_hash = %s", (source_hash("Abfolge", ""),))
        elif what == "confirmed":  # another entry than the model's
            add_alignment(sync, concept, target_iri=KUNST, **CONFIRMED)
        elif what == "merged":
            merge(sync, concept, target, uuid.uuid4())
        elif what == "rejected":
            add_alignment(sync, concept, target_iri=FILM, **REJECTED)
        else:
            sync.execute("DELETE FROM authority_label WHERE entry_id = 'Q900000001'")
            sync.execute("DELETE FROM authority_entry WHERE id = 'Q900000001'")

    before = {"confirmed": [KUNST], "rejected": [FILM]}.get(what, [])
    ended, result = await chosen(db, context_of(meanwhile(model, change)))

    kind = "candidate_gone" if what in ("rejected", "gone") else "changed"
    assert (ended, counted(result)) == ("done", {kind: 1})
    assert await rows(db, "SELECT target_iri FROM alignment") == [(each,) for each in before]
    assert (await noted(db, concept))[1:] == (None, None)
    if kind == "candidate_gone":  # asked again, without it
        assert counted((await chosen(db, context))[1]) == {"chosen": 1}
        assert model.asked[-1][0].candidates == ("Folge (Kunst)",)


async def test_what_a_person_decided_is_not_asked_or_offered(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser(none_fits)
    context = context_of(model)
    settled, refused, all_refused = await homonyms(db, sync, context, "Folge", "Reihe", "Kette")
    add_alignment(sync, settled, target_iri=target_iri("wikidata", "Q900000009"), **CONFIRMED)
    # decided on for a concept merged into it
    merged = add_concept(sync, None, "Serie")
    add_alignment(sync, merged, target_iri=target_iri("wikidata", "Q900000003"), **REJECTED)
    merge(sync, merged, refused, uuid.uuid4())
    for number in (5, 6):
        add_alignment(sync, all_refused, target_iri=target_iri("wikidata", f"Q90000000{number}"), **REJECTED)

    _, result = await chosen(db, context)

    assert counted(result) == {"none": 1, "no_candidate": 1}
    assert [(each.label, each.candidates) for [each] in model.asked] == [("Reihe", ("Reihe (Kunst)",))]


async def test_of_many_titles_forty_are_offered_and_no_page_of_homonyms(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    concept = add_concept(sync, None, "Folge")
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, language, label_key, role)"
        " VALUES (%s, 'Abfolge', 'de', 'abfolge', 'alt')",
        (concept,),
    )
    many = [entry(f"Q9{number:08}", f"Folge ({number:02})") for number in range(50)]
    own = entry("Q900000098", "Folge (Begriffsklärung)", ambiguous=True)
    others = [entry("Q900000099", "Abfolge"), entry("Q900000097", "Folge"), entry("Q900000096", "Die Folge")]
    await load(db, "wikidata", *many, own, *others)
    await ruled(db, context)

    await chosen(db, context)

    [[asked]] = model.asked
    # the concept's very name first, then the best of each of its names in turn
    assert asked.candidates[:4] == ("Folge", "Die Folge", "Abfolge", "Folge (00)")
    assert len(set(asked.candidates)) == len(asked.candidates) == 40


async def test_a_page_of_homonyms_is_no_candidate_and_a_label_not_looked_up_is_not_asked(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    add_concept(sync, None, "Folge")
    renamed = add_concept(sync, None, "Reihe")
    await load(
        db, "wikidata", entry("Q900000001", "Folge", ambiguous=True), entry("Q900000002", "Folge (Film)"),
        entry("Q900000003", "Reihe (Film)"), entry("Q900000004", "Reihe (Kunst)"),
    )  # fmt: skip
    await ruled(db, context)
    rename(sync, renamed, "die Reihe")

    assert (await chosen(db, context))[1]["cases"] == 1

    assert [each.candidates for [each] in model.asked] == [("Folge (Film)",)]


async def test_ten_cases_go_into_a_request(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    await homonyms(db, sync, context, *(f"Folge {number:02}" for number in range(12)))

    assert counted((await chosen(db, context))[1]) == {"chosen": 12}

    assert [len(request) for request in model.asked] == [10, 2]


async def test_the_starter_s_account_is_charged(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    context = context_of(Chooser())
    await homonyms(db, sync, context, "Folge")
    account = await an_account(db)

    await chosen(db, context, account)

    assert await rows(
        db,
        "SELECT u.account_id, u.purpose FROM llm_usage u"
        " JOIN alignment_run r ON r.id = u.run_id AND r.job_id = u.job_id",
    ) == [(account, "n2.choose")]


@pytest.mark.parametrize("candidate", [1, None])
async def test_the_gnd_is_due_after_an_item_is_chosen(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf, candidate: int | None
) -> None:
    context = context_of(Chooser(lambda asked: choice(asked, candidate)))
    await load(db, "gnd", entry("900000001", "Filmfolge", kind="subject", same_as="Q900000001"))
    [concept] = await homonyms(db, sync, context, "Folge")

    await chosen(db, context)

    left = await rows(db, "SELECT count(*) FROM alignment_lookup WHERE system = 'gnd'")
    assert left == [(0 if candidate else 1,)]
    await ruled(db, context)
    record = target_iri("gnd", "900000001")
    assert (record in await targets(db, concept)) is (candidate is not None)


async def test_a_case_of_the_gnd_is_not_asked(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry("Q900000009", "Anderes"))
    await load(db, "gnd", *(entry(f"90000000{n}", "Folge", kind="subject") for n in (1, 2)))
    await ruled(db, context)
    assert await rows(db, "SELECT outcome FROM alignment_lookup WHERE system = 'gnd'") == [("open",)]

    assert (await chosen(db, context))[1]["cases"] == 0
    assert model.asked == []


async def test_a_worker_of_another_model_than_the_start_was_counted_for_asks_nothing(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    await homonyms(db, sync, context, "Folge")
    assert context.llm is not None
    account = await an_account(db)

    ended = await chosen(db, context, account, payload={"model": "another-model"})

    assert (ended, model.asked) == (("other_model", {}), [])
    assert await rows(db, "SELECT count(*) FROM usage_reservation") == [(0,)]
    # as it is after both have the same name
    assert (await chosen(db, context, account, payload={"model": context.llm.openai_model}))[0] == "done"
    assert len(model.asked) == 1


async def test_without_the_authority_data_no_model_is_asked(
    db: psycopg.AsyncConnection, context_of: ContextOf
) -> None:
    await load(db, "gnd", entry("900000001", "Folge", kind="subject"))

    assert await chosen(db, context_of(Chooser())) == ("authority_not_loaded", {})


async def test_a_job_that_waited_when_the_switch_went_off_ends_locked(
    setup: Any, tmp_path: Path, database_url: str, sync: psycopg.Connection
) -> None:
    pool, db = setup
    model = Chooser()
    await homonyms(db, sync, n1_context(pool, tmp_path, model, database_url), "Folge")
    lane = account_lane(await an_account(db))
    job = await enqueue(db, CHOOSE_KIND, lane, unique_key=ALIGNMENT_KEY)
    handlers = make_handlers(n1_context(pool, tmp_path, model, database_url, interpretation_enabled=False))

    assert await Worker(pool, {CHOOSE_KIND: handlers[CHOOSE_KIND]}, owner="w1").run_once() is True

    assert await rows(db, "SELECT status, error->>'code' FROM job WHERE id = %s", job) == [
        ("failed", "interpretation_locked")
    ]
    assert model.asked == []


def test_the_choice_is_a_model_job() -> None:
    assert CHOOSE_KIND in MODEL_JOB_KINDS
    assert n2_batches.CASES_PER_REQUEST == 10


async def test_a_choice_the_model_made_before_stands_once(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    # as after another proposal of the concept was decided on, and its case was opened again
    context = context_of(Chooser(first))
    [concept] = await homonyms(db, sync, context, "Folge")
    await chosen(db, context)
    [before] = await of(db, concept)
    sync.execute("UPDATE alignment_lookup SET asked_model = NULL, asked_prompt = NULL")

    await chosen(db, context)

    assert await of(db, concept) == [before]


async def test_no_more_than_forty_occupations_are_offered(
    db: psycopg.AsyncConnection, context_of: ContextOf
) -> None:
    await directory(db, FALTER, key=(Relation("99998", "9998", 1),))
    await an_occupation(db)
    await load(db, "esco", *(of_esco(number, f"Wart {number}") for number in range(1, 43)))
    model = Chooser()
    context = context_of(model)
    await ruled(db, context)

    await chosen(db, context)

    [[asked]] = model.asked
    assert len(asked.candidates) == 40
    release = await active_release(db, "esco")
    assert release is not None
    await db.execute("DELETE FROM alignment")
    await db.execute("DELETE FROM alignment_lookup")
    sources = await due_sources(db, "esco", release.id, after=None, limit=9)
    [offered] = await n2_batches.candidates_of(db, "esco", sources)  # as the quality report asks, too
    assert len(offered) == 40


async def test_the_model_chooses_among_the_occupations_of_the_groups(
    db: psycopg.AsyncConnection, context_of: ContextOf, sync: psycopg.Connection
) -> None:
    await directory(db, FALTER, KNICKER, key=(Relation("99998", "9998", 1), Relation("99999", "9997", 1)))
    falter, knicker = await an_occupation(db), await an_occupation(db, KNICKER)
    competency = add_competency(sync, None, add_concept(sync, None, "Folge"), pref_label="Funkeln ordnen")
    await load(
        db, "esco", skill(1, "Funkeln erfinden"), of_esco(2, "Funkelwart"), of_esco(3, "Schimmerwart"),
        of_esco(4, "Lampenwart", group="9997"),
    )  # fmt: skip
    # the one entry of the other's group is turned down: nothing to ask about
    add_alignment(sync, knicker, system="esco", target_iri=iri(4, "occupation"), **REJECTED)
    model = Chooser()
    context = context_of(model)
    await ruled(db, context)

    ended, result = await chosen(db, context)

    assert (ended, counted(result)) == ("done", {"chosen": 2, "no_candidate": 1})
    # apart from the competencies, each told what its candidates are
    assert model.labels == [["Funkeln ordnen"], ["Glimmerfalter/in"]]
    assert ["Berufe aus ESCO" in prompt for prompt in model.prompts] == [False, True]
    [asked] = model.asked[1]
    assert set(asked.candidates) == {"Funkelwart", "Schimmerwart"}
    [row] = await of(db, falter)
    assert (row.target_label, row.origin, row.candidate_rank) == (asked.candidates[0], CV + "orig_model", 1)
    assert await targets(db, competency) == [iri(1)]
