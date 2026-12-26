"""What is put right on a published curriculum holds in the draft of its next revision too (plan M4): a fact
set by hand there, or given back to the rules, goes into its copy, and the copy's, until one is published, but
for one a copy itself was given by hand otherwise."""

import asyncio
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.draft_copy import copy_document
from app.db.facet_copies import set_with_copies
from app.db.nodes import lock_tree
from tests.api.interpreted import editor, stranger
from tests.api.test_documents import rows, url
from tests.api.test_facets import AUDITED, Header, at, client, held
from tests.db.l1 import add_specification, publish
from tests.db.test_nodes import waiting_for_a_lock

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "held", "stranger", "url"]  # the fixtures, shared
IRI = "https://example.org/doc/1"


def freeze(url: str, document: UUID) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (IRI, document))


def the_copy(client: TestClient, url: str, editor: Header, document: UUID) -> tuple[UUID, UUID]:
    made = client.post(f"/api/v1/documents/{document}/draft-copy", headers=editor)
    assert made.status_code == 201, made.text
    copy = UUID(made.json()["id"])
    [(specification,)] = rows(url, "SELECT id FROM specification WHERE document_id = %s", copy)
    return copy, specification


def told(client: TestClient, header: Header, document: UUID) -> dict[str, Any]:
    [facets] = client.get(f"/api/v1/documents/{document}/facets", headers=header).json()
    return dict(facets)


