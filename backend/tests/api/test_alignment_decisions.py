"""What the editors decide on alignments through the API (app/api/alignment_decisions.py; plan M3c D2): the
list of what waits, a proposal confirmed or rejected, an entry set by hand, a case closed - each refusal by
its code, each change audited without a word -, and what a concept tells of its alignments to whom."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import alignment_answers
from app.db.authority import Entry
from app.db.introductions import introductions_of
from tests.api.interpreted import Interpreted, admin, editor, interpreting, made, refusal, stranger
from tests.api.test_alignments import CITED, FIRST, SAID, SECOND, load
from tests.api.test_documents import client, rows, url
from tests.db.alignment_rows import ITEM, add_alignment
from tests.db.authority_rows import entry
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV, add_entity
from tests.db.test_authority_search import iri

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared

REVIEW = "/api/v1/alignments/review"
CLOSE, EXACT, BROAD = CV + "rel_closeMatch", CV + "rel_exactMatch", CV + "rel_broadMatch"
CONFIRMED, REJECTED = CV + "rev_confirmed", CV + "rev_rejected"
OTHER_ITEM = f"http://www.wikidata.org/entity/{SECOND}"
AUDITED = "SELECT action, subject, details FROM audit_log WHERE action LIKE 'alignment%%' ORDER BY id"


@pytest.fixture
def db(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def concept(db: psycopg.Connection) -> UUID:
    return add_concept(db, None, "Folge", qualifier="Mathematik", definition="Erfundene Reihung.")


def article(item: str) -> Entry:
    """What Wikipedia says of the item, as CITED tells it."""
    return entry(item, CITED["title"], kind="article", description=SAID)


def looked_up(db: psycopg.Connection, concept: UUID, system: str = "wikidata", outcome: str = "open") -> None:
    db.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
        " VALUES (%s, %s, %s, %s, %s)",
        (concept, system, "a" * 64, uuid4(), outcome),
    )


def review(client: TestClient, header: dict[str, str], alignment: UUID, status: str, **body: Any) -> Any:
    return client.post(
        f"/api/v1/alignments/{alignment}/review",
        headers=header,
        json={"status": status, "revision": 1} | body,
    )


def put(client: TestClient, header: dict[str, str], concept: UUID, **body: Any) -> Any:
    chosen = {"system": "wikidata", "entry_id": FIRST, "relation": CLOSE, "revision": 1}
    return client.post(f"/api/v1/concepts/{concept}/alignments", headers=header, json=chosen | body)


def close(client: TestClient, header: dict[str, str], concept: UUID, **body: Any) -> Any:
    named = {"system": "wikidata", "revision": 1} | body
    return client.post(f"/api/v1/concepts/{concept}/alignments/close", headers=header, json=named)


def seen(concept: UUID, revision: int = 1) -> dict[str, Any]:
    return {"id": str(concept), "revision": revision}


def stale(kind: str, row: UUID, current: int) -> tuple[int, str, dict[str, Any]]:
    named = {"kind": kind, "id": str(row), "current": current}
    return 409, "stale_revision", {"stale": [named]}


def test_the_list_tells_what_it_takes_to_judge(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    load(url, "wikidata", entry(FIRST, "Neu benannt", description="Erfundenes Ding."))
    proposed = add_alignment(db, concept, confidence=0.7)
    looked_up(db, concept, "gnd")

    page = client.get(REVIEW, headers=editor).json()

    told = {
        "id": str(concept), "revision": 1, "concept_class": "content", "label": "Folge",
        "qualifier": "Mathematik", "definition": "Erfundene Reihung.",
    }  # fmt: skip
    assert page["items"] == [
        {
            "system": "wikidata", "concept": told, "description": "Erfundenes Ding.", "target_gone": False,
            "introduction": None,
            "alignment": {
                "id": str(proposed), "revision": 1, "system": "wikidata",
                "target": {"iri": ITEM, "label": "Erfundene Folge", "version": "2026-12-01"},
                "relation": CLOSE, "origin": CV + "orig_model", "confidence": "middle",
                "review_status": CV + "rev_proposed",
            },
        },
        {
            "system": "gnd", "concept": told, "alignment": None, "description": None, "target_gone": False,
            "introduction": None,
        },
    ]  # fmt: skip
    assert page["next"] is None
    # what a confirmation may name, in words
    assert {CLOSE, EXACT, BROAD} <= set(page["relations"])
    assert set(page["labels"]) == set(page["relations"])


def test_an_item_to_judge_tells_the_introduction_of_its_article(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge", description="Erfundenes Ding."), entry(SECOND, "Reihe"))
    load(url, "wikipedia", article(FIRST))
    add_alignment(db, concept, confidence=0.7)
    add_alignment(db, concept, target_iri=OTHER_ITEM)
    add_alignment(db, concept, system="gnd", target_iri=f"https://d-nb.info/gnd/{FIRST}")
    looked_up(db, concept, "esco")

    items = client.get(REVIEW, headers=editor).json()["items"]

    told = [(each["system"], each["description"], each["introduction"]) for each in items]
    assert sorted(told, key=str) == sorted(
        [("wikidata", "Erfundenes Ding.", CITED), ("wikidata", None, None), ("gnd", None, None),
         ("esco", None, None)], key=str,
    )  # fmt: skip


def test_a_page_asks_for_all_its_introductions_at_once(
    client: TestClient,
    url: str,
    editor: dict[str, str],
    db: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [f"Q9000001{number:02}" for number in range(50)]
    load(url, "wikipedia", *map(article, items))
    concepts = [add_concept(db, None, f"Folge {number}") for number in range(50)]
    for each, item in zip(concepts, items, strict=True):
        add_alignment(db, each, target_iri=f"http://www.wikidata.org/entity/{item}")
    asked: list[set[str]] = []

    async def counted(connection: psycopg.AsyncConnection, named: Any) -> Any:
        asked.append(set(named))
        return await introductions_of(connection, named)

    monkeypatch.setattr(alignment_answers, "introductions_of", counted)

    page = client.get(REVIEW, headers=editor, params={"limit": 50}).json()

    assert [each["introduction"]["text"] for each in page["items"]] == [SAID] * 50
    assert asked == [set(items)]


def test_the_list_goes_on_by_pages(
    client: TestClient, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    proposed = [
        str(add_alignment(db, concept, target_iri=f"http://www.wikidata.org/entity/Q90000001{number}"))
        for number in range(3)
    ]
    looked_up(db, concept, "gnd")

    found: list[Any] = []
    asked: dict[str, str | int] = {"limit": 2}
    while True:
        page = client.get(REVIEW, headers=editor, params=asked).json()
        found += [item["alignment"] and item["alignment"]["id"] for item in page["items"]]
        if page["next"] is None:
            break
        assert "Folge" not in page["next"]
        asked["after"] = page["next"]
    assert (sorted(found[:3]), found[3:]) == (sorted(proposed), [None])

    of_gnd = client.get(REVIEW, headers=editor, params={"system": "gnd"}).json()["items"]
    assert [item["system"] for item in of_gnd] == ["gnd"]
    for wrong in ({"after": "x"}, {"after": f"9.{uuid4()}.gnd"}, {"after": f"0.{uuid4()}.kldb"},
                  {"after": "0.\x00.gnd"}, {"system": "kldb"}, {"limit": 0}, {"limit": 51}):  # fmt: skip
        refused = client.get(REVIEW, headers=editor, params=wrong)
        assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed"), wrong


def test_a_proposal_is_confirmed_rejected_and_taken_back(
    client: TestClient, url: str, editor: dict[str, str], admin: dict[str, str], db: psycopg.Connection,
    concept: UUID,
) -> None:  # fmt: skip
    proposed = add_alignment(db, concept)
    role = "SELECT reviewed_by_role FROM alignment"

    confirmed = review(client, editor, proposed, "confirmed", concept=seen(concept), relation=EXACT)
    assert (confirmed.status_code, confirmed.json()) == (200, {"id": str(proposed), "revision": 2})
    assert rows(url, role) == [("redaktion",)]
    # as it stands already: nothing changes, nothing is audited
    again = review(client, editor, proposed, "confirmed", concept=seen(concept), revision=2)
    assert again.json()["revision"] == 2
    assert review(client, admin, proposed, "rejected", revision=2).json()["revision"] == 3
    assert rows(url, role) == [("admin",)]
    assert review(client, editor, proposed, "proposed", revision=3).json()["revision"] == 4

    named = f"alignment:{proposed}"
    assert rows(url, AUDITED) == [
        ("alignment.review", named, {"status": "confirmed", "relation": EXACT}),
        ("alignment.review", named, {"status": "rejected"}),
        ("alignment.review", named, {"status": "proposed"}),
    ]


def test_a_review_refused_says_why(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    proposed = add_alignment(db, concept)
    gone = uuid4()

    assert refusal(review(client, editor, gone, "rejected")) == (404, "no_alignment", {})
    late = review(client, editor, proposed, "rejected", revision=7)
    assert refusal(late) == stale("alignment", proposed, 1)
    renamed = review(client, editor, proposed, "confirmed", concept=seen(concept, 3))
    assert refusal(renamed) == stale("concept", concept, 1)
    unseen = review(client, editor, proposed, "confirmed")
    assert refusal(unseen) == (422, "invalid_field", {"field": "concept", "problem": "required"})
    no_match = CV + "rel_majorOverlap"
    for status, relation in (("confirmed", no_match), ("rejected", CLOSE), ("confirmed", "x\x00")):
        refused = review(client, editor, proposed, status, concept=seen(concept), relation=relation)
        assert refusal(refused)[:2] == (422, "invalid_field")
        assert refusal(refused)[2]["field"] == "relation"
    assert rows(url, "SELECT revision FROM alignment") == [(1,)]
    assert rows(url, AUDITED) == []


def test_a_second_exact_match_names_the_way_to_the_first(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    # hidden: the concept it was merged into has rejected that entry
    before = add_concept(db, None, "Reihung")
    hidden = add_alignment(db, before, relation_iri=EXACT, review_status_iri=CONFIRMED)
    beside = add_alignment(db, before, target_iri=OTHER_ITEM)
    add_alignment(db, concept, review_status_iri=REJECTED)
    merge(db, before, concept, uuid4())

    second = review(client, editor, beside, "confirmed", concept=seen(concept), relation=EXACT)

    named = {"alignment_id": str(hidden), "concept_id": str(before)}
    assert refusal(second) == (409, "exact_match_exists", named)
    shown = client.get(f"/api/v1/concepts/{concept}", headers=editor).json()["alignments"]
    assert str(hidden) not in {each["id"] for each in shown}
    # read at the concept named, with its revision, it can be let go
    there = client.get(f"/api/v1/concepts/{before}", headers=editor).json()["alignments"]
    (found,) = [each for each in there if each["id"] == str(hidden)]
    assert review(client, editor, hidden, "rejected", revision=found["revision"]).status_code == 200
    second = review(client, editor, beside, "confirmed", concept=seen(concept), relation=EXACT)
    assert second.status_code == 200, second.text


def test_an_entry_is_set_by_hand(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))

    made = put(client, editor, concept, relation=EXACT)
    assert made.status_code == 201, made.text
    alignment = made.json()["id"]
    assert made.json() == {"id": alignment, "revision": 1}
    again = put(client, editor, concept)  # the one there was, confirmed otherwise
    assert (again.status_code, again.json()) == (200, {"id": alignment, "revision": 2})
    assert rows(url, "SELECT id::text, relation_iri, review_status_iri, reviewed_by_role FROM alignment") == [
        (alignment, CLOSE, CONFIRMED, "redaktion")
    ]
    told = {"alignment": alignment, "system": "wikidata"}
    assert rows(url, AUDITED) == [
        ("alignment.set", f"concept:{concept}", told | {"relation": relation}) for relation in (EXACT, CLOSE)
    ]


def test_a_setting_refused_says_why(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID,
    made: Interpreted,
) -> None:  # fmt: skip
    load(url, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))
    load(url, "esco", entry(iri(1), "Folgen erfinden", kind="skill"))
    proposal, merged = add_concept(db, made.document, "Strom"), add_concept(db, None, "Kette")
    merge(db, merged, concept, uuid4())
    exact = add_alignment(db, concept, relation_iri=EXACT, review_status_iri=CONFIRMED)

    assert refusal(put(client, editor, uuid4())) == (404, "no_concept", {})
    assert refusal(put(client, editor, concept, revision=2)) == stale("concept", concept, 1)
    for other, state in ((proposal, "proposed"), (merged, "merged")):
        named = {"concept_id": str(other), "state": state}
        assert refusal(put(client, editor, other)) == (409, "concept_not_confirmed", named)
    for entry_id in ("Q900000009", "\x00"):
        assert refusal(put(client, editor, concept, entry_id=entry_id)) == (409, "no_such_target", {})
    assert refusal(put(client, editor, concept, entry_id=SECOND, relation=EXACT)) == (
        409, "exact_match_exists", {"alignment_id": str(exact), "concept_id": str(concept)},
    )  # fmt: skip
    for body, field in (({"system": "esco", "entry_id": iri(1)}, "system"), ({"relation": "x"}, "relation")):
        refused = put(client, editor, concept, **body)
        assert refusal(refused) == (422, "invalid_field", {"field": field, "problem": "not_offered"})
    assert put(client, editor, concept, system="kldb").status_code == 422
    assert rows(url, "SELECT count(*) FROM alignment") == [(1,)]
    assert rows(url, AUDITED) == []


def test_a_case_no_entry_fits_is_closed(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    looked_up(db, concept)
    assert len(client.get(REVIEW, headers=editor).json()["items"]) == 1

    closed = close(client, editor, concept)

    assert (closed.status_code, closed.content) == (204, b"")
    assert client.get(REVIEW, headers=editor).json()["items"] == []
    assert rows(url, AUDITED) == [
        ("alignment.close", f"concept:{concept}", {"system": "wikidata", "role": "redaktion"})
    ]


def test_a_closing_refused_says_why(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID,
    made: Interpreted,
) -> None:  # fmt: skip
    proposal = add_concept(db, made.document, "Strom")

    assert refusal(close(client, editor, uuid4())) == (404, "no_concept", {})
    assert refusal(close(client, editor, concept)) == (409, "no_open_case", {})
    assert refusal(close(client, editor, proposal)) == (
        409, "concept_not_confirmed", {"concept_id": str(proposal), "state": "proposed"},
    )  # fmt: skip
    looked_up(db, concept)
    assert refusal(close(client, editor, concept, revision=2)) == stale("concept", concept, 1)
    waits = add_alignment(db, concept)
    assert refusal(close(client, editor, concept)) == (409, "proposal_waiting", {"alignment_id": str(waits)})
    assert rows(url, "SELECT outcome FROM alignment_lookup") == [("open",)]
    assert rows(url, AUDITED) == []


def test_a_reader_sees_confirmed_alignments_alone(
    client: TestClient, editor: dict[str, str], admin: dict[str, str], stranger: dict[str, str],
    db: psycopg.Connection, concept: UUID,
) -> None:  # fmt: skip
    confirmed = add_alignment(db, concept, review_status_iri=CONFIRMED)
    proposed = add_alignment(db, concept, target_iri=OTHER_ITEM)
    add_alignment(db, concept, target_iri=OTHER_ITEM + "0", review_status_iri=REJECTED)
    before = add_concept(db, None, "Reihung")
    merge(db, before, concept, uuid4())
    brought = add_alignment(
        db, before, system="gnd", target_iri="https://d-nb.info/gnd/900000001", review_status_iri=CONFIRMED
    )
    competency = add_competency(db, None, concept)

    def told(header: dict[str, str]) -> set[str]:
        found = client.get(f"/api/v1/concepts/{concept}", headers=header).json()
        assert found["labels"][CLOSE]
        return {each["id"] for each in found["alignments"]}

    assert told(stranger) == {str(confirmed), str(brought)}
    for header in (editor, admin):
        assert told(header) == {str(confirmed), str(brought), str(proposed)}
    assert client.get(f"/api/v1/concepts/{competency}", headers=stranger).json()["alignments"] == []
    (first,) = [
        each
        for each in client.get(f"/api/v1/concepts/{concept}", headers=stranger).json()["alignments"]
        if each["system"] == "wikidata"
    ]
    assert first == {
        "id": str(confirmed), "revision": 1, "system": "wikidata", "relation": CLOSE,
        "target": {"iri": ITEM, "label": "Erfundene Folge", "version": "2026-12-01"},
        "origin": CV + "orig_model", "confidence": "low", "review_status": CONFIRMED, "target_gone": None,
    }  # fmt: skip


def test_a_concept_tells_the_editors_which_entries_are_gone(
    client: TestClient, url: str, editor: dict[str, str], admin: dict[str, str], stranger: dict[str, str],
    db: psycopg.Connection, concept: UUID,
) -> None:  # fmt: skip
    kept = add_alignment(db, concept, review_status_iri=CONFIRMED, target_iri=OTHER_ITEM)
    before = add_concept(db, None, "Reihung")
    merge(db, before, concept, uuid4())
    gone = add_alignment(db, before, review_status_iri=CONFIRMED)
    proposed = add_alignment(db, concept, target_iri=OTHER_ITEM + "0")
    # no release of the GND is loaded: nobody knows
    unknown = add_alignment(
        db, concept, system="gnd", target_iri="https://d-nb.info/gnd/900000001", review_status_iri=CONFIRMED
    )

    def told(header: dict[str, str]) -> dict[str, bool | None]:
        found = client.get(f"/api/v1/concepts/{concept}", headers=header).json()["alignments"]
        return {each["id"]: each["target_gone"] for each in found}

    assert set(told(editor).values()) == {False}
    load(url, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"), entry(SECOND + "0", "Kette"))
    assert set(told(editor).values()) == {False}

    load(url, "wikidata", entry(SECOND, "Reihe"), version="2027-06-01")

    for header in (editor, admin):
        assert told(header) == {
            str(kept): False, str(gone): True, str(proposed): True, str(unknown): False
        }  # fmt: skip
    # a reader has nothing to decide on
    assert told(stranger) == dict.fromkeys(map(str, (kept, gone, unknown)))


def test_a_concept_tells_the_introduction_of_its_confirmed_item(
    client: TestClient, url: str, editor: dict[str, str], stranger: dict[str, str], db: psycopg.Connection,
    concept: UUID,
) -> None:  # fmt: skip
    load(url, "wikipedia", article(FIRST), article(SECOND))
    confirmed = add_alignment(db, concept, review_status_iri=CONFIRMED)
    add_alignment(
        db, concept, system="gnd", target_iri=f"https://d-nb.info/gnd/{FIRST}", review_status_iri=CONFIRMED
    )
    # the link of one merged into it is told with its own
    before = add_concept(db, None, "Reihung")
    merge(db, before, concept, uuid4())
    brought = add_alignment(db, before, target_iri=OTHER_ITEM, review_status_iri=CONFIRMED)

    for header in (stranger, editor):
        told = client.get(f"/api/v1/concepts/{concept}", headers=header).json()
        assert told["introductions"] == {str(confirmed): CITED, str(brought): CITED}
        assert told["definition"] == "Erfundene Reihung."


def test_a_reader_gets_no_introduction_of_a_proposal(
    client: TestClient, url: str, editor: dict[str, str], admin: dict[str, str], stranger: dict[str, str],
    db: psycopg.Connection, concept: UUID,
) -> None:  # fmt: skip
    load(url, "wikipedia", article(FIRST), article(SECOND))
    proposed = add_alignment(db, concept)
    add_alignment(db, concept, target_iri=OTHER_ITEM, review_status_iri=REJECTED)

    def read(header: dict[str, str]) -> Any:
        return client.get(f"/api/v1/concepts/{concept}", headers=header)

    for header in (editor, admin):
        assert read(header).json()["introductions"] == {str(proposed): CITED}
    assert read(stranger).json()["introductions"] == {}
    assert "wikipedia" not in read(stranger).text and SAID not in read(stranger).text


def test_without_a_release_nothing_is_told_and_nothing_fails(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    load(url, "wikidata", entry(FIRST, "Folge", description="Erfundenes Ding."))
    add_alignment(db, concept, review_status_iri=CONFIRMED)

    for path in (f"/api/v1/concepts/{concept}", f"/api/v1/concepts/{concept}/alignments"):
        answer = client.get(path, headers=editor)
        assert (answer.status_code, answer.json()["introductions"]) == (200, {})


def test_an_item_with_no_article_any_more_has_none(
    client: TestClient, url: str, stranger: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    confirmed = add_alignment(db, concept, review_status_iri=CONFIRMED)

    def told() -> Any:
        return client.get(f"/api/v1/concepts/{concept}", headers=stranger).json()["introductions"]

    load(url, "wikipedia", article(FIRST), article(SECOND))
    assert told() == {str(confirmed): CITED}
    load(url, "wikipedia", article(SECOND), version="2027-06-01")
    assert told() == {}


def test_what_a_concept_is_aligned_to_is_told_with_the_introductions(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection, concept: UUID
) -> None:
    load(url, "wikipedia", article(FIRST), article(SECOND))
    shown = add_alignment(db, concept)
    add_alignment(db, concept, target_iri=OTHER_ITEM, review_status_iri=REJECTED)

    told = client.get(f"/api/v1/concepts/{concept}/alignments", headers=editor).json()

    assert told["introductions"] == {str(shown): CITED}


def test_an_occupation_is_decided_on_as_a_concept_is(
    client: TestClient, url: str, editor: dict[str, str], db: psycopg.Connection
) -> None:
    occupation = add_entity(db, "occupation")
    db.execute(
        "INSERT INTO occupation (id, name, label_key, kldb_code, kldb_version, iri)"
        " VALUES (%s, 'Glimmerfalter/in', 'glimmerfalter', '99998', '2020', 'https://example.org/o/1')",
        (occupation,),
    )
    target = iri(1, "occupation")
    load(
        url, "esco", entry(target, "Glimmerfalter", kind="occupation"), entry(iri(2), "Falten", kind="skill")
    )
    looked_up(db, occupation, "esco")

    [item] = client.get(REVIEW, headers=editor).json()["items"]
    assert item["concept"] == {
        "id": str(occupation), "revision": 1, "concept_class": "occupation", "label": "Glimmerfalter/in",
        "qualifier": "", "definition": None,
    }  # fmt: skip

    skill = put(client, editor, occupation, system="esco", entry_id=iri(2))
    assert refusal(skill)[:2] == (409, "no_such_target")
    answer = put(client, editor, occupation, system="esco", entry_id=target)
    assert answer.status_code == 201
    taken_back = review(client, editor, UUID(answer.json()["id"]), "rejected")
    assert (taken_back.status_code, taken_back.json()["revision"]) == (200, 2)
    assert client.get(REVIEW, headers=editor).json()["items"] == []


def test_what_a_concept_or_an_occupation_is_aligned_to_is_read_alike(
    client: TestClient, editor: dict[str, str], stranger: dict[str, str], db: psycopg.Connection,
    concept: UUID,
) -> None:  # fmt: skip
    occupation = add_entity(db, "occupation")
    db.execute(
        "INSERT INTO occupation (id, name, label_key, kldb_code, kldb_version, iri)"
        " VALUES (%s, 'Glimmerfalter/in', 'glimmerfalter', '99998', '2020', 'https://example.org/o/1')",
        (occupation,),
    )
    nameless = add_entity(db, "occupation")
    db.execute(
        "INSERT INTO occupation (id, name, label_key, kldb_code, kldb_version)"
        " VALUES (%s, 'Glimmerknicker/in', 'glimmerknicker', '99999', '2020')",
        (nameless,),
    )
    confirmed = add_alignment(
        db, occupation, system="esco", target_iri=iri(1, "occupation"), review_status_iri=CONFIRMED
    )
    add_alignment(db, occupation, system="esco", target_iri=iri(2, "occupation"), review_status_iri=REJECTED)
    proposed = add_alignment(db, concept)
    merged = add_concept(db, None, "Reihung")
    own = add_alignment(db, merged, target_iri=OTHER_ITEM, review_status_iri=CONFIRMED)
    merge(db, merged, concept, uuid4())

    def read(of: UUID, header: dict[str, str] = editor) -> Any:
        return client.get(f"/api/v1/concepts/{of}/alignments", headers=header)

    told = read(occupation).json()
    assert told.pop("introductions") == {}
    assert [each["id"] for each in told.pop("alignments")] == [str(confirmed)]
    assert told == {
        "id": str(occupation), "revision": 1, "concept_class": "occupation", "label": "Glimmerfalter/in",
        "qualifier": "", "definition": None,
    }  # fmt: skip
    told = read(concept).json()
    assert (told["concept_class"], told["definition"]) == ("content", "Erfundene Reihung.")
    assert {each["id"] for each in told["alignments"]} == {str(proposed), str(own)}
    # one merged is told as itself, as an alignment that stands in the way is read there
    told = read(merged).json()
    assert (told["id"], [each["id"] for each in told["alignments"]]) == (str(merged), [str(own)])
    for none in (nameless, uuid4()):
        assert refusal(read(none)) == (404, "no_concept", {})
    assert refusal(read(concept, stranger)) == (403, "not_editor", {})
