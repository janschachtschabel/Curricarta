"""What a search in the wording of curricula finds (plan M4 A5; app/db/wording_search.py): by which word, in
which documents, in which order, and how a passage is shown."""

import re
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.db.wording_search import OnlyStopWords, SearchPage
from tests.db.l1 import CV, add_entity, add_node, add_statement
from tests.db.searched_plans import LIGHT, a_draft, a_plan, an_entry, freeze_rows, numbers, search, told
from tests.db.test_wording_search import connection

pytestmark = pytest.mark.pg
__all__ = ["connection"]  # the fixture, shared


# --- what is found


def test_a_section_is_found_by_a_word_of_its_wording(connection: psycopg.Connection) -> None:
    plan = a_plan(connection, LIGHT, title="Physik")

    page = search(connection, "Brechung")

    [found] = page.documents
    assert (found.id, found.sections, found.whole, found.state) == (plan, 1, True, "published")
    [hit] = found.first
    assert hit.title is not None
    assert hit.excerpt is not None
    assert [(piece.text, piece.hit) for piece in hit.title] == [("Optik", False)]
    assert [(piece.text, piece.hit) for piece in hit.excerpt] == [
        ("Sie beschreiben die ", False), ("Brechung", True), (" des Lichts.", False),
    ]  # fmt: skip
    assert page.total == 1
    assert numbers(page) == (1, 0, 0, 0)


def test_all_words_stand_in_one_section(connection: psycopg.Connection) -> None:
    a_plan(connection, LIGHT)

    assert search(connection, "Optik Brechung").total == 1, "one in its title, the other beneath"
    assert search(connection, "Brechung Temperaturen").total == 0


@pytest.mark.parametrize(
    ("typed", "stands"),
    [("Übun", "Sie lösen Übungen."), ("Länd", "Sie nennen die Länder."), ("Größ", "Sie messen Größen."),
     ("übungen", "Eine Übung."), ("Straß", "Die Straßen der Stadt."), ("Lichts", "Das Licht.")],
)  # fmt: skip
def test_an_unfinished_word_with_an_umlaut_is_found(
    connection: psycopg.Connection, typed: str, stands: str
) -> None:
    a_plan(connection, {"Thema": [stands]})

    [found] = search(connection, typed).documents
    assert found.first[0].excerpt is not None
    assert [piece.text for piece in found.first[0].excerpt if piece.hit] != [], "and it is marked"


def test_the_last_word_alone_may_be_a_beginning(connection: psycopg.Connection) -> None:
    a_plan(connection, {"Thema": ["Sie lösen Übungen zur Brechung."]})

    assert search(connection, "Brechung Übun").total == 1
    assert search(connection, "Übun Brechung").total == 0
    assert search(connection, "Br").total == 0, "two signs are no beginning"
    assert search(connection, "Bre").total == 1


@pytest.mark.parametrize(
    "stands",
    ["Pru\u0308fung", "Prü\u00adfung", "die\u00a0Prüfung\u00a0selbst", "Prü-\nfung", "Prü\u00ad\nfung",
     "Übung/Prüfung", "Übung.Prüfung", "Prüfung\u2011Wissen"],
)  # fmt: skip
@pytest.mark.parametrize("typed", ["Prüfung", "Pru\u0308fung"])
def test_a_text_is_found_however_it_is_spelt(connection: psycopg.Connection, stands: str, typed: str) -> None:
    a_plan(connection, {stands.replace("\n", " ") if "-" not in stands else "Thema": [stands]})

    [found] = search(connection, typed).documents
    assert found.first[0].excerpt is not None
    [marked] = [piece.text for piece in found.first[0].excerpt if piece.hit]
    assert marked.startswith("Prüfung")
    said = "".join(piece.text for piece in found.first[0].excerpt)
    assert not set(said) & {"\x01", "\x02", "\x03"}


def test_a_sign_between_two_words_is_shown_as_it_stands(connection: psycopg.Connection) -> None:
    a_plan(connection, {"Strom/Spannung": ["In 5/6 und 7-8: Strom/Spannung, z.B. 1.5 Volt."]})

    for term in ("Spannung", "5/6", "6", "8", "1.5", "z.B. Strom", "strom/spannung"):
        [found] = search(connection, term).documents
        [hit] = found.first
        assert "".join(piece.text for piece in hit.title or ()) == "Strom/Spannung"
        said = "".join(piece.text for piece in hit.excerpt or ())
        assert said == "In 5/6 und 7-8: Strom/Spannung, z.B. 1.5 Volt.", term


