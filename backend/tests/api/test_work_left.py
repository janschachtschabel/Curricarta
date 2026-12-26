"""The work a document leaves goes where nothing else holds it (plan M4): a slip in the title of a work made
once is put right by making it again, which its own name would refuse otherwise."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor
from tests.api.settling import Header, Pile, client, pile
from tests.api.test_documents import rows, url
from tests.api.test_work_exists import WORK, ask, there_is, told

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "url"]  # the fixtures, shared
AUDITED = "SELECT details FROM audit_log WHERE action = 'document.work' ORDER BY at DESC, id DESC LIMIT 1"


def take(client: TestClient, header: Header, document: str, work: object) -> tuple[int, Any]:
    answer = client.patch(f"/api/v1/documents/{document}/work", headers=header, json={"work_id": str(work)})
    return answer.status_code, answer.json()


def works(url: str) -> set[str]:
    return {title for (title,) in rows(url, "SELECT title FROM work")}


def test_a_slip_in_the_title_is_put_right_under_the_same_name(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    _, slip = ask(client, editor, document, title="Physk am Gymnasium")

    status, made = ask(client, editor, document, instead_of=slip["id"])

    assert (status, made["title"], made["short_title"]) == (200, WORK["title"], WORK["short_title"])
    assert works(url) == {WORK["title"]}
    assert rows(url, AUDITED) == [({"work": made["id"], "made": True, "deleted": slip["id"]},)]


def test_a_work_taken_instead_lets_go_of_the_one_before(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document, other = pile.add(), there_is(url, "Ein anderes", short_title="anderes")
    _, before = ask(client, editor, document)

    assert take(client, editor, document, other)[0] == 200
    assert works(url) == {"Ein anderes"}
    assert rows(url, AUDITED) == [({"work": str(other), "made": False, "deleted": before["id"]},)]
    # asked for once more it is not left
    assert take(client, editor, document, other)[0] == 200
    assert works(url) == {"Ein anderes"}
    assert rows(url, AUDITED) == [({"work": str(other), "made": False},)]


@pytest.mark.parametrize("held", ["by a document", "by its IRI"])
def test_a_work_held_otherwise_stays_and_its_name_is_refused(
    client: TestClient, url: str, pile: Pile, editor: Header, held: str
) -> None:
    document = pile.add()
    iri = "https://example.org/work/1" if held == "by its IRI" else None
    before = there_is(url, "Gehalten", iri=iri)
    assert take(client, editor, document, before)[0] == 200
    if iri is None:  # one the editors are not told of holds it as well
        Pile(url, "Andere", shared=False).add(work_id=before)

    assert ask(client, editor, document) == told(before, "Gehalten")
    assert ask(client, editor, document, short_title="neu")[0] == 200
    assert works(url) == {"Gehalten", WORK["title"]}


def test_a_refusal_leaves_the_work_as_it_was(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    _, before = ask(client, editor, document)
    there_is(url, "Ein anderes", short_title="anderes")

    assert ask(client, editor, document, short_title="anderes")[0] == 409
    assert take(client, editor, document, uuid4())[0] == 404

    assert [str(work) for (work,) in rows(url, "SELECT work_id FROM document WHERE id = %s", document)] == [
        before["id"]
    ]
    assert works(url) == {WORK["title"], "Ein anderes"}
