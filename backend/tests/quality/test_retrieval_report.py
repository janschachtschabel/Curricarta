"""The report on the candidate search (app/quality/retrieval_report.py; plan M3b I1): recall and nDCG of a
fresh search, held against the links people set or confirmed, and the verbs no lemma of the list is known
for."""

import math
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, get_args

import psycopg
import pytest

from app.db.candidates import Variant
from app.db.concept_by_hand import link_by_label
from app.db.concept_links import Holder
from app.db.interpretation_review import set_link
from app.db.nodes import write_subtree
from app.domain.concepts import label_key
from app.domain.wording import text_hash
from app.embedding.base import MOZ
from app.quality.retrieval_report import Refused, main, ndcg_at, printed, recall_at, retrieval_report
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, add_conversion, add_document, add_node, add_run, add_statement
from tests.db.test_candidates import embed, name
from tests.db.test_editing import document, one
from tests.db.test_nodes import connection, node, statement, url
from tests.support import kept_logging, without_settings_variables

__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

CONFIRMED, REJECTED = CV + "rev_confirmed", CV + "rev_rejected"
BY_HAND = {"review_status_iri": CONFIRMED, "origin_iri": CV + "orig_human", "method_iri": CV + "meth_manual"}
MADE_BY_HAND = {"origin_iri": CV + "orig_human", "method_iri": CV + "meth_manual"}  # the concept itself
AT_ONCE = {"created_at": datetime(2026, 12, 1, tzinfo=UTC)}  # a concept and the link it was proposed for
WORDING = "Sie messen."
FREE, PROPOSAL = "free search", "proposal confirmed"
SAME = ", same label"
DASH = "\N{EN DASH}"


def test_recall_of_a_hand_reckoned_list() -> None:
    assert recall_at([1, 40, 41, None], 40) == 0.5


def test_ndcg_of_a_hand_reckoned_list() -> None:
    first = (1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3))  # two sought, at 1 and 3
    second = 0.0  # one sought, at 3, past k = 2 ...
    assert ndcg_at([[True, False, True]], [2], 3) == pytest.approx(first)
    assert ndcg_at([[False, False, True]], [1], 2) == second
    assert ndcg_at([[True, False, True], [False]], [2, 1], 3) == pytest.approx(first / 2)
    # three sought, k = 2: the best list there is holds two
    assert ndcg_at([[True, True]], [3], 2) == pytest.approx(1.0)


def test_no_judgement_is_no_rate() -> None:
    assert math.isnan(recall_at([], 40))
    assert math.isnan(ndcg_at([], [], 10))


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
async def holder(connection: psycopg.AsyncConnection, document: Any) -> uuid.UUID:
    """The document's statement."""
    await write_subtree(connection, document.id, node(statements=(statement(WORDING),)))
    (found,) = await one(connection, "SELECT id FROM statement WHERE verbatim = %s", WORDING)
    assert isinstance(found, uuid.UUID)
    return found


def says(
    sync: psycopg.Connection, document: Any, statement_id: uuid.UUID, object_text: str, **columns: Any
) -> uuid.UUID:
    """A decomposition of the statement whose object reads so, behind those it has."""
    (place,) = sync.execute("SELECT count(*) + 1 FROM decomposition").fetchone() or (1,)
    values = {"object_text": object_text, "position": place, "text_hash": text_hash(WORDING)} | columns
    return add_decomposition(sync, document.id, statement_id, **values)


def linked(
    sync: psycopg.Connection, document: Any, decomposition: uuid.UUID, concept: uuid.UUID, **columns: Any
) -> None:
    values = {"review_status_iri": CONFIRMED, "text_hash": text_hash(WORDING)} | columns
    add_link(sync, document.id, "decomposition_id", decomposition, concept, **values)


async def rates(connection: psycopg.AsyncConnection, document: Any, variant: Variant = "text") -> Any:
    """The variant's groups that hold a judgement: judgements, recall, texts, nDCG."""
    made = await retrieval_report(connection, [document.id])
    return {
        group: (rate.judged, round(rate.recall, 3), rate.texts, round(rate.ndcg, 3))
        for (of, group), rate in made.rates.items() if of == variant and rate.judged
    }  # fmt: skip


