"""The way to the next row of a document's interpretation (app/api/interpretation_next.py; plan M3b H3): those
unreviewed, outdated or held back, in the tree's order, their numbers those of the status."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.db.interpretation_status import LinkedTitles, linked_titles
from app.domain.wording import text_hash
from tests.api.interpreted import Interpreted, a_document, at, editor, interpreting, made, stranger
from tests.api.test_documents import client, hidden_from_its_owner, url
from tests.db.concept_rows import add_concept, merge
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, add_node, add_run, add_statement

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared

REJECTED, CONFIRMED = CV + "rev_rejected", CV + "rev_confirmed"


@dataclass(frozen=True)
class Rows:
    """Beside the statement of ``made``, which is the first: what its nodes hold, in the tree's order."""

    under: UUID  # a node under the first
    deep: UUID  # its statement
    beside: UUID  # the first node's sibling, its title linked
    last: UUID  # that one's statement


@pytest.fixture
def rows(url: str, made: Interpreted) -> Rows:
    """Written from the tree's end to its start, so that no order but the tree's gives theirs."""
    document = made.document
    with psycopg.connect(url, autocommit=True) as connection:
        beside = add_node(connection, document, position=2, original_title="Strom messen")
        last = add_statement(connection, document, beside)
        add_decomposition(connection, document, last)
        under = add_node(connection, document, made.node, original_title="Werkzeuge")
        deep = add_statement(connection, document, under)
        add_decomposition(connection, document, deep)
        concept = add_concept(connection, None)
        add_link(connection, document, "node_id", beside, concept, text_hash=text_hash("Strom messen"))
    return Rows(under, deep, beside, last)


def asked(client: TestClient, made: Interpreted, kind: str, header: Any = None, **query: Any) -> Any:
    given = made.header if header is None else header
    return client.get(f"{at(made)}/next", headers=given, params={"kind": kind} | query)


def following(client: TestClient, made: Interpreted, kind: str, **query: Any) -> dict[str, Any]:
    answer = asked(client, made, kind, **query)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def row(kind: str, found: UUID, position: int, total: int) -> dict[str, Any]:
    return {"kind": kind, "id": str(found), "position": position, "total": total}


def none_left(total: int) -> dict[str, Any]:
    return {"kind": None, "id": None, "position": None, "total": total}


def walked(client: TestClient, made: Interpreted, kind: str, direction: str = "forward") -> list[str]:
    ids: list[str] = []
    after: dict[str, Any] = {}
    while (found := following(client, made, kind, direction=direction, **after))["id"] is not None:
        ids.append(found["id"])
        after = {"after": found["id"]}
    return ids


def change(url: str, statement: str, *values: Any) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(statement, values)


def test_the_unreviewed_are_walked_in_the_tree_s_order(
    client: TestClient, made: Interpreted, rows: Rows
) -> None:
    first = following(client, made, "unreviewed")
    assert first == row("statement", made.statement, 1, 4)
    second = following(client, made, "unreviewed", after=made.statement)
    assert second == row("statement", rows.deep, 2, 4)
    third = following(client, made, "unreviewed", after=rows.deep)
    assert third == row("node", rows.beside, 3, 4)
    assert following(client, made, "unreviewed", after=rows.beside) == row("statement", rows.last, 4, 4)
    assert following(client, made, "unreviewed", after=rows.last) == none_left(4)  # it does not start over


def test_they_are_walked_back_too(client: TestClient, made: Interpreted, rows: Rows) -> None:
    order = [str(each) for each in (made.statement, rows.deep, rows.beside, rows.last)]
    assert walked(client, made, "unreviewed", "back") == order[::-1]
    assert following(client, made, "unreviewed", after=rows.last, direction="back")["position"] == 3


def test_a_node_and_a_statement_of_no_kind_are_a_place_to_go_on_from(
    client: TestClient, made: Interpreted, rows: Rows
) -> None:
    # the first node stands before its statement, its child after it
    assert following(client, made, "unreviewed", after=made.node)["id"] == str(made.statement)
    assert following(client, made, "unreviewed", after=rows.under)["id"] == str(rows.deep)
    assert following(client, made, "unreviewed", after=rows.under, direction="back")["id"] == str(
        made.statement
    )