@pytest.mark.parametrize(
    "said",
    [
        "Sie schreiben <ie> und <Dehnung hier> vor Licht",
        "für a<b und c>d gilt Licht", "<b>Licht</b> und </Kraft>", "<!-- Licht --> Kraft", "<?xml Licht ?>",
        "Licht &amp; Kraft", "&Licht; Kraft", "&#x41; Licht", "A&B Licht",
        "http://www.kraft.example/licht?wort=Licht#Kraft", "www.kraft.example Licht",
        "mailto:kraft@licht.example",
        "~Licht +Kraft +2a", "Kap.3 Licht", "§3.Licht", "Licht.5 -7 5e-3", "C:\\Licht\\Kraft",
        "_Licht_ Kraft", "Licht--Kraft", "Licht#Kraft %Kraft $Licht",
    ],
)  # fmt: skip
def test_no_sign_swallows_the_words_beside_it(connection: psycopg.Connection, said: str) -> None:
    """The parser takes some of these for one tag, entity, address or number: of a tag it keeps no word, and
    an excerpt leaves it out."""
    a_plan(connection, {said: [said]})

    for word in re.findall(r"[^\W_]+", said):
        try:
            [found] = search(connection, word).documents
        except OnlyStopWords:
            continue
        [hit] = found.first
        assert "".join(piece.text for piece in hit.title or ()) == said, word
        assert "".join(piece.text for piece in hit.excerpt or ()) == said, word
        assert any(piece.hit for piece in hit.excerpt or ()), word


@pytest.mark.parametrize("word", ["und", "oder", "bis", "sowie", "bzw."])
def test_a_hyphen_that_supplements_a_word_stays_at_a_line_end(
    connection: psycopg.Connection, word: str
) -> None:
    a_plan(connection, {"Thema": [f"Prüfungs-\n{word} Lernphasen, unter-\nbissig ge\u2010\r\n bistert"]})

    for term in ("Prüfungs", "Lernphasen", "unterbissig", "gebistert"):
        [hit] = search(connection, term).documents[0].first
        said = "".join(piece.text for piece in hit.excerpt or ())
        assert said == f"Prüfungs- {word} Lernphasen, unterbissig gebistert", term


@pytest.mark.parametrize("term", ["der die und", "und", "?!", "... \u2013"])
def test_words_of_no_meaning_say_so(connection: psycopg.Connection, term: str) -> None:
    a_plan(connection, LIGHT)

    with pytest.raises(OnlyStopWords):
        search(connection, term)


@pytest.mark.parametrize(
    "term",
    ["Brechung & Temperaturen", "Brechung | Temperaturen", "!Brechung", "Brechung:*", "'Brechung'", "Brech:*",
     "Brechung <-> des", "(Brechung", "\\Brechung", "Brechung'", "\\'", "Brechung:A", "a'b\\c:*d", "%", "''"],
)  # fmt: skip
def test_signs_of_the_query_language_are_words(connection: psycopg.Connection, term: str) -> None:
    a_plan(connection, LIGHT)
    plain = {"Brechung", "!Brechung", "Brechung:*", "'Brechung'", "Brech:*", "Brechung <-> des", "(Brechung",
             "\\Brechung", "Brechung'"}  # fmt: skip

    try:
        found = search(connection, term).total
    except OnlyStopWords:
        found = 0

    assert found == (term in plain)


def test_the_other_words_of_a_statement_are_searched_too(connection: psycopg.Connection) -> None:
    plan = a_draft(connection, made := an_entry(connection), {"Thema": []})
    node = connection.execute("SELECT id FROM node").fetchone()
    assert node is not None
    add_statement(
        connection, plan, node[0], verbatim="Sie messen.", lead_in="Die Lernenden können:",
        details=Jsonb({"exampleText": "etwa am Prisma", "crossCuttingMarkers": ["L BNE"]}),
    )  # fmt: skip
    freeze_rows(connection, plan)

    assert made
    assert [search(connection, term).total for term in ("Lernenden", "Prisma", "BNE")] == [1, 1, 0]
    [hit] = search(connection, "Prisma").documents[0].first
    assert "".join(piece.text for piece in hit.excerpt or ()) == "etwa am Prisma"


# --- which documents


