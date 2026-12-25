"""Which rows of a published document others are told of (plan M4v A2): those of its content that are not
rejected, nor under what is, and the confirmed interpretation; what they are not told is not read either."""

import asyncio
import re
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.db import rule_rows, tree, value_rows
from app.db.access import SHOWN
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import REJECTED
from app.db.interpretations import Interpretation, interpretation_of
from app.db.occupations import occupations_of, specifications_said
from app.db.source_queries import SERVICE, Reader
from tests.api.interpreted import editor
from tests.api.reading import (
    DOCUMENT,
    HIDDEN_WORDS,
    NODE,
    RULES,
    STATEMENT,
    TREE,
    Header,
    at,
    client,
    reading,
    rights,
    stranger,
    whole,
)
from tests.api.test_documents import url
from tests.api.whole_document import Whole
from tests.db.concept_rows import merge

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url", "whole"]  # the fixtures, shared


# the rows of the document others are not told of, by the names the builder gives them: rejected or under what
# is, proposed or out of date where only a confirmed reading is told, and how it was worked on
UNTOLD = re.compile(r"rejected|under it|what is|link open|open one|outdated|to a proposal|before|^job|^run")
UNTOLD_TOO = {
    "decomposition open",
    "occupation link open",
    "occupation of occupation link open",
    "concept open",
}


@pytest.mark.parametrize("status", ["unklar", "amtlich"])
def test_a_third_party_sees_no_row_kept_from_them(
    client: TestClient, url: str, whole: Whole, stranger: Header, status: str
) -> None:
    rights(url, whole, status)
    hidden = {str(row): name for name, row in whole.rows.items() if UNTOLD.search(name) or name in UNTOLD_TOO}
    shown = {str(row) for row in whole.rows.values()} - hidden.keys()

    _, sent = reading(client, whole, stranger)
    _, owners = reading(client, whole, whole.header)

    assert sorted(name for row, name in hidden.items() if row in sent) == []
    assert [word for word in HIDDEN_WORDS if word.casefold() in sent.casefold()] == []
    # what is not kept from them they are told, every row the owner is
    assert sorted(row for row in shown if row in owners and row not in sent) == []


def test_what_an_answer_would_drop_is_not_even_read(url: str, whole: Whole) -> None:
    """A value goes with its holder, a mention with the field it stands in, and no answer has a field for a
    decomposition's hash: the queries leave them out before."""
    stranger = Reader(UUID(int=9), sees_all=False)
    asked = stranger.binds() | {"document": whole.document}

    async def read() -> tuple[set[UUID], Interpretation, list[str | None]]:
        async with await psycopg.AsyncConnection.connect(url) as connection:
            tables = [await value_rows._told_rows(connection, each, asked) for each in value_rows.TABLES]
            said = await interpretation_of(connection, whole.document, stranger)
            linked = await occupations_of(connection, whole.document, stranger)
            named = await specifications_said(connection, whole.document, stranger)
            words = [link.mention_text for link in linked]
            words += [link.mention_text for each in named for link in each.links]
            return {row["id"] for rows in tables for row in rows}, said, words

    found, said, words = asyncio.run(read(), loop_factory=asyncio.SelectorEventLoop)

    links = [*said.links, *(link for each in said.decompositions for link in each.links)]
    assert {row.text_hash for row in said.decompositions} == {None}
    assert {(link.text_hash, link.stale) for link in links} == {(None, False)}
    assert (len(words), set(words)) == (2, {None})

    assert sorted(name for name, row in whole.rows.items() if row in found and UNTOLD.search(name)) == []
    assert whole.rows["level_assignment of context"] in found