def put(client: TestClient, header: Header, place: tuple[UUID, UUID], **body: Any) -> dict[str, Any]:
    revision = told(client, header, place[0])["revision"]
    answer = client.put(at(*place), headers=header, json={"revision": revision} | body)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def test_a_fact_put_right_on_the_published_one_goes_into_the_open_draft_and_back(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    frozen, specification = held[:2]
    freeze(url, frozen)
    copy = the_copy(client, url, editor, frozen)

    put(client, editor, (frozen, specification), subject="chemie", school_forms=["realschule"])

    after = told(client, editor, copy[0])
    assert (after["subject"], after["subject_basis"], after["school_forms"]) == (
        "chemie", "human", ["realschule"],
    )  # fmt: skip
    assert (after["grades_basis"], after["revision"]) == ("wording", 1)
    facts = ["school_forms", "subject"]
    assert rows(url, AUDITED) == [
        ("facet.set", f"document:{frozen}",
         {"specification": str(specification), "revision": 1, "facts": facts}),
        ("facet.set", f"document:{copy[0]}",
         {"specification": str(copy[1]), "revision": 1, "facts": facts, "from": f"document:{frozen}"}),
    ]  # fmt: skip

    put(client, editor, (frozen, specification), subject=None)
    after = told(client, editor, copy[0])
    assert (after["subject"], after["subject_basis"], after["forms_basis"]) == ("physik", "wording", "human")


def test_what_the_draft_was_given_by_hand_otherwise_stays(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    frozen, specification = held[:2]
    put(client, editor, (frozen, specification), subject="chemie", stages=["primary"])
    freeze(url, frozen)
    copy = the_copy(client, url, editor, frozen)
    put(client, editor, copy, subject="biologie")

    # what the copy took along follows, what was set in it does not
    put(client, editor, (frozen, specification), subject="deutsch", stages=["lower_secondary"])
    after = told(client, editor, copy[0])
    assert (after["subject"], after["stages"]) == ("biologie", ["lower_secondary"])
    put(client, editor, (frozen, specification), subject=None)
    assert told(client, editor, copy[0])["subject"] == "biologie"
    # given back to the rules in the draft, it is by no hand there, and follows
    put(client, editor, copy, stages=None)
    put(client, editor, (frozen, specification), stages=["upper_secondary"])
    assert told(client, editor, copy[0])["stages"] == ["upper_secondary"]
    # nothing of the draft changed by that, so nothing is noted of it: of the subject its own alone
    noted = [
        details["facts"] for _, subject, details in rows(url, AUDITED) if subject == f"document:{copy[0]}"
    ]
    assert noted == [["subject"], ["stages"], ["stages"], ["stages"]]


def test_a_draft_s_own_facts_change_no_frozen_revision(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    frozen, _ = held[:2]
    freeze(url, frozen)
    copy = the_copy(client, url, editor, frozen)

    put(client, editor, copy, subject="chemie")

    assert told(client, editor, frozen)["subject"] == "physik"


def test_a_curriculum_the_draft_lacks_is_passed_over(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    frozen, _ = held[:2]
    with psycopg.connect(url, autocommit=True) as connection:
        second = add_specification(connection, frozen, "zweite", title="Deutsch")
    freeze(url, frozen)
    made = client.post(f"/api/v1/documents/{frozen}/draft-copy", headers=editor).json()
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "DELETE FROM specification WHERE document_id = %s AND key = 'zweite'", (made["id"],)
        )

    answer = client.put(at(frozen, second), headers=editor, json={"revision": None, "subject": "chemie"})

    assert answer.status_code == 200, answer.text
    assert told(client, editor, UUID(made["id"]))["subject"] == "physik"


@pytest.mark.parametrize("first", ["the fact", "the copy"])
def test_a_copy_made_beside_has_the_fact_whichever_comes_first(
    url: str, held: tuple[UUID, UUID, Header], first: str
) -> None:
    frozen, specification = held[:2]
    freeze(url, frozen)

    async def both() -> UUID:
        async def fact(connection: psycopg.AsyncConnection) -> None:
            async with connection.transaction():
                await set_with_copies(connection, frozen, specification, None, {"subject": "chemie"})

        async def copy(connection: psycopg.AsyncConnection) -> UUID:
            return await copy_document(connection, frozen)

        async with (
            await psycopg.AsyncConnection.connect(url, autocommit=True) as one,
            await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
            await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
        ):
            before, after = (fact, copy) if first == "the fact" else (copy, fact)
            async with one.transaction():
                made = await before(one)
                beside = asyncio.ensure_future(after(other))
                await waiting_for_a_lock(watcher, other.info.backend_pid)
            waited = await asyncio.wait_for(beside, 20)
            return made or waited  # type: ignore[return-value]

    made = asyncio.run(both(), loop_factory=asyncio.SelectorEventLoop)

    assert rows(
        url, "SELECT subject_key, subject_basis FROM specification_facet WHERE document_id = %s", made
    ) == [("chemie", "human")]


def test_the_trees_are_locked_in_the_order_of_who_takes_over_an_interpretation(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    # the copy's before what it copies (app/db/interpretation_copy.py): else each waits for the other's
    frozen, specification = held[:2]
    (second, _), (third, _) = revisions(client, url, editor, frozen)

    async def beside() -> None:
        async def fact(connection: psycopg.AsyncConnection) -> None:
            async with connection.transaction():
                await set_with_copies(connection, frozen, specification, None, {"subject": "chemie"})

        async with (
            await psycopg.AsyncConnection.connect(url, autocommit=True) as one,
            await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
            await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
        ):
            async with one.transaction():
                await lock_tree(one, third)
                waiting = asyncio.ensure_future(fact(other))
                await waiting_for_a_lock(watcher, other.info.backend_pid)
                for each in (second, frozen):
                    await lock_tree(one, each)
            await asyncio.wait_for(waiting, 20)

    asyncio.run(beside(), loop_factory=asyncio.SelectorEventLoop)

    assert told(client, editor, third)["subject"] == "chemie"


def revisions(client: TestClient, url: str, editor: Header, first: UUID) -> list[tuple[UUID, UUID]]:
    """The curriculum of the first two revisions, frozen, and of the third, a draft."""
    freeze(url, first)
    second = the_copy(client, url, editor, first)
    freeze(url, second[0])
    return [second, the_copy(client, url, editor, second[0])]


def test_a_fact_goes_through_a_frozen_revision_that_waits_for_its_publication(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    copies = revisions(client, url, editor, held[0])

    put(client, editor, held[:2], subject="chemie")

    assert [told(client, editor, copy)["subject"] for copy, _ in copies] == ["chemie", "chemie"]
    assert {
        (subject, details["specification"], details.get("from")) for _, subject, details in rows(url, AUDITED)
    } == {(f"document:{held[0]}", str(held[1]), None)} | {
        (f"document:{copy}", str(specification), f"document:{held[0]}") for copy, specification in copies
    }
    put(client, editor, held[:2], subject=None)
    assert [told(client, editor, copy)["subject"] for copy, _ in copies] == ["physik", "physik"]


def test_a_fact_stops_at_a_published_revision(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    # that one is put right by itself, and what is put right there goes on from there
    second, third = revisions(client, url, editor, held[0])
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, second[0])

    put(client, editor, held[:2], subject="chemie")
    assert [told(client, editor, copy)["subject"] for copy, _ in (second, third)] == ["physik", "physik"]

    put(client, editor, second, subject="deutsch")
    assert told(client, editor, held[0])["subject"] == "chemie"
    assert told(client, editor, third[0])["subject"] == "deutsch"


def test_a_fact_goes_no_further_than_where_a_hand_set_it_otherwise(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    second, third = revisions(client, url, editor, held[0])
    put(client, editor, second, subject="biologie")
    put(client, editor, third, subject=None)

    put(client, editor, held[:2], subject="chemie", stages=["primary"])

    after = [told(client, editor, copy) for copy, _ in (second, third)]
    assert [(facets["subject"], facets["stages"]) for facets in after] == [
        ("biologie", ["primary"]), ("physik", ["primary"]),
    ]  # fmt: skip


def test_a_hand_is_measured_by_the_revision_just_before(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    # the second gave back what the first has by hand; the third's is then its own, not taken along
    put(client, editor, held[:2], subject="chemie")
    second, third = revisions(client, url, editor, held[0])
    put(client, editor, second, subject=None)
    put(client, editor, third, subject="chemie")

    put(client, editor, held[:2], subject="deutsch")

    assert [told(client, editor, copy)["subject"] for copy, _ in (second, third)] == ["deutsch", "chemie"]
