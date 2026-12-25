"""What the editors' list proposes for drafts that lack their work (plan M4 A2, app/db/settling.py): of the
works the editors may know of here, held against the other drafts of the list whatever part of it is read."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.api.interpreted import editor
from tests.api.settling import Header, Pile, client, listed, pile, row_of, settle, work_off
from tests.api.test_document_units import a_run
from tests.api.test_documents import url

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "url"]  # the fixtures, shared
SHORT = "physik-gymnasium-5-10"
NEW = {"id": None, "title": "Physik, Gymnasium, Klassen 5 bis 10", "region": "DE-NW", "short_title": SHORT}


def a_work(url: str, short: str = SHORT, title: str = "Physik am Gymnasium", iri: str | None = None) -> UUID:
    made = uuid4()
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'work')", (made,))
        connection.execute(
            "INSERT INTO work (id, title, region, short_title, iri) VALUES (%s, %s, 'DE-NW', %s, %s)",
            (made, title, short, iri),
        )
    return made


def proposal_of(client: TestClient, header: Header, document: str) -> dict[str, Any]:
    return dict(row_of(client, header, document)["proposal"])


def test_a_work_that_is_there_is_proposed(client: TestClient, url: str, pile: Pile, editor: Header) -> None:
    document, there = pile.add(), a_work(url)

    said = proposal_of(client, editor, document)

    assert said["work"] == {
        "id": str(there), "title": "Physik am Gymnasium", "region": "DE-NW", "short_title": SHORT,
    }  # fmt: skip
    assert (said["unsure"], said["similar_works"]) == ([], [])


def test_works_that_may_be_the_draft_s_are_named_and_none_is_proposed(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document, there = pile.add(), a_work(url, "lp-physik", "Lehrplan Physik")

    said = proposal_of(client, editor, document)

    assert (said["work"], said["unsure"]) == (None, ["similar"])
    assert said["similar_works"] == [
        {"id": str(there), "title": "Lehrplan Physik", "region": "DE-NW", "short_title": "lp-physik"}
    ]


@pytest.mark.parametrize("hidden", ["upload", "import"])
def test_a_work_known_by_hidden_documents_alone_is_not_told(
    client: TestClient, url: str, pile: Pile, editor: Header, hidden: str
) -> None:
    document, work = pile.add(), a_work(url)
    if hidden == "upload":
        Pile(url, "Fremde", shared=False).add(work_id=work)
    else:
        pile.add(work_id=work, mem_iri="https://example.org/lp/1", mem_land_iri="https://example.org/lp/land",
                 mem_class_iri="https://example.org/lp/plan", mem_attribution="Erfunden")  # fmt: skip
    assert proposal_of(client, editor, document)["work"] == NEW

    pile.add(work_id=work, checked=False)  # one the editors see, though it is not on the list

    assert proposal_of(client, editor, document)["work"]["id"] == str(work)


def test_an_issuer_is_taken_of_the_same_file_but_of_no_hidden_document(
    client: TestClient, pile: Pile, editor: Header, url: str
) -> None:
    document = pile.add()
    private = Pile(url, "Fremde", shared=False)
    with psycopg.connect(url, autocommit=True) as connection:  # the same file, uploaded by another
        connection.execute(
            "UPDATE source SET file_id = (SELECT file_id FROM source WHERE id = %s) WHERE id = %s",
            (pile.made["source"], private.made["source"]),
        )
    private.add(issuer="Geheimamt")
    assert proposal_of(client, editor, document)["issuer"] is None

    pile.add(issuer="Ministerium", regions=["DE-BY"])

    assert proposal_of(client, editor, document)["issuer"] == "Ministerium"


def test_two_drafts_of_one_new_work_name_each_other_whatever_part_is_read(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    first, second = pile.add("Lehrplan Physik"), pile.add("Kernlehrplan Physik")

    [alone] = listed(client, editor, state="gaps", limit=1)["entries"]
    other = proposal_of(client, editor, first)

    assert alone["id"] == second
    assert (alone["proposal"]["work"], other["work"]) == (NEW, NEW)
    assert alone["proposal"]["same_work"] == [{"id": first, "title": "Lehrplan Physik"}]
    assert other["same_work"] == [{"id": second, "title": "Kernlehrplan Physik"}]

    # the work is made for the first: the second is offered it
    settle(client, editor, row_of(client, editor, first))
    offered = proposal_of(client, editor, second)
    assert offered["work"]["id"] == row_of(client, editor, first)["work"]["id"]
    assert offered["same_work"] == []


@pytest.mark.parametrize("place", ["title", "named", "field_text", "institution"])
def test_a_word_the_work_would_not_say_leaves_none_wherever_it_stands(
    client: TestClient, url: str, pile: Pile, editor: Header, place: str
) -> None:
    words: dict[str, Any] = {"title": "Physik Grundkurs", "named": "Physik Grundkurs Gymnasium Klassen 5-10"}
    document = pile.add(**{place: words[place]} if place in words else {})
    with psycopg.connect(url, autocommit=True) as connection:
        if place == "field_text":
            connection.execute("UPDATE specification SET field_text = 'Physik bilingual'")
        if place == "institution":
            said = {"institutionText": "Gymnasium, Abendgymnasium"}
            connection.execute("UPDATE specification SET applicability = %s", (Jsonb(said),))

    told = proposal_of(client, editor, document)

    assert (told["work"], told["unsure"], told["edition"]) == (None, ["variant"], "2019")

    assert told["unfinished_work"] == {"title": NEW["title"], "short_title": SHORT}  # to go on with


def test_a_stage_is_proposed_where_no_grades_are_known(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    graded, staged = pile.add(), pile.add(named="Physik Gymnasium, Sekundarstufe II")

    said = proposal_of(client, editor, staged)

    assert (said["work"]["title"], said["work"]["short_title"], said["unfinished_work"]) == (
        "Physik, Gymnasium, Sekundarstufe II", "physik-gymnasium-sek-ii", None,
    )  # fmt: skip
    assert proposal_of(client, editor, graded)["work"] == NEW  # of other grades than the stage has
    # what X1 read of the time: a part of the stage alone
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE specification SET applicability = %s WHERE document_id = %s",
            (Jsonb({"timeText": "Einführungsphase der Sekundarstufe II"}), staged),
        )
    assert proposal_of(client, editor, staged)["unsure"] == ["variant"]


@pytest.mark.parametrize(
    ("held", "offered"),
    [
        ({}, True),
        ({"edition": "2019", "issued": None}, True),
        ({"edition": "2004"}, False),
        ({"issued": "2004"}, False),
        ({"issued": None}, False),
        ({"valid_from": "2019-08-01", "issued": "2018"}, False),  # of which year nobody says
        ({"title": "Evangelische Physik"}, False),
        ({"named": "Physik Leistungskurs Gymnasium Klassen 5-10"}, False),
    ],
)
def test_a_work_is_offered_where_what_it_holds_is_of_the_same_plan(
    client: TestClient, url: str, pile: Pile, editor: Header, held: dict[str, Any], offered: bool
) -> None:
    document, there = pile.add(), a_work(url)
    pile.add(work_id=there, checked=False, **held)

    said = proposal_of(client, editor, document)

    assert (said["work"] or {}).get("id") == (str(there) if offered else None)
    assert [work["id"] for work in said["similar_works"]] == ([] if offered else [str(there)])


def test_a_draft_copy_is_offered_no_work(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Any
) -> None:
    document = pile.add()
    settle(client, editor, row_of(client, editor, document))
    work_off(url, tmp_path)
    at = f"/api/v1/documents/{document}"
    assert client.post(f"{at}/freeze", headers=editor).status_code == 200

    copied = client.post(f"{at}/draft-copy", headers=editor)
    assert copied.status_code == 201, copied.text
    copy = copied.json()["id"]
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET edition = NULL WHERE id = %s", (copy,))

    row = row_of(client, editor, copy)
    assert (row["named"], row["revision"], row["proposal"]) == (True, 2, None)


def test_a_taken_iri_stops_its_row_and_says_so(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Any
) -> None:
    first = pile.add()
    settle(client, editor, row_of(client, editor, first))
    second = pile.add()
    settle(client, editor, row_of(client, editor, second))
    work_off(url, tmp_path)
    assert [row["state"] for row in listed(client, editor)["entries"]] == ["ready", "ready"]

    frozen, refused = (
        client.post(f"/api/v1/documents/{document}/freeze", headers=editor) for document in (first, second)
    )

    assert frozen.status_code == 200, frozen.text
    assert (refused.status_code, refused.json()["code"]) == (409, "iri_taken")
    assert refused.json()["details"] == {"iri": frozen.json()["iri"]}
    assert row_of(client, editor, second)["state"] == "ready"


def test_a_draft_that_lacks_nothing_is_offered_nothing(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add(work_id=a_work(url), issuer="Ministerium", edition="2019")

    row = row_of(client, editor, document)
    a_run(url, document, "X6")

    assert (row["missing"], row["proposal"], row["state"]) == ([], None, "ready")
    assert row_of(client, editor, document)["state"] == "check_owed"


def test_a_row_says_what_its_curricula_are_told_differently_of(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO source_seed (source_id, dataset, seed_key, subject_key, grade_from, grade_to)"
            " VALUES (%s, 'laenderrecherche', 'a', 'chemie', 5, 10)",
            (pile.made["source"],),
        )

    row = row_of(client, editor, document)

    assert row["disagrees"] == ["subject"] == row["facets"][0]["disagrees"]
    assert (row["proposal"]["work"], row["proposal"]["unsure"]) == (None, ["subject"])