def test_what_is_decided_meanwhile_is_skipped_and_still_a_place(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    decide = "UPDATE decomposition SET review_status_iri = %s WHERE statement_id = ANY(%s)"
    change(url, decide, CONFIRMED, [made.statement, rows.deep])

    found = following(client, made, "unreviewed", after=made.statement)

    assert found == row("node", rows.beside, 1, 2)
    change(url, "UPDATE concept_link SET review_status_iri = %s", REJECTED)
    assert walked(client, made, "unreviewed") == [str(rows.last)]
    change(url, decide, REJECTED, [rows.last])
    assert following(client, made, "unreviewed") == none_left(0)


def test_the_outdated_are_those_not_rejected(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    assert following(client, made, "stale") == none_left(0)
    reword = "UPDATE statement SET verbatim = 'Neu.', text_hash = %s WHERE id = ANY(%s)"
    change(url, reword, text_hash("Neu."), [made.statement, rows.deep, rows.last])
    change(url, "UPDATE node SET original_title = 'Spannung messen' WHERE id = %s", rows.beside)
    change(
        url, "UPDATE decomposition SET review_status_iri = %s WHERE statement_id = %s", CONFIRMED, rows.deep
    )
    content = CV + "kind_content"
    with psycopg.connect(url, autocommit=True) as connection:
        own = add_statement(
            connection, made.document, rows.under, position=2, statement_kind_iri=content, verbatim="Strom"
        )
        add_link(connection, made.document, "statement_id", own, add_concept(connection, None, "Strom"))

    everyone = [str(each) for each in (made.statement, rows.deep, own, rows.beside, rows.last)]
    assert walked(client, made, "stale") == everyone
    assert following(client, made, "unreviewed") == none_left(0)
    assert numbers(client, made) == {"unreviewed": (0, 0), "stale": (4, 1), "held": (0, 0)}

    change(url, "UPDATE decomposition SET review_status_iri = %s", REJECTED)
    assert walked(client, made, "stale") == [str(own), str(rows.beside)]
    assert numbers(client, made)["stale"] == (1, 1)
    change(url, "UPDATE concept_link SET review_status_iri = %s", REJECTED)
    assert following(client, made, "stale") == none_left(0)
    assert numbers(client, made)["stale"] == (0, 0)


def test_a_link_to_a_concept_the_editors_rejected_is_not_to_review(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    # confirming it would come to nothing: it takes another concept, whoever rejected this one
    decide = "UPDATE decomposition SET review_status_iri = %s"
    change(url, decide, CONFIRMED)
    with psycopg.connect(url, autocommit=True) as connection:
        content = add_statement(
            connection, made.document, rows.under, position=2, statement_kind_iri=CV + "kind_content"
        )
        proposed = add_concept(connection, made.document, "Spannung")
        former = add_concept(connection, made.document, "Elektrische Spannung")
        merge(connection, former, proposed, uuid4())  # what the editors decide on is what it leads to
        add_link(connection, made.document, "decomposition_id", made.decomposition, former)
        add_link(connection, made.document, "statement_id", content, proposed)
        add_link(connection, made.document, "node_id", rows.under, proposed, text_hash=text_hash("Werkzeuge"))
    standing = [str(each) for each in (made.statement, rows.under, content, rows.beside)]
    assert walked(client, made, "unreviewed") == standing
    assert numbers(client, made)["unreviewed"] == (2, 2)

    change(url, "UPDATE concept SET review_status_iri = %s WHERE id = %s", REJECTED, proposed)

    assert walked(client, made, "unreviewed") == [str(rows.beside)]
    assert numbers(client, made)["unreviewed"] == (0, 1)
    # the decomposition itself is still to review, whatever becomes of its concept
    change(url, f"{decide} WHERE id = %s", CV + "rev_proposed", made.decomposition)
    assert walked(client, made, "unreviewed") == [str(made.statement), str(rows.beside)]


def test_a_title_reads_the_same_however_it_is_set(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    change(url, "UPDATE node SET original_title = '2.1 Strom  messen' WHERE id = %s", rows.beside)
    assert following(client, made, "unreviewed", after=rows.deep)["id"] == str(rows.beside)
    change(url, "UPDATE node SET review_status_iri = %s WHERE id = %s", REJECTED, rows.beside)
    assert following(client, made, "unreviewed", after=rows.deep)["id"] == str(rows.last)
    assert numbers(client, made)["unreviewed"] == (3, 0)


def test_the_held_back_are_those_the_model_failed_on_or_could_not_be_asked(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    assert following(client, made, "held") == none_left(0)

    with psycopg.connect(url, autocommit=True) as connection:

        def statement(position: int, verbatim: str, hashed: str | None = None) -> dict[str, str]:
            said = add_statement(connection, made.document, rows.under, position=position, verbatim=verbatim)
            return {"statement": str(said), "text_hash": text_hash(verbatim) if hashed is None else hashed}

        def ran(**notes: Any) -> None:
            run = add_run(connection, made.document, "stage_N1")
            result = {"part": "decompose", "empty": [], "cut": [], "unformed": []} | notes
            connection.execute("UPDATE extraction_run SET result = %s WHERE id = %s", (Jsonb(result), run))

        long, before = statement(5, "Sie lesen lang."), statement(6, "Sie lesen länger.")
        cut, unformed = statement(4, "Sie prüfen."), statement(3, "Sie bauen.")
        reworded = statement(2, "Sie planen neu.", "0" * 64)
        ran(cut=[cut | {"cap": 1}], unformed=[unformed, reworded], too_long=[before])
        ran(too_long=[long, reworded])  # what was too long for the run before it may be asked by now

    assert walked(client, made, "held") == [each["statement"] for each in (unformed, cut, long)]
    assert numbers(client, made)["held"] == (3, 0)
    told = client.get(at(made), headers=made.header).json()["statements"]
    assert {name: told[name] for name in ("due", "cut", "unformed", "too_long")} == {
        "due": 2, "cut": 1, "unformed": 1, "too_long": 1,
    }  # fmt: skip


def numbers(client: TestClient, made: Interpreted) -> dict[str, tuple[int, int]]:
    """Of each kind the statements and the titles the status counts, which come to what the way there says."""
    status = client.get(at(made), headers=made.header).json()
    statements, titles = status["statements"], status["titles"]
    told = {
        "unreviewed": (statements["unreviewed"], titles["unreviewed"]),
        "stale": (statements["stale"], titles["stale"]),
        "held": (statements["cut"] + statements["unformed"] + statements["too_long"], 0),
    }
    for kind, (of_statements, of_titles) in told.items():
        assert following(client, made, kind)["total"] == of_statements + of_titles, kind
    return told


def test_the_numbers_are_those_of_the_status(client: TestClient, made: Interpreted, rows: Rows) -> None:
    assert numbers(client, made) == {"unreviewed": (3, 1), "stale": (0, 0), "held": (0, 0)}


def test_what_a_person_wrote_is_walked_as_what_the_model_did(
    client: TestClient, url: str, made: Interpreted, rows: Rows
) -> None:
    human, by_hand = CV + "orig_human", CV + "meth_manual"
    change(url, "UPDATE decomposition SET origin_iri = %s", human)
    change(
        url, "UPDATE concept_link SET origin_iri = %s, method_iri = %s, review_status_iri = %s",
        human, by_hand, CONFIRMED,
    )  # fmt: skip
    order = [str(each) for each in (made.statement, rows.deep, rows.last)]
    assert walked(client, made, "unreviewed") == order  # taken back, it is to review; as chosen, it is not

    change(url, "UPDATE node SET original_title = 'Spannung messen' WHERE id = %s", rows.beside)
    change(url, "UPDATE statement SET verbatim = 'Neu.', text_hash = %s", text_hash("Neu."))
    assert walked(client, made, "stale") == [*order[:2], str(rows.beside), order[2]]
    assert numbers(client, made) == {"unreviewed": (0, 0), "stale": (3, 1), "held": (0, 0)}


@pytest.mark.parametrize("module", ["app.api.interpretation", "app.db.interpretation_next"])
def test_titles_and_statements_are_read_as_of_one_moment(
    client: TestClient, url: str, made: Interpreted, rows: Rows, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    async def decided_meanwhile(connection: psycopg.AsyncConnection, document: UUID) -> LinkedTitles:
        change(url, "UPDATE concept_link SET review_status_iri = %s", CONFIRMED)
        change(url, "UPDATE decomposition SET review_status_iri = %s", CONFIRMED)
        return await linked_titles(connection, document)

    monkeypatch.setattr(f"{module}.linked_titles", decided_meanwhile)
    if module == "app.api.interpretation":
        told = client.get(at(made), headers=made.header).json()
        assert (told["statements"]["unreviewed"], told["titles"]["unreviewed"]) == (3, 1)
    else:
        assert following(client, made, "unreviewed") == row("statement", made.statement, 1, 4)


def test_a_place_that_is_not_of_the_document_is_none(client: TestClient, url: str, made: Interpreted) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    for place in (uuid4(), other.statement, other.node, made.document):
        refused = asked(client, made, "unreviewed", after=place)
        assert (refused.status_code, refused.json()["code"]) == (404, "no_statement")


@pytest.mark.parametrize("query", [{"kind": "decided"}, {"direction": "up"}, {"after": "erste"}])
def test_what_is_asked_for_is_one_of_those_named(client: TestClient, made: Interpreted, query: Any) -> None:
    refused = asked(client, made, **({"kind": "stale"} | query))
    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")


def test_who_may_not_read_the_document_is_led_nowhere(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str], editor: dict[str, str]
) -> None:
    refused = asked(client, made, "unreviewed", stranger, after=made.statement)
    assert (refused.status_code, refused.json()["code"]) == (404, "no_document")
    assert client.get(f"{at(made)}/next", params={"kind": "stale"}).status_code == 401
    assert asked(client, made, "unreviewed", editor).status_code == 200
    hidden_from_its_owner(url, str(made.document))
    refused = asked(client, made, "unreviewed")
    assert (refused.status_code, refused.json()["code"]) == (403, "file_hidden")