def test_the_documents_are_chosen_by_what_they_are(connection: psycopg.Connection) -> None:
    made = an_entry(connection)
    physics = a_plan(connection, LIGHT, title="Physik", made=made)
    a_plan(connection, LIGHT, title="Bayern", regions=["DE-BY"])
    a_plan(connection, LIGHT, title="Werk", regions=[])  # the country of its work: DE-NW

    for key, stage in (("physik", "primary"), ("chemie", "lower_secondary"), ("ethik", "primary")):
        specification = add_entity(connection, "specification")
        connection.execute("ALTER TABLE specification DISABLE TRIGGER USER")
        connection.execute(
            "INSERT INTO specification (id, document_id, key, spec_kind, title)"
            " VALUES (%s, %s, %s, 'curriculum', 'x')",
            (specification, physics, key),
        )
        connection.execute(
            "INSERT INTO specification_facet (specification_id, document_id, subject_key, stages,"
            " subject_basis, grades_basis, stages_basis, forms_basis, rule_version)"
            " VALUES (%s, %s, %s, %s, 'human', 'none', 'human', 'none', 1)",
            (specification, physics, key, [stage]),
        )
    connection.execute("UPDATE vocab_concept SET notation = 'school' WHERE iri = %s", (CV + "sec_school",))

    def titles(**filters: Any) -> set[str | None]:
        page = search(connection, "Brechung", made["owner"], **filters)
        assert page.searched_whole == page.total
        return {found.title for found in page.documents}

    assert titles() == {"Physik", "Bayern", "Werk"}
    assert titles(region="DE-NW") == {"Physik", "Werk"}
    assert titles(subject="physik") == {"Physik"}
    assert titles(subject="physik", stage="primary") == {"Physik"}
    assert titles(subject="physik", stage="lower_secondary") == set(), "of one curriculum, not of two"
    assert titles(subject="philosophie-ethik") == {"Physik"}, "with the finer subjects of its line of the map"
    assert titles(subject="philosophie") == set()
    assert titles(mine=True) == {"Physik"}
    assert titles(sector="school") == {"Physik", "Bayern", "Werk"}
    assert titles(sector="vocational") == set()


def test_a_page_of_what_is_found(connection: psycopg.Connection) -> None:
    said = ["Sie nutzen Prismen."]
    a_plan(connection, {"A": said}, title="einmal")
    a_plan(connection, {"C": said, "B": said, "Die Prismen": [], "D": said, "Prismen": said}, title="oft")
    a_plan(connection, {"A": said, "B": said}, title="zweimal")
    a_plan(connection, {"Prismen": []}, title="im Titel")

    page = search(connection, "Prismen")
    assert [(found.title, found.sections) for found in page.documents] == [
        ("oft", 5), ("im Titel", 1), ("zweimal", 2), ("einmal", 1),
    ], "first what a title names, then where it stands most often"  # fmt: skip
    assert told(page)["oft"] == ["Die Prismen", "Prismen", "C"], "titles first, then as the document goes on"

    second = search(connection, "Prismen", limit=2, offset=2)
    assert [found.title for found in second.documents] == ["zweimal", "einmal"]
    assert second.total == page.total == 4
    assert search(connection, "Prismen", offset=9) == SearchPage([], 4, 4, 0, 0, 0)


def test_sections_go_as_the_document_does(connection: psycopg.Connection) -> None:
    plan = a_draft(connection, an_entry(connection), {"1": ["Prismen."], "2": ["Prismen."]})
    [first, second] = connection.execute("SELECT id FROM node ORDER BY position").fetchall()
    for parent, title in ((second[0], "2.1"), (first[0], "1.1")):
        add_statement(
            connection, plan, add_node(connection, plan, parent, original_title=title), verbatim="Prismen."
        )
    freeze_rows(connection, plan)

    assert told(search(connection, "Prismen")) == {"Lehrplan": ["1", "1.1", "2"]}


def test_a_document_without_words_is_told_as_not_searchable_yet(connection: psycopg.Connection) -> None:
    a_plan(connection, LIGHT)
    connection.execute("DELETE FROM section_words")
    assert search(connection, "Optik") == SearchPage([], 0, 0, 0, 1, 0)

    # one that holds nothing at all has no words to wait for
    connection.execute(
        "INSERT INTO document_measure (document_id, measure, value, rule_version)"
        " SELECT id, 'nodes', 0, 1 FROM document"
    )
    assert search(connection, "Optik") == SearchPage([], 0, 1, 0, 0, 0)


def test_a_superseded_edition_is_found_and_says_so(connection: psycopg.Connection) -> None:
    old = a_plan(connection, LIGHT, title="alt")
    a_plan(connection, LIGHT, title="neu", supersedes_id=old)

    assert {found.title: found.superseded for found in search(connection, "Optik").documents} == {
        "alt": True, "neu": False,
    }  # fmt: skip


def test_a_long_passage_is_cut_and_says_so(connection: psycopg.Connection) -> None:
    around = " ".join(f"Wort{n}" for n in range(200))
    a_plan(connection, {"Thema": [f"{around} Prisma {around}"]})

    [hit] = search(connection, "Prisma").documents[0].first
    said = "".join(piece.text for piece in hit.excerpt or ())
    assert said.startswith("… ")
    assert said.endswith(" …")
    assert "Prisma" in said
    assert len(said) < 600