@pytest.mark.pg
@pytest.mark.anyio
class TestJudgements:
    async def test_a_confirmed_proposal_counts_apart_from_a_free_search(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        proposed, sought, missed = (
            add_concept(sync, None, label) for label in ("Zahl", "Magnetfeld", "Unauffindbares")
        )
        both = says(sync, document, holder, "Primzahlen und das Magnetfeld")
        linked(sync, document, both, proposed, candidate_rank=1)
        # chosen by hand after it was proposed: its method says so, whatever rank it had
        linked(sync, document, both, sought, **BY_HAND, candidate_rank=2)
        linked(sync, document, says(sync, document, holder, "etwas anderes"), missed, **BY_HAND)

        assert (await retrieval_report(connection, [document.id])).offered_before == 1
        assert await rates(connection, document) == {
            # of a text's concepts the other group's are left out: neither is the worse for the other
            FREE: (2, 0.5, 2, 0.5),
            PROPOSAL: (1, 1.0, 1, 1.0),
        }

    async def test_a_concept_a_person_proposed_for_the_text_was_not_found_by_a_search(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        own = add_concept(sync, document.id, "Hebel", **MADE_BY_HAND, **AT_ONCE)
        general = add_concept(sync, None, "Wippe", **MADE_BY_HAND, **AT_ONCE)
        sought = add_concept(sync, None, "Schaukel")
        linked(sync, document, says(sync, document, holder, "ein Hebel"), own, **BY_HAND, **AT_ONCE)
        both = says(sync, document, holder, "Wippe und Schaukel am Platz")
        linked(sync, document, both, general, **BY_HAND, **AT_ONCE)
        linked(sync, document, both, sought, **BY_HAND)

        made = await retrieval_report(connection, [document.id])

        assert (made.by_hand, made.left_out, made.texts, made.holders, made.concepts) == (2, 0, 1, 1, 1)
        # nor does it stand in the way of the one sought beside it
        assert await rates(connection, document) == {FREE: (1, 1.0, 1, 1.0)}
        assert "to concepts proposed by hand: 2" in printed(made)

    async def test_a_person_s_word_on_what_a_run_proposed_is_a_judgement(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        run = add_run(sync, document.id)
        # renamed by the editors, a run's concept reads as a person's but for its run; a link may be older
        # than what it names now, as where that was merged
        renamed = add_concept(sync, None, "Hebel", run_id=run, **MADE_BY_HAND, **AT_ONCE)
        by_hand = add_concept(sync, None, "Wippe", **MADE_BY_HAND, **AT_ONCE)
        linked(sync, document, says(sync, document, holder, "am Hebel"), renamed, **BY_HAND, **AT_ONCE)
        # the search had offered these two, whoever made the concept
        linked(
            sync,
            document,
            says(sync, document, holder, "auf der Wippe"),
            by_hand,
            candidate_rank=1,
            **AT_ONCE,
        )
        again = says(sync, document, holder, "eine Wippe")
        linked(sync, document, again, by_hand, **BY_HAND, **AT_ONCE, candidate_rank=2)
        # and this one a rule, by its label
        linked(sync, document, says(sync, document, holder, "Wippe"), by_hand, **AT_ONCE)

        made = await retrieval_report(connection, [document.id])

        assert made.by_hand == 0
        assert await rates(connection, document) == {
            FREE: (2, 1.0, 2, 1.0),
            PROPOSAL: (1, 1.0, 1, 1.0),
            PROPOSAL + SAME: (1, 1.0, 1, 1.0),
        }

    async def test_who_finds_later_what_a_person_proposed_has_searched(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        first = Holder("decomposition", says(sync, document, holder, "ein Hebel"))
        await link_by_label(connection, document.id, first, "Hebel", replaces=None)
        (concept,) = await one(connection, "SELECT id FROM concept WHERE pref_label = 'Hebel'")
        later = Holder("decomposition", says(sync, document, holder, "am Hebel ziehen"))
        await set_link(connection, document.id, later, concept, replaces=None)

        made = await retrieval_report(connection, [document.id])

        assert (made.by_hand, made.texts) == (1, 1)
        assert await rates(connection, document) == {FREE: (1, 1.0, 1, 1.0)}

    async def test_in_a_draft_copy_the_links_taken_over_to_a_proposal_are_all_left_out(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        # the copy's proposals are made anew, the links keep their time: which was made with which is not told
        concept = add_concept(sync, document.id, "Hebel", **MADE_BY_HAND)
        linked(sync, document, says(sync, document, holder, "ein Hebel"), concept, **BY_HAND, **AT_ONCE)
        # what no person proposed or changed is told by that
        untouched = add_concept(sync, document.id, "Magnetfeld")
        linked(
            sync, document, says(sync, document, holder, "das Magnetfeld"), untouched, **BY_HAND, **AT_ONCE
        )

        made = await retrieval_report(connection, [document.id])

        assert (made.by_hand, made.texts) == (1, 1)

    async def test_a_concept_made_by_hand_stays_so_once_merged(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        own = add_concept(sync, document.id, "Hebel", **MADE_BY_HAND, **AT_ONCE)
        target = add_concept(sync, None, "Hebelarm")
        linked(sync, document, says(sync, document, holder, "ein Hebel"), own, **BY_HAND, **AT_ONCE)
        merge(sync, own, target)

        made = await retrieval_report(connection, [document.id])

        assert (made.by_hand, made.texts) == (1, 0)

    async def test_a_label_the_text_reads_as_counts_apart(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        by_label, by_another = add_concept(sync, None, "Stromstärke"), add_concept(sync, None, "Spannung")
        name(sync, by_another, "elektrische Spannung")
        sync.execute(
            "UPDATE concept_label SET label_key = %s WHERE label = 'elektrische Spannung'",
            (label_key("elektrische Spannung"),),
        )
        linked(sync, document, says(sync, document, holder, "die Stromstärke"), by_label, **BY_HAND)
        linked(sync, document, says(sync, document, holder, "Elektrische Spannung"), by_another)

        assert await rates(connection, document) == {
            FREE + SAME: (1, 1.0, 1, 1.0),
            PROPOSAL + SAME: (1, 1.0, 1, 1.0),
        }

    async def test_a_merged_concept_counts_as_what_it_was_merged_into(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        first, second = add_concept(sync, None, "Stromfluss"), add_concept(sync, None, "Elektrischer Strom")
        text = says(sync, document, holder, "Stromfluss im Leiter")
        linked(sync, document, text, first)
        linked(sync, document, text, second, **BY_HAND)
        linked(sync, document, says(sync, document, holder, "am Stromfluss"), first)
        merge(sync, first, second)

        # of the first text one judgement: a person's own search goes before a confirmation
        assert await rates(connection, document) == {FREE: (1, 1.0, 1, 1.0), PROPOSAL: (1, 1.0, 1, 1.0)}

    async def test_what_people_did_not_say_yes_to_is_no_judgement(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        text = says(sync, document, holder, "Kräfte am Hebel")
        labels = ("Hebel", "Kraft", "Hebelgesetz")
        turned_down, open_, right = (add_concept(sync, None, label) for label in labels)
        linked(sync, document, text, turned_down, **BY_HAND | {"review_status_iri": REJECTED})
        linked(sync, document, text, open_, review_status_iri=CV + "rev_proposed")
        linked(sync, document, text, right)
        linked(sync, document, text, add_competency(sync, None, right), relation="expresses")

        found = await rates(connection, document)

        # the concept turned down stands first and is no hit
        assert list(found) == [PROPOSAL]
        assert found[PROPOSAL][:3] == (1, 1.0, 1)
        assert found[PROPOSAL][3] < 1

    async def test_a_judgement_that_holds_no_more_is_left_out_and_told(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        concept, gone = add_concept(sync, None, "Hebel"), add_concept(sync, document.id, "Wippe")
        reworded = text_hash("Sie maßen.")
        text = says(sync, document, holder, "Hebel und Wippe", text_hash=reworded)
        linked(sync, document, text, concept, text_hash=reworded)
        rejected = says(sync, document, holder, "ein Hebel", review_status_iri=REJECTED)
        linked(sync, document, rejected, concept)
        linked(sync, document, says(sync, document, holder, "eine Wippe am Spielplatz"), gone)
        sync.execute("UPDATE concept SET review_status_iri = %s WHERE id = %s", (REJECTED, gone))
        titled = await write_subtree(connection, document.id, node("fn_unit", original_title="Der Hebel"))
        values = {"text_hash": text_hash("Die Rolle"), "review_status_iri": CONFIRMED}  # its former title
        add_link(sync, document.id, "node_id", titled, concept, **values)
        turned_down = statement("Hebel", kind=CV + "kind_content", review_status=REJECTED)
        await write_subtree(connection, document.id, node(statements=(turned_down,)))
        (said,) = await one(connection, "SELECT id FROM statement WHERE verbatim = 'Hebel'")
        values = {"text_hash": text_hash("Hebel"), "review_status_iri": CONFIRMED}
        add_link(sync, document.id, "statement_id", said, concept, **values)

        made = await retrieval_report(connection, [document.id])

        assert (made.texts, made.left_out) == (0, 5)
        assert {rate.judged for rate in made.rates.values()} == {0}

    async def test_a_title_and_a_content_are_searched_by_their_own_text(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
    ) -> None:
        content = statement("Brechung an Linsen", kind=CV + "kind_content")
        titled = await write_subtree(
            connection,
            document.id,
            node("fn_unit", original_title="Farben des Lichts", statements=(content,)),
        )
        (said,) = await one(connection, "SELECT id FROM statement")
        colour, lens = add_concept(sync, None, "Farbe"), add_concept(sync, None, "Linse")
        values = {"review_status_iri": CONFIRMED}
        title_hash = text_hash("Farben des Lichts")
        add_link(sync, document.id, "node_id", titled, colour, text_hash=title_hash, **values)
        content_hash = text_hash("Brechung an Linsen")
        add_link(sync, document.id, "statement_id", said, lens, text_hash=content_hash, **values)

        assert await rates(connection, document) == {PROPOSAL: (2, 1.0, 2, 1.0)}

    async def test_the_vectors_are_those_of_the_model_as_it_stands(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        concept = add_concept(sync, None, "Magnetfeld")
        wordings = ("etwas Unsichtbares", "etwas Leises", "???")
        text, bare, signs = (says(sync, document, holder, said) for said in wordings)
        for each in (text, bare, signs):
            linked(sync, document, each, concept, **BY_HAND)
        version = MOZ.version
        embed(sync, text, document.id, "etwas Unsichtbares", (1.0, 0.0), version=version)
        embed(sync, concept, None, "Magnetfeld", (1.0, 0.1), version=version)
        embed(sync, bare, document.id, "ein früherer Wortlaut", (1.0, 0.0), version=version)

        embed(sync, signs, document.id, "???", None, version=version)  # the model knows nothing of it

        made = await retrieval_report(connection, [document.id])

        assert made.rates["text", FREE].recall == 0.0
        assert made.rates["moz", FREE].recall == pytest.approx(1 / 3)
        # so that nobody takes a model that never ran for a bad one
        assert made.with_vector == 1
        assert (made.concepts, made.concepts_with_vector) == (1, 1)

    async def test_what_reads_alike_is_one_text(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        one_choice, another = add_concept(sync, None, "Hebel"), add_concept(sync, None, "Unauffindbares")
        for wording, concept in (("am Hebel", one_choice), ("Am  Hebel", one_choice), ("am Hebel", another)):
            linked(sync, document, says(sync, document, holder, wording), concept, **BY_HAND)

        made = await retrieval_report(connection, [document.id])

        assert (made.texts, made.holders) == (1, 3)
        # both choices are right ones, and neither counts twice
        assert (await rates(connection, document))[FREE][:3] == (2, 0.5, 1)

    async def test_a_concept_confirmed_at_one_place_and_chosen_at_another_was_offered(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        concept = add_concept(sync, None, "Hebel")
        linked(sync, document, says(sync, document, holder, "am Hebel"), concept, candidate_rank=1)
        linked(sync, document, says(sync, document, holder, "am Hebel"), concept, **BY_HAND)

        made = await retrieval_report(connection, [document.id])

        assert (made.rates["text", FREE].judged, made.offered_before) == (1, 1)

    async def test_two_revisions_of_one_document_are_refused(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
    ) -> None:
        other = add_document(sync, add_conversion(sync, b"\x05" * 32), revision=2)
        sync.execute("UPDATE document SET iri = 'https://example.org/plan', frozen_at = now() WHERE id = %s",
                     (document.id,))  # fmt: skip
        sync.execute("UPDATE document SET iri = 'https://example.org/plan' WHERE id = %s", (other,))

        with pytest.raises(Refused, match="same_document"):
            await retrieval_report(connection, [document.id, other])
        assert (await retrieval_report(connection, [other])).documents == 1

    async def test_the_verbs_without_a_lemma_are_counted(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        for action, columns in (
            ("tüfteln", {}), ("Tüfteln", {}), ("wählen … aus", {}),
            ("beschreiben", {"operator_iri": OP + "beschreiben"}),
            ("raten", {"review_status_iri": REJECTED}),
            ("üben mit Frau Beispiel", {}),
        ):  # fmt: skip
            says(sync, document, holder, "etwas", action_text=action, **columns)

        made = await retrieval_report(connection, [document.id])

        assert list(made.verbs.items()) == [("tüfteln", 2), ("wählen … aus", 1)]
        assert made.other_actions == 1  # more than a verb: counted, its wording not told
        assert "Beispiel" not in printed(made)

    async def test_several_documents_are_one_report_each_searched_as_its_own(
        self, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, holder: uuid.UUID
    ) -> None:
        other = add_document(sync, add_conversion(sync, b"\x05" * 32))
        # another document's proposal is none of this one's candidates
        add_concept(sync, other, "Hebel")
        own = add_concept(sync, document.id, "Hebel")
        linked(sync, document, says(sync, document, holder, "am Hebel"), own)

        made = await retrieval_report(connection, [document.id, other, document.id])

        assert (made.documents, made.texts) == (2, 1)
        assert made.rates["text", PROPOSAL].recall == 1.0


@pytest.mark.pg
@pytest.mark.anyio
async def test_no_case_is_printed_as_a_dash(connection: psycopg.AsyncConnection, document: Any) -> None:
    told = printed(await retrieval_report(connection, [document.id]))

    rows = [
        line.split()
        for line in told.splitlines()
        if line.startswith(tuple(f"{each} " for each in get_args(Variant)))
    ]
    assert len(rows) == 3 * 4  # each variant with each group
    assert all(row[-4:] == ["0", DASH, "0", DASH] for row in rows)


@pytest.mark.pg
def test_the_report_writes_nothing(
    url: str, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    with psycopg.connect(url, autocommit=True) as sync:
        made = add_document(sync, add_conversion(sync))
        asked = add_decomposition(sync, made, add_statement(sync, made, add_node(sync, made)))
        planned = add_concept(sync, None, "Arbeit")
        add_link(sync, made, "decomposition_id", asked, planned, **BY_HAND)
        before = written(sync)
        with without_settings_variables(), kept_logging():
            monkeypatch.setenv("DATABASE_URL", url)
            done = [main([str(made)]), main([str(uuid.UUID(int=1))])]
        after = written(sync)

    told = capsysbinary.readouterr()
    assert done == [0, 1]
    assert "texts judged: 1," in told.out.decode()
    assert b"unknown_document" in told.err
    assert after == before


def written(sync: psycopg.Connection) -> dict[str, Any]:
    """Of each table its rows and the last transaction that wrote one."""
    tables = sync.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    return {
        table: sync.execute(f"SELECT count(*), max(xmin::text::bigint) FROM {table}").fetchone()  # noqa: S608
        for (table,) in tables
    }
