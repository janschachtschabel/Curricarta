"""The alignment of concepts to authority data through the API (app/api/alignments.py; plan M3c D2): the run
by rule started by the editors, one at a time over the whole service, how far it has come, and the entries
they look up. What they decide: test_alignment_decisions.py. Every entry is invented."""

import asyncio
import socket
import threading
from collections.abc import Coroutine
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import DEFAULT_MODEL, create_app
from app.db.authority import Entry, Source, replace_release
from app.db.candidates import SEARCHED_SIGNS
from app.domain.alignment import source_hash
from app.jobs.queue import enqueue
from app.pipeline.alignment import ALIGN_KIND, ALIGNMENT_KEY, CHOOSE_KIND
from app.pipeline.prompts import n2
from tests.api.interpreted import Interpreted, admin, editor, interpreting, made, refusal, stranger
from tests.api.test_documents import PUBLIC, an_account, client, end_job, rows, spend_all, url
from tests.api.test_sources_edit import until_waiting
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry
from tests.db.concept_rows import add_competency, add_concept
from tests.db.l1 import CV
from tests.db.test_authority_search import iri
from tests.support import lock_held, make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared

RUN = "/api/v1/alignments/run"
COUNTS = "/api/v1/alignments/counts"
FIRST, SECOND = "Q900000001", "Q900000002"
# What an article says of an item, and how every answer tells it: with its source and licence, as it is cited
SAID = "Eine Folge ist erfunden."
CITED = {
    "title": "Folge (Glimmer)", "text": SAID,
    "url": "https://de.wikipedia.org/wiki/Folge_%28Glimmer%29", "released_on": "2026-12-01",
    "license": "CC BY-SA 4.0", "license_url": "https://creativecommons.org/licenses/by-sa/4.0/deed.de",
}  # fmt: skip
MAX_IN_FLIGHT = make_settings().max_jobs_in_flight


def in_a_loop(doing: Coroutine[Any, Any, UUID]) -> UUID:
    return asyncio.run(doing, loop_factory=asyncio.SelectorEventLoop)


def load(url: str, source: Source, *entries: Entry, version: str = "2026-12-01") -> UUID:
    async def loaded() -> UUID:
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
            made = await replace_release(
                connection, source, version, date(2026, 12, 1), "0" * 64, entries, ()
            )
            return made.id

    return in_a_loop(loaded())


def start(client: TestClient, header: dict[str, str], model: Any = False) -> Any:
    return client.post(RUN, headers=header, json={"model": model})


def every_way(client: TestClient, header: dict[str, str], concept: UUID, alignment: UUID) -> list[Any]:
    at = f"/api/v1/concepts/{concept}/alignments"
    chosen = {"system": "wikidata", "entry_id": FIRST, "relation": CV + "rel_closeMatch", "revision": 1}
    return [
        start(client, header),
        start(client, header, True),
        client.get(RUN, headers=header),
        client.get(COUNTS, headers=header),
        client.get("/api/v1/alignments/review", headers=header),
        client.get("/api/v1/authority/wikidata", headers=header, params={"q": "Folge"}),
        client.post(
            f"/api/v1/alignments/{alignment}/review", headers=header,
            json={"status": "rejected", "revision": 1},
        ),
        client.post(at, headers=header, json=chosen),
        client.post(f"{at}/close", headers=header, json={"system": "wikidata", "revision": 1}),
    ]  # fmt: skip