def test_what_others_are_shown_is_reckoned_for_others_alone(url: str, whole: Whole) -> None:
    """Who edits the document is told every row of it: to work out which others are shown is dear."""
    account = UUID(int=9)
    query = f"WITH RECURSIVE {SHOWN} SELECT id FROM shown"  # noqa: S608 - fixed parts
    with psycopg.connect(url) as connection:
        told = {
            name: {row for (row,) in connection.execute(query, reader.binds() | {"document": whole.document})}
            for name, reader in {
                "owner": Reader(whole.owner, sees_all=False), "editor": Reader(account, sees_all=True),
                "service": SERVICE, "stranger": Reader(account, sees_all=False),
            }.items()
        }  # fmt: skip

    assert told["owner"] == told["editor"] == told["service"] == set()
    assert {whole.rows["node"], whole.rows["statement"]} <= told["stranger"]


def test_the_directory_s_name_of_an_occupation_is_read_for_the_editors_alone(url: str, whole: Whole) -> None:
    async def names(reader: Reader) -> set[str | None]:
        async with await psycopg.AsyncConnection.connect(url) as connection:
            return {link.name for link in await occupations_of(connection, whole.document, reader)}

    def read(reader: Reader) -> set[str | None]:
        return asyncio.run(names(reader), loop_factory=asyncio.SelectorEventLoop)

    assert read(Reader(whole.owner, sees_all=False)) == {None}
    assert read(Reader(UUID(int=9), sees_all=False)) == {None}
    assert None not in read(Reader(UUID(int=9), sees_all=True)) | read(SERVICE)


@pytest.mark.parametrize(
    "query",
    [tree._ANCHORS, rule_rows._ANCHORS, rule_rows._LINKED_STATEMENTS],
    ids=["tree anchors", "rule anchors", "linked statements"],
)
def test_the_words_of_a_row_kept_from_others_are_not_read_where_the_wording_is_open(
    url: str, whole: Whole, query: Any
) -> None:
    rights(url, whole, "amtlich")
    stranger = Reader(UUID(int=9), sees_all=False, verbatim="full").binds() | {"document": whole.document}

    with psycopg.connect(url) as connection:
        read = connection.execute(query, stranger).fetchall()

    found = {value for row in read for value in row if isinstance(value, UUID)}
    assert sorted(name for name, row in whole.rows.items() if row in found and UNTOLD.search(name)) == []
    assert found


