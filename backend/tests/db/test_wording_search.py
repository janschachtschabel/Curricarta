"""The search in the wording of curricula (plan M4 A5; app/db/wording_search.py): first the right, then the
word. What a reader may not see changes neither the answer nor what is read for it. What is found by which
word: test_wording_found.py."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.migrate import migrate
from app.db.wording_search import SearchPage
from tests.db.l1 import add_node, add_statement, seed_vocabulary
from tests.db.searched_plans import (
    LIGHT,
    REJECTED,
    STRANGER,
    a_draft,
    a_plan,
    an_entry,
    freeze_rows,
    numbers,
    search,
    set_rights,
    told,
)

pytestmark = pytest.mark.pg


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_vocabulary(opened)
        yield opened


# --- first the right


@pytest.mark.parametrize("rights", ["unklar", "geschuetzt"])
def test_a_word_of_a_hidden_wording_is_as_none(connection: psycopg.Connection, rights: str) -> None:
    a_plan(connection, LIGHT, rights=rights)

    hidden, unknown = (search(connection, term) for term in ("Brechung", "Quastenflosser"))

    assert hidden == unknown == SearchPage([], 0, 0, 1, 0, 0)
    assert search(connection, "Brechung", verbatim="quote").total == 0


def test_a_title_is_found_whatever_the_rights(connection: psycopg.Connection) -> None:
    a_plan(connection, LIGHT, rights="unklar", title="Physik")

    page = search(connection, "Optik")

    [found] = page.documents
    assert (found.whole, found.sections, numbers(page)) == (False, 1, (0, 1, 0, 0))
    [hit] = found.first
    assert [(piece.text, piece.hit) for piece in hit.title or ()] == [("Optik", True)]
    assert hit.excerpt is None
    # nor does a word beneath the title say that it stands there
    assert search(connection, "Optik Brechung").total == 0


def test_a_title_found_shows_nothing_of_the_hidden_wording_beneath(connection: psycopg.Connection) -> None:
    a_plan(connection, {"Optik": ["Die Optik der Linsen."]}, rights="unklar")

    [hit] = search(connection, "Optik").documents[0].first

    assert hit.excerpt is None, "nor that the word stands there too"


def test_an_editor_searches_every_published_wording(connection: psycopg.Connection) -> None:
    a_plan(connection, LIGHT, rights="unklar")
    a_plan(connection, LIGHT, published=False)

    page = search(connection, "Brechung", sees_all=True)

    assert (page.total, numbers(page)) == (1, (1, 0, 0, 0)), "another's that is not published is on no map"


def test_nothing_below_a_rejected_node_is_found(connection: psycopg.Connection) -> None:
    made = an_entry(connection)
    for frozen in (True, False):
        plan = a_draft(connection, made, {"Thema": ["Sie messen."]}, title=str(frozen))
        [(top,)] = connection.execute("SELECT id FROM node WHERE document_id = %s", (plan,)).fetchall()
        gone = add_node(connection, plan, top, original_title="Verworfenes", review_status_iri=REJECTED)
        below = add_node(connection, plan, gone, original_title="Darunter")
        deep = add_node(connection, plan, below, original_title="Tief")
        for node in (gone, below, deep):
            add_statement(connection, plan, node, verbatim="Sie erkunden Quastenflosser.")
        add_statement(
            connection, plan, top, position=2, verbatim="Einst Quastenflosser.", review_status_iri=REJECTED
        )
        if frozen:
            freeze_rows(connection, plan)

    for who in (STRANGER, made["owner"]):
        for term in ("Quastenflosser", "Verworfenes", "Darunter", "Tief"):
            assert search(connection, term, who).total == 0, term
    assert search(connection, "messen", made["owner"]).total == 2


def test_a_rejected_statement_is_in_no_excerpt(connection: psycopg.Connection) -> None:
    plan = a_draft(connection, an_entry(connection), {"Optik": ["Brechung.", "Brechung: Brechung, Optik."]})
    connection.execute("UPDATE statement SET review_status_iri = %s WHERE position = 2", (REJECTED,))
    freeze_rows(connection, plan)

    for term in ("Brechung", "Optik"):
        [hit] = search(connection, term).documents[0].first
        assert "".join(piece.text for piece in hit.excerpt or ()) == (
            "Brechung." if term == "Brechung" else ""
        )


def test_rights_withdrawn_close_the_wording_at_once(connection: psycopg.Connection) -> None:
    plan = a_plan(connection, LIGHT, made=(made := an_entry(connection)))
    assert search(connection, "Brechung").total == 1

    set_rights(connection, made["source"], "geschuetzt")
    assert search(connection, "Brechung") == SearchPage([], 0, 0, 1, 0, 0)
    assert search(connection, "Optik").documents[0].first[0].excerpt is None

    connection.execute("DELETE FROM publication WHERE document_id = %s", (plan,))
    assert search(connection, "Optik") == SearchPage([], 0, 0, 0, 0, 0)


def test_no_row_the_words_were_told_from_changes_after(connection: psycopg.Connection) -> None:
    """The stored words cannot outlive a decision on a row: a frozen document takes none."""
    a_plan(connection, LIGHT)

    for table in ("node", "statement"):
        with pytest.raises(errors.ObjectNotInPrerequisiteState):
            connection.execute(f"UPDATE {table} SET review_status_iri = %s", (REJECTED,))  # noqa: S608


def test_the_wording_of_a_revision_on_no_map_is_not_searched(connection: psycopg.Connection) -> None:
    made, iri = an_entry(connection), "https://example.org/doc/a"
    first = a_plan(connection, {"Alt": ["Sie sehen Prismen."]}, made=made, iri=iri, title="eins")
    a_plan(
        connection, {"Neu": ["Sie sehen Linsen."]}, made=made, iri=iri, title="zwei", revision=2,
        copy_of=first,
    )  # fmt: skip

    assert told(search(connection, "Prismen")) == {}
    assert told(search(connection, "Linsen")) == {"zwei": ["Neu"]}


# --- what is the reader's own


def test_an_owner_finds_their_own_draft(connection: psycopg.Connection) -> None:
    made = an_entry(connection, "unklar")
    a_draft(connection, made, LIGHT, title="Entwurf")
    a_plan(connection, LIGHT, made=made, published=False, title="Fest")

    page = search(connection, "Brechung", made["owner"])

    assert {(found.title, found.state, found.whole) for found in page.documents} == {
        ("Entwurf", "draft", True), ("Fest", "frozen", True),
    }  # fmt: skip
    assert numbers(page) == (2, 0, 0, 0)
    assert search(connection, "Brechung") == SearchPage([], 0, 0, 0, 0, 0)


def test_an_owner_whose_entry_was_closed_finds_nothing_of_it(connection: psycopg.Connection) -> None:
    made = an_entry(connection)
    a_draft(connection, made, LIGHT)
    a_plan(connection, LIGHT, made=made, published=False)
    assert search(connection, "Optik", made["owner"]).total == 2
    published = a_plan(connection, LIGHT, made=made, title="Frei")

    another = an_entry(connection)["owner"]
    connection.execute("UPDATE source SET owner_id = %s", (another,))
    set_rights(connection, made["source"], "unklar")

    # of the published one they are told what any other account is
    assert search(connection, "Brechung", made["owner"]) == SearchPage([], 0, 0, 1, 0, 0)
    [found] = search(connection, "Optik", made["owner"]).documents
    assert (found.id, found.whole) == (published, False)


def test_the_drafts_changed_last_are_searched(connection: psycopg.Connection) -> None:
    made = an_entry(connection)
    drafts = [a_draft(connection, made, LIGHT, title=str(n)) for n in range(12)]
    connection.execute("UPDATE document SET created_at = now() - interval '1 day'")
    # an old one, edited now
    connection.execute("UPDATE document SET edited_at = now() WHERE id = %s", (drafts[0],))
    for at, draft in enumerate(drafts[1:], start=1):
        connection.execute(
            "UPDATE document SET edited_at = now() - make_interval(mins => %s) WHERE id = %s",
            (60 - at, draft),
        )

    page = search(connection, "Brechung", made["owner"])

    assert {found.title for found in page.documents} == {"0", *map(str, range(3, 12))}
    assert (page.total, numbers(page)) == (10, (10, 0, 0, 2))


# --- what is read


def words_read(plan: dict[str, Any]) -> tuple[int, set[str]]:
    """How many rows of section_words the plan read, whether they fit or not, and by what kinds of scan."""
    rows, kinds = 0, set()
    if plan.get("Relation Name") == "section_words":
        dropped = plan.get("Rows Removed by Filter", 0) + plan.get("Rows Removed by Index Recheck", 0)
        rows, kinds = round((plan["Actual Rows"] + dropped) * plan["Actual Loops"]), {plan["Node Type"]}
    for each in plan.get("Plans", []):
        more, other = words_read(each)
        rows, kinds = rows + more, kinds | other
    return rows, kinds


@pytest.mark.parametrize("statistics", ["fresh", "stale", "missing"])
def test_a_search_reads_the_permitted_sections_alone(connection: psycopg.Connection, statistics: str) -> None:
    connection.execute("ALTER TABLE section_words SET (autovacuum_enabled = false)")
    if statistics == "stale":  # told while there was next to nothing
        a_plan(connection, {"Thema": []})
        connection.execute("ANALYZE")
        connection.execute("DELETE FROM publication")
    everywhere = {f"Teil {n}": ["Sie messen Prismen."] for n in range(4)}
    for _ in range(6):
        a_plan(connection, everywhere)
    a_plan(connection, everywhere, rights="unklar")
    if statistics == "fresh":
        connection.execute("ANALYZE")
    permitted, titles_alone = 28, 7
    terms = {"often": "Prismen", "unknown": "Quastenflosser", "hidden": "Geheimnis", "a title": "Teil"}

    def looked_up() -> dict[str, list[int]]:
        read = {}
        for name, term in terms.items():
            plans: list[Any] = []
            page = search(connection, term, plans=plans)
            assert page.searched_whole + page.searched_titles == titles_alone
            counts = []
            for plan in plans:
                rows, kinds = words_read(plan)
                assert "Seq Scan" not in kinds, (name, kinds)
                counts.append(rows)
            read[name] = [rows for rows in counts if rows]
        return read

    before = looked_up()
    assert {name: rows[0] for name, rows in before.items()} == dict.fromkeys(terms, permitted)
    # a page's sections are read once more to be shown: of what is found alone
    assert before["unknown"] == before["hidden"] == [permitted]
    assert before["often"] == [permitted, 24]

    # what others hold changes neither what is found nor what is read
    answers = {name: search(connection, term) for name, term in terms.items()}
    secret = {f"Geheimnis {n}": ["Das Geheimnis der Prismen."] for n in range(30)}
    a_plan(connection, secret, published=False)
    a_plan(connection, secret, rights="unklar", published=False)
    a_draft(connection, an_entry(connection), secret)
    if statistics == "fresh":
        connection.execute("ANALYZE")

    assert looked_up() == before
    assert {name: search(connection, term) for name, term in terms.items()} == answers
