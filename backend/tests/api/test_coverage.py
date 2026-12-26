"""What curricula are held here (app/api/coverage.py; plan M4 A4): a cell counts what its list shows, an empty
one tells what the register knows and nothing of another account."""

from itertools import product
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import register_known
from app.db.register_known import known_addresses
from app.domain.facets import Facets, Hand, Known, facets_of
from app.domain.grades import SCHOOL_SECTOR
from app.domain.map_rules import MAP_RULES
from tests.api.held import (
    COVERAGE,
    NOTHING,
    PAGE,
    REGISTER,
    RESEARCH,
    Header,
    Holdings,
    an_entry,
    cells,
    listed,
    registered,
    told,
)
from tests.api.interpreted import editor, stranger
from tests.api.test_documents import an_account, client, url
from tests.db.l1 import add_document, add_specification

pytestmark = pytest.mark.pg
NO_FACETS = facets_of(Known(sector=SCHOOL_SECTOR, region="DE-NW", field_text=None, title=""), Hand())
__all__ = ["client", "editor", "stranger", "url"]  # the fixtures, shared


@pytest.fixture
def held(url: str) -> Holdings:
    return Holdings(url)


def a_mixed_stock(held: Holdings) -> None:
    """Revisions, editions, drafts, several countries and subjects, and what the rules left open."""
    iri = "https://example.org/doc/a"
    first = held.add(iri=iri)
    held.add(iri=iri, revision=2, copy_of=first, regions=("DE-NW", "DE-HE"))
    old = held.add("chemie")
    held.add("chemie", supersedes_id=old, stages=("lower_secondary", "upper_secondary"))
    held.add(beside=("chemie",), forms=("realschule",))
    held.add("ethik", regions=("DE-BY",), stages=("upper_secondary",))
    held.add("philosophie", regions=("DE-BY",), stages=(), forms=())
    held.add(None, regions=("DE-BY", "DE-NW"))
    held.add(None, told=False)
    held.add(shown=False)  # frozen, nobody published it
    held.add(sector="vocational", stages=("vocational",), forms=("berufliche",))
    with psycopg.connect(held.url, autocommit=True) as connection:
        add_specification(connection, add_document(connection, held.made, regions=["DE-NW"]))


FILTERS: list[dict[str, Any]] = [
    {name: value for name, value in (("stage", stage), ("school_form", form), ("superseded", older)) if value}
    for stage, form, older in product(
        (None, "lower_secondary", "upper_secondary", "none"), (None, "gymnasium", "none"), (None, True)
    )
]


def test_a_cell_counts_as_many_as_its_list_shows(
    client: TestClient, held: Holdings, editor: Header, stranger: Header
) -> None:
    a_mixed_stock(held)

    seen = 0
    for header, asked in product((stranger, editor, held.header), FILTERS):
        answer = told(client, header, **asked)
        for (subject, region), cell in cells(answer).items():
            found, total = listed(client, header, sector="school", subject=subject, region=region, **asked)
            assert len(found) == total == cell["here"], (asked, subject, region)
            older = listed(client, header, sector="school", subject=subject, region=region,
                           **asked | {"superseded": True})[1]  # fmt: skip
            assert older == (cell["here"] if "superseded" in asked else cell["here"] + cell["older"])
            seen += cell["here"]
        for line in answer["lines"]:
            assert (
                listed(client, header, sector="school", subject=line["subject"], **asked)[1] == line["here"]
            )
        assert listed(client, header, sector="school", **asked)[1] == answer["total"]
        # every list that is not empty has its cell
        every = listed(client, header, sector="school", **asked)[0]
        behind = {
            each
            for subject, region in cells(answer)
            for each in listed(client, header, sector="school", subject=subject, region=region, **asked)[0]
        }
        assert set(every) == behind
    assert seen > 100
    # and all of them read the same
    assert told(client, stranger) | {"as_of": ""} == told(client, editor) | {"as_of": ""}