def test_a_rejected_part_of_an_assessment_is_not_told(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    part = whole.rows["assessment part"]
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE assessment DISABLE TRIGGER USER")  # the document is frozen
        connection.execute("UPDATE assessment SET review_status_iri = %s WHERE id = %s", (REJECTED, part))

    others, owners = (
        client.get(at(whole, f"{DOCUMENT}/assessments"), headers=each).text
        for each in (stranger, whole.header)
    )

    assert (str(part) in others, str(part) in owners) == (False, True)


def test_a_third_party_sees_no_proposals(
    client: TestClient, url: str, whole: Whole, stranger: Header, editor: Header
) -> None:
    rights(url, whole, "amtlich")

    others, _ = reading(client, whole, stranger, [STATEMENT, NODE, f"{DOCUMENT}/occupations"])

    for row in ("DecompositionOut", "interpretation_rows.LinkOut", "OccupationLinkOut"):
        assert set(others[f"{row}.review_status"]) == {CONFIRMED}, row
    concept = f"/api/v1/concepts/{whole.rows['concept open']}"
    refused = client.get(concept, headers=stranger)
    assert (refused.status_code, refused.json()["code"]) == (404, "no_concept")
    assert client.get(concept, headers=editor).status_code == 200
    found = client.get(f"/api/v1/concepts?q=Strom&document_id={whole.document}", headers=stranger)
    assert (found.status_code, found.json()["code"]) == (403, "not_yours_to_edit")


def test_what_hangs_under_a_rejected_node_is_not_told(
    client: TestClient, whole: Whole, stranger: Header
) -> None:
    document = at(whole, DOCUMENT)
    kept = {
        "statements/{statement rejected}": "no_statement", "statements/{statement under it}": "no_statement",
        "nodes/{node rejected}": "no_node", "nodes/{node under it}": "no_node",
    }  # fmt: skip
    for row, code in kept.items():
        path = f"{document}/interpretation/{row.format_map(whole.rows)}"
        refused = client.get(path, headers=stranger)
        assert (refused.status_code, refused.json()["code"]) == (404, code), row
        assert client.get(path, headers=whole.header).status_code == 200, row

    nodes = client.get(at(whole, TREE), headers=stranger).json()["nodes"]
    assert [child["fields"]["original_title"] for child in nodes[0]["children"]] == ["Offener Bereich"]
    targets = client.get(at(whole, RULES), headers=stranger).json()["targets"]
    assert [each["label"] for each in targets if each["kind"] == "node"] == [
        "1 Arbeit planen",
        "Offener Bereich",
    ]


def test_a_document_whose_top_is_rejected_tells_others_none_of_its_nodes(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE node DISABLE TRIGGER USER")  # the document is frozen
        connection.execute(
            "UPDATE node SET review_status_iri = %s WHERE id = %s", (REJECTED, whole.rows["node"])
        )

    assert client.get(at(whole, TREE), headers=stranger).json()["nodes"] == []
    assert len(client.get(at(whole, TREE), headers=whole.header).json()["nodes"]) == 1


def test_a_proposed_statement_is_told_with_its_status(
    client: TestClient, whole: Whole, stranger: Header
) -> None:
    [node] = client.get(at(whole, TREE), headers=stranger).json()["nodes"]

    assert [each["review_status"].rsplit("#")[1] for each in node["statements"]] == [
        "rev_confirmed", "rev_proposed",
    ]  # fmt: skip


def test_a_rule_s_numbers_are_told_and_nothing_written_in_their_place(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE frame_part DISABLE TRIGGER USER")  # the document is frozen
        connection.execute(
            "UPDATE frame_part SET content = content || %s WHERE id = %s",
            (Jsonb({"maxCount": "Wortlaut einer Zahl"}), whole.rows["rule"]),
        )
        asked = Reader(UUID(int=9), sees_all=False).binds() | {
            "document": whole.document, "stated": False, "rejected": REJECTED, "numbers": rule_rows._NUMBERS,
            "units": None, "kinds": None,
        }  # fmt: skip
        assert "Wortlaut" not in str(connection.execute(rule_rows._RULES, asked).fetchall())

    [rule] = client.get(at(whole, RULES), headers=stranger).json()["rules"]

    assert (rule["kind"], rule["min_count"], rule["max_count"]) == ("selection", 1, None)
    assert (rule["verbatim"], rule["option_texts"]) == (None, [])
    assert rule["amount_unit"].endswith("#unit_lesson")


def test_a_confirmed_link_to_a_merged_proposal_names_what_everybody_sees(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        merge(connection, whole.rows["concept open"], whole.rows["concept"], UUID(int=1))

    read = client.get(at(whole, STATEMENT), headers=stranger).json()

    [decomposition] = read["decompositions"]
    assert [link["concept"]["label"] for link in decomposition["links"]] == ["Strom", "Strom"]
    assert {link["review_status"] for link in decomposition["links"]} == {CONFIRMED}


def test_a_confirmed_link_that_no_longer_applies_is_not_told(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    link = whole.rows["link"]
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE concept_link DISABLE TRIGGER USER")  # the document is frozen
        # what the learners are to be able to: of a statement that is not said of them
        connection.execute("UPDATE concept_link SET relation = 'expresses' WHERE id = %s", (link,))
        connection.execute("ALTER TABLE statement_addressee DISABLE TRIGGER USER")
        connection.execute("DELETE FROM statement_addressee")

    others, owners = (
        client.get(at(whole, STATEMENT), headers=each).text for each in (stranger, whole.header)
    )

    assert (str(link) in others, str(link) in owners) == (False, True)