def test_an_account_without_the_role_aligns_nothing(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    with psycopg.connect(url, autocommit=True) as connection:
        known, private = add_concept(connection, None), add_concept(connection, made.document, "Geheimes")
        alignment = add_alignment(connection, known)

    # one that is not there, one of theirs, a confirmed one: the same answer, before anything is read
    for concept, row in ((known, alignment), (private, alignment), (uuid4(), uuid4())):
        for answer in every_way(interpreting, made.header, concept, row):
            assert refusal(answer) == (403, "not_editor", {})
        for answer in every_way(interpreting, {}, concept, row):
            assert answer.status_code == 401
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]
    assert rows(url, "SELECT revision FROM alignment") == [(1,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action LIKE 'alignment%%'") == [(0,)]


def test_the_editors_start_a_run_by_rule(
    interpreting: TestClient, url: str, editor: dict[str, str], admin: dict[str, str]
) -> None:
    load(url, "gnd", entry("900000001", "Folge", kind="subject"))

    started = start(interpreting, editor)

    assert started.status_code == 202, started.text
    job = started.json()["job_id"]
    assert (started.json()["kind"], started.json()["status"]) == (ALIGN_KIND, "queued")
    assert rows(url, "SELECT j.unique_key FROM job j JOIN account a ON a.id::text = j.lane") == [
        (ALIGNMENT_KEY,)
    ]
    audited = "SELECT subject, details FROM audit_log WHERE action = 'alignment.start'"
    assert rows(url, audited) == [("alignments", {"job": job, "kind": ALIGN_KIND})]

    # of the whole service: whoever starts another is led to it
    other = an_account(url, "Zweite", ("redaktion",))[1]
    for header, named in ((editor, job), (admin, job), (other, None)):  # by its id where /jobs tells it, too
        again = start(interpreting, header)
        assert (again.status_code, again.json()["job_id"], again.json()["kind"]) == (200, named, ALIGN_KIND)
    end_job(url, job, "done")
    assert start(interpreting, admin).status_code == 202
    assert len(rows(url, audited)) == 2


def test_the_request_says_whether_a_model_is_asked(interpreting: TestClient, editor: dict[str, str]) -> None:
    for body in ({}, {"model": None}, {"model": False, "system": "gnd"}):
        refused = interpreting.post(RUN, headers=editor, json=body)
        assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")


def left_open(
    url: str, label: str, release: UUID, *, asked: str | None = None, content: UUID | None = None
) -> UUID:
    """A confirmed concept whose case the rules left open in Wikidata, ``asked`` the model that was asked; a
    competency of ``content`` in ESCO, where that is given."""
    with psycopg.connect(url, autocommit=True) as connection:
        if content is None:
            concept = add_concept(connection, None, label)
        else:
            concept = add_competency(connection, None, content, pref_label=label, label_key=label.casefold())
        connection.execute(
            "INSERT INTO alignment_lookup"
            " (source_id, system, source_hash, release_id, outcome, asked_model, asked_prompt)"
            " VALUES (%s, %s, %s, %s, 'open', %s, %s)",
            (
                concept, "wikidata" if content is None else "esco", source_hash(label, ""), release, asked,
                asked and n2.PROMPT_VERSION,
            ),
        )  # fmt: skip
    return concept


def test_the_editors_start_the_model_at_their_own_cost(interpreting: TestClient, url: str) -> None:
    left_open(url, "Folge", load(url, "wikidata", entry(FIRST, "Folge")))
    owner, header = an_account(url, "Redaktion", ("redaktion",))

    started = start(interpreting, header, True)

    assert (started.status_code, started.json()["kind"]) == (202, CHOOSE_KIND)
    job = started.json()["job_id"]
    # the job names the model the cases were counted for: a worker with another asks nothing
    assert rows(url, "SELECT id::text, kind, lane, unique_key, payload FROM job") == [
        (job, CHOOSE_KIND, str(owner), ALIGNMENT_KEY, {"model": DEFAULT_MODEL})
    ]
    audited = "SELECT subject, details FROM audit_log WHERE action = 'alignment.start'"
    assert rows(url, audited) == [("alignments", {"job": job, "kind": CHOOSE_KIND})]
    assert rows(url, "SELECT count(*) FROM rate_event") == [(1,)]


def test_the_model_is_admitted_as_every_job_that_asks_it(interpreting: TestClient, url: str) -> None:
    left_open(url, "Folge", load(url, "wikidata", entry(FIRST, "Folge")))
    poor, without = an_account(url, "Redaktion", ("redaktion",))
    spend_all(url, poor)
    busy, beside = an_account(url, "Zweite", ("redaktion",))
    for _ in range(MAX_IN_FLIGHT):
        waiting(url, "extract.run", str(busy), unique_key=None)

    assert refusal(start(interpreting, without, True)) == (403, "no_budget", {})
    refused = start(interpreting, beside, True)

    assert refusal(refused) == (429, "too_many_jobs", {})
    assert int(refused.headers["Retry-After"]) > 0
    assert rows(url, "SELECT count(*) FROM job WHERE kind = 'align.choose'") == [(0,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action = 'alignment.start'") == [(0,)]


def test_an_open_case_of_esco_alone_is_asked_about(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        content = add_concept(connection, None, "Folge")
    release = load(url, "esco", entry(iri(1), "Folgen erfinden", kind="skill"))
    left_open(url, "Folgen bilden", release, content=content)

    told = interpreting.get(COUNTS, headers=editor).json()

    assert [(each["system"], each["to_ask"]) for each in told] == [("wikidata", 0), ("gnd", 0), ("esco", 1)]
    assert start(interpreting, editor, True).status_code == 202


@pytest.mark.parametrize("starts_a_minute", [100, 1])
def test_a_second_start_at_the_limit_follows_the_first(
    url: str, tmp_path: Path, starts_a_minute: int
) -> None:
    left_open(url, "Folge", load(url, "wikidata", entry(FIRST, "Folge")))
    owner, header = an_account(url, "Redaktion", ("redaktion",))
    if starts_a_minute > 1:  # else the minute's limit refuses the second
        for _ in range(MAX_IN_FLIGHT - 1):
            waiting(url, "extract.run", str(owner), unique_key=None)
    settings = make_settings(
        database_url=url, storage_dir=tmp_path, interpretation_enabled=True,
        model_starts_per_minute=starts_a_minute,
    )  # fmt: skip
    answers: list[Any] = []
    with selector_client(create_app(settings), base_url=PUBLIC) as service:
        starting = [
            threading.Thread(target=lambda: answers.append(start(service, header, True))) for _ in range(2)
        ]
        # the one has made its job and waits to audit it, the other waits for the admission
        with lock_held(url, "LOCK TABLE audit_log IN SHARE ROW EXCLUSIVE MODE", at_most_s=30):
            for each in starting:
                each.start()
            until_waiting(url, 2)
        for each in starting:
            each.join(30)

    assert sorted(answer.status_code for answer in answers) == [200, 202]
    assert len({answer.json()["job_id"] for answer in answers}) == 1
    assert rows(url, "SELECT count(*) FROM job WHERE kind = 'align.choose'") == [(1,)]


def test_with_nothing_to_ask_the_model_no_job_is_made(interpreting: TestClient, url: str) -> None:
    load(url, "gnd", entry("900000001", "Folge", kind="subject"))
    owner, header = an_account(url, "Redaktion", ("redaktion",))
    spend_all(url, owner)  # said before the budget is looked at
    # the model is not asked about the GND
    assert refusal(start(interpreting, header, True)) == (409, "authority_not_loaded", {})
    release = load(url, "wikidata", entry(FIRST, "Folge"))
    assert refusal(start(interpreting, header, True)) == (409, "nothing_to_ask", {})
    left_open(url, "Folge", release, asked=DEFAULT_MODEL)

    assert refusal(start(interpreting, header, True)) == (409, "nothing_to_ask", {})

    assert rows(url, "SELECT count(*) FROM job") == [(0,)]
    left_open(url, "Reihe", release, asked="another-model")  # this one was never asked
    assert refusal(start(interpreting, header, True)) == (403, "no_budget", {})


def test_what_is_to_ask_goes_by_the_workers_model(url: str, tmp_path: Path, editor: dict[str, str]) -> None:
    left_open(url, "Folge", load(url, "wikidata", entry(FIRST, "Folge")), asked=DEFAULT_MODEL)
    settings = make_settings(database_url=url, storage_dir=tmp_path, interpretation_enabled=True)

    with selector_client(create_app(settings, model="another-model"), base_url=PUBLIC) as other:
        told = other.get(COUNTS, headers=editor).json()

        assert [each["to_ask"] for each in told] == [1, 0, 0]
        assert start(other, editor, True).status_code == 202


def test_a_start_by_rule_takes_no_model_admission(interpreting: TestClient, url: str) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    owner, header = an_account(url, "Redaktion", ("redaktion",))
    spend_all(url, owner)

    assert start(interpreting, header).status_code == 202

    assert rows(url, "SELECT count(*) FROM rate_event") == [(0,)]


def test_nothing_loaded_is_said_before_a_job_is_made(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    load(url, "kldb", entry("99999", "Erfinderei", kind="kldb"))  # no concept is aligned to it

    for model in (False, True):
        assert refusal(start(interpreting, editor, model)) == (409, "authority_not_loaded", {})

    assert rows(url, "SELECT count(*) FROM job") == [(0,)]
    assert interpreting.get(RUN, headers=editor).json()["closed"] == "authority_not_loaded"


def test_a_locked_interpretation_aligns_nothing(client: TestClient, url: str, editor: dict[str, str]) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    waiting(url)  # nor is a run followed that waited as it was switched off

    for model in (False, True):
        assert refusal(start(client, editor, model)) == (409, "interpretation_locked", {})

    assert rows(url, "SELECT count(*) FROM job") == [(1,)]
    told = client.get(RUN, headers=editor).json()
    assert (told["enabled"], told["closed"]) == (False, "interpretation_locked")


def waiting(
    url: str, kind: str = ALIGN_KIND, lane: str = "another", unique_key: str | None = ALIGNMENT_KEY
) -> UUID:
    async def made() -> UUID:
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
            return await enqueue(connection, kind, lane, unique_key=unique_key)

    return in_a_loop(made())


def test_two_starts_at_once_make_one_job(interpreting: TestClient, url: str, editor: dict[str, str]) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    other = an_account(url, "Zweite", ("redaktion",))[1]
    answers: list[Any] = []

    def send(header: dict[str, str]) -> None:
        answers.append(start(interpreting, header))

    starting = [threading.Thread(target=send, args=(header,)) for header in (editor, other)]
    # neither can commit: the one has made its job and waits to audit it, the other waits for that job's key
    with lock_held(url, "LOCK TABLE audit_log IN SHARE ROW EXCLUSIVE MODE", at_most_s=30):
        for each in starting:
            each.start()
        until_waiting(url, 2)
    for each in starting:
        each.join(30)

    assert sorted(answer.status_code for answer in answers) == [200, 202]
    assert {answer.json()["job_id"] for answer in answers if answer.status_code == 200} == {None}
    assert rows(url, "SELECT count(*) FROM job") == [(1,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action = 'alignment.start'") == [(1,)]


@pytest.mark.parametrize("model_first", [True, False])
def test_a_start_by_rule_and_one_by_the_model_at_once_make_one_job(
    interpreting: TestClient, url: str, editor: dict[str, str], model_first: bool
) -> None:
    left_open(url, "Folge", load(url, "wikidata", entry(FIRST, "Folge")))
    other = an_account(url, "Zweite", ("redaktion",))[1]
    answers: dict[bool, Any] = {}

    def send(header: dict[str, str], model: bool) -> None:
        answers[model] = start(interpreting, header, model)

    # neither can commit: the first has made its job and waits to audit it, the second for that job's key
    with lock_held(url, "LOCK TABLE audit_log IN SHARE ROW EXCLUSIVE MODE", at_most_s=30):
        first = threading.Thread(target=send, args=(editor, model_first))
        second = threading.Thread(target=send, args=(other, not model_first))
        first.start()
        until_waiting(url, 1)
        second.start()
        until_waiting(url, 2)
    first.join(30)
    second.join(30)

    kind = CHOOSE_KIND if model_first else ALIGN_KIND
    assert (answers[model_first].status_code, answers[model_first].json()["kind"]) == (202, kind)
    assert (answers[not model_first].status_code, answers[not model_first].json()["kind"]) == (200, kind)
    assert rows(url, "SELECT kind FROM job") == [(kind,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action = 'alignment.start'") == [(1,)]
    # what gave way was admitted for nothing
    assert rows(url, "SELECT count(*) FROM rate_event") == [(int(model_first),)]


def test_a_start_by_rule_beside_the_model_s_makes_one_job(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    answers: list[Any] = []
    starting = threading.Thread(target=lambda: answers.append(start(interpreting, editor)))

    async def beside() -> UUID:
        async with await psycopg.AsyncConnection.connect(url) as connection:
            job = await enqueue(connection, CHOOSE_KIND, "another", unique_key=ALIGNMENT_KEY)
            starting.start()
            until_waiting(url, 1)  # the model's is made, and not yet to be seen
            await connection.commit()
            return job

    job = in_a_loop(beside())
    starting.join(30)

    (followed,) = answers
    assert (followed.status_code, followed.json()["kind"]) == (200, CHOOSE_KIND)
    assert rows(url, "SELECT id FROM job") == [(job,)]


def test_a_start_with_the_model_follows_the_open_run_and_asks_for_nothing(
    interpreting: TestClient, url: str
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    owner, header = an_account(url, "Redaktion", ("redaktion",))
    spend_all(url, owner)
    job = waiting(url)

    followed = start(interpreting, header, True)

    assert (followed.status_code, followed.json()["kind"]) == (200, ALIGN_KIND)
    assert rows(url, "SELECT id FROM job") == [(job,)]


def test_the_status_tells_the_job_to_every_editor(
    interpreting: TestClient, url: str, editor: dict[str, str], admin: dict[str, str]
) -> None:
    other = an_account(url, "Zweite", ("redaktion",))[1]
    load(url, "wikidata", entry(FIRST, "Folge"))
    assert interpreting.get(RUN, headers=editor).json()["job"] is None
    job = start(interpreting, editor).json()["job_id"]
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            """UPDATE job SET progress = '{"code": "align_concepts", "params": {"done": 3}}' WHERE id = %s""",
            (job,),
        )

    # who may follow and cancel it at /jobs has its id
    for header, named in ((editor, job), (admin, job), (other, None)):
        told = interpreting.get(RUN, headers=header).json()["job"]
        assert (told["kind"], told["status"], told["job_id"]) == (ALIGN_KIND, "queued", named)
        assert told["progress"] == {"code": "align_concepts", "params": {"done": 3}}
        assert interpreting.get(f"/api/v1/jobs/{job}", headers=header).status_code == (200 if named else 404)

    end_job(url, job, "failed")
    ended = interpreting.get(RUN, headers=other).json()["job"]
    assert (ended["status"], ended["finished_at"] is not None) == ("failed", True)


def test_the_releases_and_what_there_is_to_do_are_told(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    present = load(url, "wikidata", entry(FIRST, "Folge"))
    load(url, "esco", entry(iri(1), "Folgen erfinden", kind="skill"), version="9")
    with psycopg.connect(url, autocommit=True) as connection:
        known, due, _, left = (
            add_concept(connection, None, label, **more)
            for label, more in (("Folge", {}), ("Reihe", {}), ("Row", {"language": "en"}), ("Kette", {}))
        )
        add_competency(connection, None, known)
        for concept, label in ((known, "Folge"), (left, "Kette")):
            connection.execute(
                "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
                " VALUES (%s, 'wikidata', %s, %s, 'open')",
                (concept, source_hash(label, ""), present),
            )
        add_alignment(connection, known)
        add_alignment(
            connection, due, target_iri=f"http://www.wikidata.org/entity/{SECOND}",
            review_status_iri=CV + "rev_confirmed",
        )  # fmt: skip

    told = interpreting.get(RUN, headers=editor).json()

    assert (told["enabled"], told["closed"]) == (True, None)
    assert [(each["source"], each["version"], each["released_on"]) for each in told["sources"]] == [
        ("wikidata", "2026-12-01", "2026-12-01"), ("gnd", None, None), ("esco", "9", "2026-12-01"),
        ("kldb", None, None), ("wikipedia", None, None),
    ]  # fmt: skip
    assert told["sources"][0]["loaded_at"] and told["sources"][1]["loaded_at"] is None
    # nothing is due in a system that is not loaded; the job passes it by. The model is asked beside a
    # proposal that waits, too: only what is confirmed settles a case
    assert interpreting.get(COUNTS, headers=editor).json() == [
        {"system": "wikidata", "due": 1, "open": 1, "unreviewed": 1, "target_gone": 1, "to_ask": 2},
        {"system": "gnd", "due": 0, "open": 0, "unreviewed": 0, "target_gone": 0, "to_ask": 0},
        {"system": "esco", "due": 1, "open": 0, "unreviewed": 0, "target_gone": 0, "to_ask": 0},
    ]


def test_a_run_is_followed_without_counting(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    waiting(url)
    answers: list[Any] = []
    asking = threading.Thread(target=lambda: answers.append(interpreting.get(RUN, headers=editor)))

    with lock_held(url, "LOCK TABLE alignment, alignment_lookup IN ACCESS EXCLUSIVE MODE", at_most_s=30):
        asking.start()
        asking.join(10)
        told = list(answers)  # while whoever reads either table waits
    asking.join(30)

    assert [answer.json()["job"]["status"] for answer in told] == ["queued"]


def test_the_editors_search_does_not_take_wikipedia(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    # loaded, and still nothing to look up or to link to
    load(url, "wikipedia", entry(FIRST, "Folge", kind="article", description="Erfunden."))

    refused = interpreting.get("/api/v1/authority/wikipedia", headers=editor, params={"q": "Folge"})
    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    params = {"q": "Folge", "kind": "article"}
    refused = interpreting.get("/api/v1/authority/wikidata", headers=editor, params=params)
    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    # nor does it let a run start
    told = interpreting.get(RUN, headers=editor).json()
    assert (told["closed"], told["sources"][-1]["version"]) == ("authority_not_loaded", "2026-12-01")
    refused = interpreting.post(RUN, headers=editor, json={"model": False})
    assert (refused.status_code, refused.json()["code"]) == (409, "authority_not_loaded")


def test_the_entries_of_every_source_are_looked_up(
    interpreting: TestClient, url: str, editor: dict[str, str]
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge", description="Erfunden."), entry(SECOND, "Folge (Kunst)"))
    load(url, "gnd", entry("900000001", "Folge", kind="subject"))
    load(url, "esco", *(entry(iri(n), f"Folgen erfinden {n}", kind="skill") for n in range(25)))
    load(url, "kldb", entry("99999", "Erfinderei", kind="kldb", code="99999"))

    def found(source: str, q: str, **more: str) -> list[dict[str, Any]]:
        params = {"q": q} | more
        answer = interpreting.get(f"/api/v1/authority/{source}", headers=editor, params=params)
        assert answer.status_code == 200, answer.text
        return list(answer.json())

    assert found("wikidata", "folge")[0] == {
        "id": FIRST, "kind": "item", "label": "Folge", "description": "Erfunden.", "code": None,
        "ambiguous": False, "version": "2026-12-01", "introduction": None,
    }  # fmt: skip
    assert [each["id"] for each in found("wikidata", "folge")] == [FIRST, SECOND]
    assert [each["id"] for each in found("wikidata", SECOND)] == [SECOND]
    assert [each["id"] for each in found("gnd", "Folge")] == ["900000001"]
    assert len(found("esco", "Folgen erfinden")) == 20
    assert [each["code"] for each in found("kldb", "Erfinderei")] == ["99999"]
    assert found("wikidata", "%") == []
    assert len(found("esco", "Folgen erfinden", kind="skill")) == 20
    assert found("esco", "Folgen erfinden", kind="isco") == []
    of_another = {"q": "Folge", "kind": "skill"}
    refused = interpreting.get("/api/v1/authority/gnd", headers=editor, params=of_another)
    assert refusal(refused) == (422, "invalid_field", {"field": "kind", "problem": "not_offered"})
    refused = interpreting.get("/api/v1/authority/gnd", headers=editor, params={"q": "Folge", "kind": "x"})
    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")


def test_an_entry_is_chosen_by_what_wikipedia_says_of_it(
    interpreting: TestClient, url: str, editor: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge", description="Erfunden."), entry(SECOND, "Folge (Kunst)"))
    load(url, "gnd", entry(FIRST, "Folge", kind="subject"))  # a record of the same id is another thing
    load(url, "wikipedia", entry(FIRST, "Folge (Glimmer)", kind="article", description=SAID))

    def found(source: str) -> list[Any]:
        answer = interpreting.get(f"/api/v1/authority/{source}", headers=editor, params={"q": "Folge"})
        return [(each["id"], each["description"], each["introduction"]) for each in answer.json()]

    with caplog.at_level("DEBUG"):
        # beside what Wikidata says itself, never in its place
        assert found("wikidata") == [(FIRST, "Erfunden.", CITED), (SECOND, None, None)]
        assert found("gnd") == [(FIRST, None, None)]
    assert SAID not in caplog.text and "Glimmer" not in caplog.text


def test_a_search_is_bounded_and_not_logged(
    interpreting: TestClient, editor: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    at = "/api/v1/authority/wikidata"
    for q in ("", "a" * (SEARCHED_SIGNS + 1), "a\x00"):
        refused = interpreting.get(at, headers=editor, params={"q": q})
        assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    assert interpreting.get("/api/v1/authority/other", headers=editor, params={"q": "a"}).status_code == 422
    with caplog.at_level("DEBUG", logger="app"):
        assert interpreting.get(at, headers=editor, params={"q": "a" * SEARCHED_SIGNS}).status_code == 200
        assert interpreting.get(at, headers=editor, params={"q": "Geheimwort"}).json() == []
    assert "authority" in caplog.text
    assert "Geheimwort" not in caplog.text


def test_reading_asks_no_net(
    interpreting: TestClient, url: str, editor: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"))
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        add_alignment(connection, concept)
    interpreting.get("/api/v1/me", headers=editor)  # the pool's own connections stand
    asked: list[Any] = []

    def barred(*address: Any, **_: Any) -> Any:
        asked.append(address)
        raise OSError("no net in this test")

    monkeypatch.setattr(socket, "getaddrinfo", barred)
    monkeypatch.setattr(socket.socket, "connect", barred)
    monkeypatch.setattr(socket.socket, "connect_ex", barred)

    for path in (
        RUN, COUNTS, "/api/v1/alignments/review", "/api/v1/authority/wikidata?q=Folge",
        "/api/v1/authority/esco?q=a", f"/api/v1/concepts/{concept}",
    ):  # fmt: skip
        assert interpreting.get(path, headers=editor).status_code == 200, path
    assert asked == []