def test_the_cells_tell_revisions_editions_and_subjects_apart(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    a_mixed_stock(held)

    answer = told(client, stranger)

    assert cells(answer) == {
        # the second revision alone, and the document of two subjects
        ("physik", "DE-NW"): {"here": 2, "older": 0, "register": "none"},
        ("physik", "DE-HE"): {"here": 1, "older": 0, "register": "none"},
        ("chemie", "DE-NW"): {"here": 2, "older": 1, "register": "none"},
        # two subjects of one line
        ("philosophie-ethik", "DE-BY"): {"here": 2, "older": 0, "register": "none"},
        ("none", "DE-BY"): {"here": 1, "older": 0, "register": "none"},
        ("none", "DE-NW"): {"here": 2, "older": 0, "register": "none"},
    }
    named = ("sector", "total", "older", "without_subject", "not_counted")
    assert {name: answer[name] for name in named} == {
        "sector": "school", "total": 7, "older": 1, "without_subject": 2, "not_counted": 1,
    }  # fmt: skip
    assert cells(told(client, stranger, superseded=True))["chemie", "DE-NW"] == {
        "here": 3, "older": 1, "register": "none"
    }  # fmt: skip


def test_an_edition_the_new_one_took_the_place_of_alone_is_older_only(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    """The new edition is for another country: here only the older one lies."""
    old = held.add()
    held.add(regions=("DE-HE",), supersedes_id=old)

    answer = told(client, stranger)

    assert cells(answer)["physik", "DE-NW"] == {"here": 0, "older": 1, "register": "none"}
    assert listed(client, stranger, sector="school", subject="physik", region="DE-NW") == ([], 0)


def test_a_document_of_two_countries_counts_once_in_the_row(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    held.add(regions=("DE-BE", "DE-BB"), beside=("physik",))
    held.add(regions=("DE-BE",))

    answer = told(client, stranger)

    assert {place: cell["here"] for place, cell in cells(answer).items()} == {
        ("physik", "DE-BE"): 2, ("physik", "DE-BB"): 1
    }  # fmt: skip
    assert [(line["subject"], line["here"]) for line in answer["lines"]] == [("physik", 2)]
    assert answer["total"] == 2


def test_a_document_without_a_country_stands_in_its_work_s(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    document = held.add(regions=())

    assert cells(told(client, stranger)) == {("physik", "DE"): NOTHING | {"here": 1}}
    # the list of all documents asks for one's own country, that of a cell for the cell's
    assert listed(client, stranger, subject="physik", region="DE") == ([document], 1)
    assert client.get(PAGE, headers=stranger, params={"region": "DE"}).json()["total"] == 0


def test_a_filter_is_met_by_one_curriculum_of_the_document(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    """Physik for the lower stage beside Chemie for the upper one is no Physik for the upper one."""
    document = held.add(beside=("chemie",))
    held.execute("UPDATE specification_facet SET stages = '{upper_secondary}' WHERE subject_key = 'chemie'")

    answer = told(client, stranger, stage="upper_secondary")

    assert cells(answer) == {("chemie", "DE-NW"): NOTHING | {"here": 1}}
    assert listed(client, stranger, stage="upper_secondary", subject="physik") == ([], 0)
    assert listed(client, stranger, stage="upper_secondary", subject="chemie") == ([document], 1)


def test_what_a_filter_leaves_out_unknown_is_told(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    held.add()
    held.add(stages=())
    held.add(forms=())

    plain = told(client, stranger)
    assert (plain["without_stage"], plain["without_school_form"]) == (None, None)
    staged = told(client, stranger, stage="lower_secondary")
    assert (staged["total"], staged["without_stage"], staged["without_school_form"]) == (2, 1, None)
    formed = told(client, stranger, school_form="gymnasium", stage="lower_secondary")
    assert (formed["total"], formed["without_stage"], formed["without_school_form"]) == (1, 1, 1)
    assert listed(client, stranger, sector="school", stage="none")[1] == 1
    # nobody wrote what this one is counted by: its stage is as unknown
    held.add(told=False)
    assert told(client, stranger, stage="lower_secondary")["without_stage"] == 2
    assert listed(client, stranger, sector="school", stage="none")[1] == 2
    # of those asked for as unknown, none is left out for it
    unknown = told(client, stranger, stage="none", school_form="none")
    assert (unknown["total"], unknown["without_stage"], unknown["without_school_form"]) == (1, 0, 0)


def test_a_document_one_of_whose_curricula_fits_is_not_left_out(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    document = held.add(beside=("chemie",))
    held.execute(
        "UPDATE specification_facet SET stages = '{}', school_forms = '{}'"
        " WHERE document_id = %s AND subject_key = 'chemie'",
        document,
    )

    for asked in ({"stage": "lower_secondary"}, {"school_form": "gymnasium"}):
        answer = told(client, stranger, **asked)
        assert answer["total"] == 1
        assert {answer["without_stage"], answer["without_school_form"]} == {0, None}


def test_a_vocational_curriculum_is_listed_by_its_country(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    document = held.add(sector="vocational", stages=("vocational",), regions=("DE-SN",))
    an_entry(held.url, country="DE-TH", sector="vocational")

    answer = told(client, stranger, sector="vocational")

    assert cells(answer) == {
        (None, "DE-SN"): NOTHING | {"here": 1}, (None, "DE-TH"): NOTHING | {"register": "known"}
    }  # fmt: skip
    assert (answer["total"], answer["without_subject"]) == (1, None)
    assert listed(client, stranger, sector="vocational", region="DE-SN") == ([document], 1)
    assert told(client, stranger)["lines"] == []


def test_older_rules_are_told_and_empty_nothing(
    client: TestClient, held: Holdings, stranger: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    held.add()
    held.add(rules=MAP_RULES + 1)
    monkeypatch.setattr("app.db.map_rules.MAP_RULES", MAP_RULES + 1)

    answer = told(client, stranger)

    assert cells(answer) == {("physik", "DE-NW"): NOTHING | {"here": 2}}
    assert (answer["older_rules"], answer["not_counted"]) == (1, 0)


def test_what_is_published_and_taken_back_moves_the_cell_and_its_list(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    document = held.add(shown=False)
    behind = {"sector": "school", "subject": "physik", "region": "DE-NW"}
    assert (told(client, stranger)["lines"], listed(client, stranger, **behind)) == ([], ([], 0))

    held.execute("INSERT INTO publication (document_id, audience) VALUES (%s, 'accounts')", document)
    assert cells(told(client, stranger)) == {("physik", "DE-NW"): NOTHING | {"here": 1}}
    assert listed(client, stranger, **behind) == ([document], 1)

    held.execute("DELETE FROM publication WHERE document_id = %s", document)
    assert (told(client, stranger)["lines"], listed(client, stranger, **behind)) == ([], ([], 0))


# the register ------------------------------------------------------------------------------------------


def test_the_register_says_known_and_no_number(client: TestClient, held: Holdings, stranger: Header) -> None:
    entries = [
        an_entry(held.url, name, subject_key="Physik", grade_from=5, grade_to=9, school_form="Gymnasium")
        for name in ("a", "b")
    ]
    held.add()

    answer = told(client, stranger)

    assert cells(answer) == {("physik", "DE-NW"): {"here": 1, "older": 0, "register": "known"}}
    assert answer["total"] == 1
    found = registered(client, stranger, sector="school", region="DE-NW", subject="physik")
    assert (sorted(found[0]), found[1]) == (sorted(entries), 2)


def test_an_upload_of_another_account_is_in_no_cell(
    client: TestClient, held: Holdings, editor: Header, stranger: Header
) -> None:
    owner, header = an_account(held.url, "Hochladende")
    an_entry(held.url, "geheim", owner=owner, title="Kernlehrplan Physik")

    for each in (stranger, editor, header):
        assert told(client, each)["lines"] == []
        assert registered(client, each) == ([], 0)
    # nor does it say what an address is of that the register has as well
    known = an_entry(held.url, "geheim", dataset=RESEARCH, title="Rundschreiben")
    for each in (stranger, editor, header):
        assert cells(told(client, each)) == {("none", "DE-NW"): NOTHING | {"register": "known"}}
        assert registered(client, each) == ([known], 1)


def test_a_research_entry_without_a_subject_is_told_apart(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    named = an_entry(held.url, "a", dataset=RESEARCH, title="Fachlehrplan Chemie Gymnasium 5-9")
    nameless = an_entry(held.url, "b", dataset=RESEARCH, title="Lehrpläne im Überblick")

    assert cells(told(client, stranger)) == {
        ("chemie", "DE-NW"): NOTHING | {"register": "known"},
        ("none", "DE-NW"): NOTHING | {"register": "known"},
    }
    assert registered(client, stranger, subject="chemie") == ([named], 1)
    assert registered(client, stranger, subject="none") == ([nameless], 1)
    # one of the seed is told by its row, whatever subject its title speaks of
    seeded = an_entry(held.url, "c", country="DE-HE", title="Rahmenplan Musik", subject_key="Physik")
    assert registered(client, stranger, region="DE-HE", subject="physik") == ([seeded], 1)
    assert registered(client, stranger, region="DE-HE", subject="musik") == ([], 0)
    # it is no plan held here without a subject
    assert told(client, stranger)["without_subject"] == 0


def test_an_address_is_listed_once_and_known_in_each_of_its_cells(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    an_entry(held.url, "a", subject_key="Physik", grade_from=5, grade_to=9)
    an_entry(held.url, "a", subject_key="Chemie", grade_from=11, grade_to=12)
    # found by the research too, by a title that names no subject: known already
    an_entry(held.url, "a", dataset=RESEARCH, title="Rahmenvorgaben")

    assert set(cells(told(client, stranger))) == {("physik", "DE-NW"), ("chemie", "DE-NW")}
    assert registered(client, stranger)[1] == 1
    assert registered(client, stranger, subject="none") == ([], 0)
    [entry] = client.get(REGISTER, headers=stranger).json()["entries"]
    assert (entry["subjects"], entry["url"]) == (["chemie", "physik"], "https://example.org/plan/a")
    # each subject with its own grades
    assert set(cells(told(client, stranger, stage="upper_secondary"))) == {("chemie", "DE-NW")}
    assert registered(client, stranger, stage="upper_secondary", subject="physik") == ([], 0)


def test_the_cell_knows_what_the_register_s_list_shows(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    facts: list[dict[str, Any]] = [
        {"subject_key": "Physik", "grade_from": 5, "grade_to": 9, "school_form": "Gymnasium"},
        {"subject_key": "Ethik", "grade_from": 11, "grade_to": 12},
        {"subject_key": "unbekannt"}, {},
        {"subject_key": "philosophie", "school_form": "Realschule", "country": "DE-BY"},
        {"dataset": RESEARCH, "title": "Lehrplan Mathematik Grundschule", "country": "DE"},
        {"country": None, "subject_key": "Physik"},
    ]  # fmt: skip
    for place, fact in enumerate(facts):
        an_entry(held.url, str(place), **fact)

    known = 0
    for asked in ({k: v for k, v in each.items() if k != "superseded"} for each in FILTERS):
        flags = {place for place, cell in cells(told(client, stranger, **asked)).items()}
        for subject, region in product(
            ("physik", "philosophie-ethik", "mathematik", "none"), ("DE-NW", "DE-BY", "DE")
        ):
            total = registered(client, stranger, subject=subject, region=region, **asked)[1]
            assert ((subject, region) in flags) == (total > 0), (asked, subject, region)
            known += total
    assert known > 10


def test_the_register_is_told_page_by_page(client: TestClient, held: Holdings, stranger: Header) -> None:
    for number in range(5):
        an_entry(held.url, str(number), title=f"Plan {4 - number}", subject_key="Physik")

    whole = client.get(REGISTER, headers=stranger).json()
    parts = [
        client.get(REGISTER, headers=stranger, params={"limit": 2, "offset": at}).json() for at in (0, 2, 4)
    ]

    assert [entry["title"] for entry in whole["entries"]] == [f"Plan {number}" for number in range(5)]
    assert [entry for part in parts for entry in part["entries"]] == whole["entries"]
    assert {part["total"] for part in parts} == {5}


# the questions -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("route", [COVERAGE, REGISTER])
def test_what_is_no_question_is_refused(client: TestClient, stranger: Header, route: str) -> None:
    assert client.get(route).status_code == 401
    refused = client.get(route, headers=stranger, params={"sector": "nichts"})
    assert (refused.status_code, refused.json()["code"]) == (422, "unknown_sector")
    asked = {"stage": "mittel", "school_form": "Gymnasium", "sector": "a b"}
    asked |= {"subject": "ethik", "region": "%"} if route == REGISTER else {"superseded": "x"}
    for name, value in asked.items():
        answer = client.get(route, headers=stranger, params={name: value})
        assert (answer.status_code, answer.json()["code"]) == (422, "validation_failed"), name
        [error] = answer.json()["details"]["errors"]
        assert error["loc"] == ["query", name]


def test_the_page_takes_a_cell_s_filters_for_the_map_alone(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    """Left unsaid, a list of all documents would look like that of a cell."""
    document = held.add(title="Physik im Alltag")
    held.add(title="Physik im Labor")
    cell: dict[str, Any] = {
        "subject": "physik", "stage": "primary", "school_form": "gymnasium", "superseded": True
    }  # fmt: skip
    for name, value in cell.items():
        answer = client.get(PAGE, headers=stranger, params={name: value})
        assert (answer.status_code, answer.json()["code"]) == (422, "invalid_field"), name
        assert answer.json()["details"] == {"field": name, "problem": "needs_mapped"}
    # the other filters narrow the map's list too
    assert listed(client, stranger, q="Alltag") == ([document], 1)
    assert listed(client, stranger, published=False) == ([], 0)
    # one finer than a line of the table is none of its names
    assert client.get(PAGE, headers=stranger, params={"mapped": True, "subject": "ethik"}).status_code == 422


def test_a_map_with_nothing_on_it_is_an_answer(client: TestClient, stranger: Header) -> None:
    answer = told(client, stranger)

    assert answer.pop("as_of")
    assert answer == {
        "sector": "school", "total": 0, "older": 0, "without_subject": 0, "without_stage": None,
        "without_school_form": None, "not_counted": 0, "older_rules": 0, "lines": [],
    }  # fmt: skip


def test_the_rules_are_asked_of_an_entry_once_however_many_there_are(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cache of a fixed size, read in one order, meets none again once entries outnumber its places."""
    asked: list[Known] = []

    def counting(known: Known, hand: Hand) -> Facets:
        asked.append(known)
        return NO_FACETS

    monkeypatch.setattr(register_known, "facets_of", counting)
    monkeypatch.setattr(register_known, "_told", {})
    rows = [
        {
            "id": number, "title": f"Rahmenplan {number}", "country": "DE-NW", "url": None,
            "register_status": "unchecked", "sector_iri": SCHOOL_SECTOR, "by_title": True,
            "subject_key": None, "grade_from": None, "grade_to": None, "school_form": None,
        }
        for number in range(9_000)
    ]  # fmt: skip

    first = known_addresses(rows)
    assert (len(first), len(asked)) == (9_000, 9_000)
    assert known_addresses(rows) == first
    assert len(asked) == 9_000
    # one written anew is asked for, and what is no longer there is not kept
    known_addresses([rows[0] | {"title": "Lehrplan Neu"}])
    assert len(asked) == 9_001
    known_addresses(rows[:2])
    assert len(asked) == 9_003
