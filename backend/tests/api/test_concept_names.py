"""Who is told a concept's former names (plan M3b F2): wording that may come from a private document is shown
and searched for the editors, and for who reads the document it is of, asking with that document. To anybody
else a concept answers by its public names alone."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import CONCEPTS, Interpreted, admin, editor, made, stranger
from tests.api.test_documents import client, url
from tests.db.concept_rows import add_concept, merge

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "made", "stranger", "url"]  # the fixtures, shared

# by a word begun, by a whole word, by one that ends as the name does
ASKED = ("Geheimsp", "Geheimspannung", "Übergeheimspannung")


def found(client: TestClient, header: dict[str, str], q: str, made: Interpreted | None = None) -> list[str]:
    params = {"q": q} | ({} if made is None else {"document_id": str(made.document)})
    answer = client.get(CONCEPTS, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    return [hit["label"] for hit in answer.json()]


def named(url: str, concept: object, label: str, role: str) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, %s)",
            (concept, label, label.casefold(), role),
        )


@pytest.mark.parametrize("q", ASKED)
@pytest.mark.parametrize("role", ["hidden", "ambiguous"])
def test_a_former_name_finds_a_concept_for_the_editors_alone(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str],
    editor: dict[str, str], admin: dict[str, str], role: str, q: str,
) -> None:  # fmt: skip
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None, "Potenzial")
    named(url, concept, "Geheimspannung", role)

    assert found(client, stranger, q) == found(client, made.header, q, made) == []
    assert found(client, editor, q) == found(client, admin, q) == ["Potenzial"]


@pytest.mark.parametrize("q", ASKED)
@pytest.mark.parametrize("role", [None, "alt", "hidden"])
def test_a_proposal_merged_away_leads_on_for_who_reads_its_document(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str], editor: dict[str, str],
    role: str | None, q: str,
) -> None:  # fmt: skip
    with psycopg.connect(url, autocommit=True) as connection:
        label = "Geheimspannung" if role is None else "Anderes"
        proposal, into = (
            add_concept(connection, made.document, label),
            add_concept(connection, None, "Potenzial"),
        )
        merge(connection, proposal, into)
    if role is not None:
        named(url, proposal, "Geheimspannung", role)

    assert found(client, stranger, q) == found(client, made.header, q) == []
    assert found(client, made.header, q, made) == ["Potenzial"]
    assert found(client, editor, q) == ["Potenzial"]


@pytest.mark.parametrize("q", ASKED)
def test_public_names_find_a_concept_for_everybody(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str], q: str
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        into = add_concept(connection, None, "Potenzial")
        merge(connection, add_concept(connection, None, "Geheimspannung"), into)  # was itself confirmed
        other = add_concept(connection, None, "Ladung")
    named(url, other, "Geheimspannung", "alt")

    assert sorted(found(client, stranger, q)) == ["Ladung", "Potenzial"]


def test_former_names_are_shown_as_they_are_searched(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str],
    editor: dict[str, str], admin: dict[str, str],
) -> None:  # fmt: skip
    with psycopg.connect(url, autocommit=True) as connection:
        general = add_concept(connection, None, "Potenzial")
        proposal = add_concept(connection, made.document, "Ladung")
    for concept in (general, proposal):
        for label, role in (("Eins", "alt"), ("Zwei", "hidden"), ("Drei", "ambiguous")):
            named(url, concept, label, role)

    def shown(concept: object, header: dict[str, str]) -> set[str]:
        answer = client.get(f"{CONCEPTS}/{concept}", headers=header)
        return {name["label"] for name in answer.json()["names"]}

    every = {"Eins", "Zwei", "Drei"}
    assert shown(general, stranger) == shown(general, made.header) == {"Eins"}
    assert shown(general, editor) == shown(general, admin) == every
    assert shown(proposal, made.header) == every  # of their own document
