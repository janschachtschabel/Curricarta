"""No second work of a country and short title: neither could be frozen beside the other (plan M4 A2)."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor
from tests.api.settling import Header, Pile, client, pile
from tests.api.test_documents import rows, url

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "url"]  # the fixtures, shared

WORK = {"title": "Physik am Gymnasium", "region": "DE-NW", "short_title": "physik-gym"}


def there_is(url: str, title: str, iri: str | None = None, days: int = 0, **columns: str) -> UUID:
    """A work of the name, made ``days`` ago."""
    made, named = uuid4(), WORK | columns
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'work')", (made,))
        connection.execute(
            "INSERT INTO work (id, title, region, short_title, iri, created_at)"
            " VALUES (%s, %s, %s, %s, %s, now() - make_interval(days => %s))",
            (made, title, named["region"], named["short_title"], iri, days),
        )
    return made


def ask(client: TestClient, header: Header, document: str, **sent: Any) -> tuple[int, Any]:
    answer = client.patch(f"/api/v1/documents/{document}/work", headers=header, json=WORK | sent)
    if answer.status_code == 200:
        return 200, answer.json()["work"]
    return answer.status_code, (answer.json()["code"], answer.json()["details"])


def told(work: UUID | str, title: str = WORK["title"]) -> tuple[int, Any]:
    return 409, ("work_exists", {"work": WORK | {"id": str(work), "title": title}})


def test_a_second_work_of_a_country_and_short_title_is_refused_with_the_first(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    first, second = pile.add(), pile.add()
    _, made = ask(client, editor, first)

    assert ask(client, editor, second, title="Physik, anders benannt", instead_of=None) == told(made["id"])
    assert ask(client, editor, second) == told(made["id"])
    assert rows(url, "SELECT count(*) FROM work") == [(1,)]
    assert rows(url, "SELECT count(*) FROM entity WHERE kind = 'work'") == [(1,)]
    assert rows(url, "SELECT work_id FROM document WHERE id = %s", second) == [(None,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action = 'document.work'") == [(1,)]
    taken = client.patch(
        f"/api/v1/documents/{second}/work", headers=editor, json={"work_id": made["id"], "instead_of": None}
    )
    assert taken.status_code == 200, taken.text


@pytest.mark.parametrize("other", [{"region": "DE-BY"}, {"short_title": "physik-gym-sek-i"}])
def test_one_of_another_country_or_short_title_is_made(
    client: TestClient, url: str, pile: Pile, editor: Header, other: dict[str, str]
) -> None:
    there_is(url, "Physik am Gymnasium")

    assert ask(client, editor, pile.add(), **other)[0] == 200


def test_what_another_set_at_the_document_is_told_first(
    client: TestClient, pile: Pile, editor: Header
) -> None:
    # an answer that was lost, sent once more: the page reads that its work was made
    document = pile.add()
    _, made = ask(client, editor, document, instead_of=None)

    assert ask(client, editor, document, instead_of=None) == (
        409,
        ("work_changed", {"work": WORK | {"id": made["id"]}}),
    )


def test_of_doubles_there_are_the_one_with_its_iri_is_told_else_the_oldest(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    there_is(url, "Neuer", days=1)
    oldest = there_is(url, "Ältester", days=3)
    there_is(url, "Dazwischen", days=2)
    assert ask(client, editor, document) == told(oldest, "Ältester")

    named = there_is(url, "Mit IRI", iri="https://example.org/work/1")
    assert ask(client, editor, document) == told(named, "Mit IRI")


@pytest.mark.parametrize("hidden", ["upload", "import"])
def test_a_work_known_by_hidden_documents_alone_is_not_told(
    client: TestClient, url: str, pile: Pile, editor: Header, hidden: str
) -> None:
    document = pile.add()
    work = there_is(url, "Verborgen", iri="https://example.org/work/1", days=5)
    if hidden == "upload":
        Pile(url, "Andere", shared=False).add(work_id=work)
    else:
        pile.add(
            work_id=work, mem_iri="https://example.org/mem/1", mem_land_iri="https://example.org/mem/land"
        )

    assert ask(client, editor, document) == (409, ("work_exists", {}))

    seen = there_is(url, "Zu sehen")
    assert ask(client, editor, document) == told(seen, "Zu sehen")
    pile.add(work_id=work)  # known by a document of the list too
    assert ask(client, editor, document) == told(work, "Verborgen")
