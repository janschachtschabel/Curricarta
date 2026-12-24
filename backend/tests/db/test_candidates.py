"""The search for candidate concepts (app/db/candidates.py; plan M3b E3): by words and parts of words, by the
vectors of one model's version, the two ranked together, and by moz anew - among the confirmed concepts and
the document's own proposals alone, always in one order."""

import hashlib
import unicodedata
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.candidates import (
    SEARCHED_SIGNS,
    Candidate,
    Sought,
    Variant,
    candidates_for,
    concept_candidates,
    search_concepts,
)
from app.db.embeddings import halfvec_literal
from tests.db.concept_rows import add_competency, add_concept, confirm, merge
from tests.db.l1 import CV, add_conversion, add_document, add_entity
from tests.db.test_editing import document, one
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

VERSIONS = {"m2v": "0123456789ab/1", "moz": "ba9876543210/1"}
REJECTED = CV + "rev_rejected"
SIGNS = "& | ! ' :* \\ <-> ( \" %"


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def stranger(sync: psycopg.Connection) -> uuid.UUID:
    return add_document(sync, add_conversion(sync, b"\x05" * 32))


def embed(
    sync: psycopg.Connection, subject: uuid.UUID, home: uuid.UUID | None, text: str,
    vector: tuple[float, ...] | None, model: str = "m2v", version: str | None = None,
) -> None:  # fmt: skip
    sync.execute(
        "INSERT INTO embedding (subject_id, document_id, model, model_version, dimensions, text_hash, vector)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s::halfvec)",
        (
            subject, home, model, version or VERSIONS[model], len(vector or (0, 0)),
            hashlib.sha256(text.encode()).hexdigest(), None if vector is None else halfvec_literal(vector),
        ),
    )  # fmt: skip


def seek(
    sync: psycopg.Connection, home: uuid.UUID, text: str, vector: tuple[float, ...] | None = None
) -> Sought:
    """An object of the document that reads ``text``, with its m2v vector where one is given."""
    subject = add_entity(sync, "decomposition")
    if vector is not None:
        embed(sync, subject, home, text, vector)
    return Sought(subject, text)


def known(
    sync: psycopg.Connection, home: uuid.UUID | None, label: str, vector: tuple[float, ...] | None = None,
    **columns: Any,
) -> uuid.UUID:  # fmt: skip
    """A concept, with its m2v vector where one is given."""
    concept = add_concept(sync, home, label, **columns)
    if vector is not None:
        embed(sync, concept, home, label, vector)
    return concept


def name(sync: psycopg.Connection, concept: uuid.UUID, label: str, role: str = "alt") -> None:
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, %s)",
        (concept, label, label.casefold(), role),
    )


async def found(
    connection: psycopg.AsyncConnection, document: Any, sought: Sought, variant: Variant = "text", **how: Any
) -> list[Candidate]:
    how = {"versions": VERSIONS} | how
    return await concept_candidates(connection, sought, document_id=document.id, variant=variant, **how)


async def labels(*args: Any, **how: Any) -> list[str]:
    return [each.label for each in await found(*args, **how)]


@pytest.mark.parametrize(
    ("part", "compound"),
    [
        ("Widerstand", "Reihenwiderstand"), ("Kraft", "Gewichtskraft"), ("Satz", "Nebensatz"),
        ("Messung", "Geschwindigkeitsmessung"), ("Strom", "Wechselstrom"), ("Zahl", "Primzahl"),
        ("Arbeit", "Reibungsarbeit"), ("Mechanische Arbeit", "Reibungsarbeit"), ("Zahl", "Primzahlen"),
        ("Satz", "Nebensätze"), ("Strom", "Wechselstroms"), ("Messung", "Geschwindigkeitsmessungen"),
        ("Zelle", "Pflanzenzellen"), ("Recht", "Menschenrechte"),
    ],
)  # fmt: skip
async def test_a_compound_is_found_by_its_part(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, part: str, compound: str
) -> None:
    concept = known(sync, None, part)
    known(sync, None, "Magnetfeld")

    (alone,) = await found(connection, document, seek(sync, document.id, compound))
    in_a_phrase = await labels(
        connection, document, seek(sync, document.id, f"den Begriff {compound} an einem Beispiel")
    )

    assert alone == Candidate(concept, part, None, {"text": 1}, 1 / 61)
    assert in_a_phrase == [part]
    assert [hit.label for hit in await search_concepts(connection, compound, document_id=None)] == [part]


async def test_a_compound_s_end_goes_before_what_begins_as_it_does(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    for label in ("Pflanzenquelle", "Pflanzenteile", "Pflanzenzelt", "Elle", "Tierische Zelle", "Zelle"):
        known(sync, None, label)

    said = await labels(connection, document, seek(sync, document.id, "den Aufbau von Pflanzenzellen"))

    # the longer end before the shorter, which is a false friend
    assert said[:2] == ["Zelle", "Elle"]
    known(sync, None, "Pflanzenzelle")
    said = await labels(connection, document, seek(sync, document.id, "den Aufbau von Pflanzenzellen"))
    assert said[:3] == ["Pflanzenzelle", "Zelle", "Elle"]


async def test_a_compound_s_other_names_are_found_by_their_part(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    concept = known(sync, None, "Ganzes Objekt")
    name(sync, concept, "Zahl")

    (only,) = await found(connection, document, seek(sync, document.id, "Primzahlen"))

    assert only.concept_id == concept


@pytest.mark.parametrize(
    "word", ["Uhr", "Kräfte", "ab" * 9_000 + "zahl", "x'zahl\\zahl:*zahl&zahl", "٣٣٣٣٣٣٣٣zahl"]
)
async def test_a_word_of_any_length_and_sign_is_parted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, word: str
) -> None:
    known(sync, None, "Zahl")
    known(sync, None, "Kraft")
    expected = {"Uhr": [], "Kräfte": ["Kraft"]}.get(word, ["Zahl"])

    assert await labels(connection, document, seek(sync, document.id, word)) == expected


async def test_the_label_the_text_says_most_of_comes_first(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    for label in ("Elektrischer Widerstand", "Leiter", "Widerstand metallischer Leiter", "Optik"):
        known(sync, None, label)

    said = seek(sync, document.id, "den Widerstand von metallischen Leitern")

    assert await labels(connection, document, said) == [
        "Widerstand metallischer Leiter", "Leiter", "Elektrischer Widerstand",
    ]  # fmt: skip


async def test_a_concept_is_found_once_by_any_name_it_has(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    concept = known(sync, None, "Stromstärke")
    name(sync, concept, "Amperezahl")
    name(sync, concept, "Stromsterke", "hidden")
    # the choice is the model's: that the name needs its context is no reason to keep the concept from it
    name(sync, concept, "Intensität", "ambiguous")
    name(sync, concept, "Elektrik", "context")
    name(sync, concept, "Personalstärke", "counter")

    for text in ("Amperezahl", "Stromsterke", "Intensität"):
        (only,) = await found(connection, document, seek(sync, document.id, text))
        assert (only.concept_id, only.label) == (concept, "Stromstärke")
    for text in ("Elektrik", "Personal"):
        assert await found(connection, document, seek(sync, document.id, text)) == []


async def test_vectors_of_another_version_are_never_compared(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Widerstand", (1.0, 0.0))
    older = known(sync, None, "Ladung")
    embed(sync, older, None, "Ladung", (1.0, 0.0), version="0123456789ab/0")
    other = known(sync, None, "Feld")
    embed(sync, other, None, "Feld", (1.0, 0.0, 0.0), model="moz")
    sought = seek(sync, document.id, "Kapazität", (0.6, 0.8))
    embed(sync, sought.subject_id, document.id, sought.text, (0.0, 1.0, 0.0), version="0123456789ab/2")

    assert await labels(connection, document, sought, "m2v") == ["Widerstand"]
    # nor is another version's of the subject, where the present one has none
    assert await labels(connection, document, sought, "m2v", versions={"m2v": "0123456789ab/0"}) == []


async def test_the_nearest_come_first_and_the_pool_bounds_them(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "fern", (0.0, 1.0))
    known(sync, None, "nah", (1.0, 0.0))
    known(sync, None, "mittel", (0.8, 0.6))
    known(sync, None, "ohne Vektor")
    sought = seek(sync, document.id, "Kapazität", (1.0, 0.0))

    assert await labels(connection, document, sought, "m2v") == ["nah", "mittel", "fern"]
    assert await labels(connection, document, sought, "m2v", pool=2) == ["nah", "mittel"]
    assert await labels(connection, document, sought, "m2v", limit=1) == ["nah"]


@pytest.mark.parametrize("has", ["no row", "no vector", "an older text's vector"])
async def test_a_subject_without_a_vector_is_searched_by_its_words(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, has: str
) -> None:
    known(sync, None, "Widerstand", (0.0, 1.0))
    known(sync, None, "Optik", (1.0, 0.0))
    sought = seek(sync, document.id, "Widerstand")
    if has != "no row":
        before, vector = (sought.text, None) if has == "no vector" else ("Linse", (1.0, 0.0))
        embed(sync, sought.subject_id, document.id, before, vector)

    (only,) = await found(connection, document, sought, "text_m2v_moz")

    assert (only.label, dict(only.ranks)) == ("Widerstand", {"text": 1})
    assert await found(connection, document, sought, "m2v") == []


async def test_words_and_vectors_are_ranked_together(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Spannung", (0.6, 0.8))
    known(sync, None, "Potentialdifferenz", (1.0, 0.0))
    known(sync, None, "Optik", (0.0, 1.0))
    sought = seek(sync, document.id, "Spannung", (1.0, 0.0))

    both, near, far = await found(connection, document, sought, "text_m2v")

    assert (both.label, dict(both.ranks)) == ("Spannung", {"text": 1, "m2v": 2})
    assert both.score == pytest.approx(1 / 61 + 1 / 62)
    assert (near.label, dict(near.ranks), far.label) == ("Potentialdifferenz", {"m2v": 1}, "Optik")


async def test_without_a_version_of_a_model_its_channel_falls_away(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Widerstand", (0.0, 1.0))
    known(sync, None, "Optik", (1.0, 0.0))
    sought = seek(sync, document.id, "Widerstand", (1.0, 0.0))

    assert await labels(connection, document, sought, "text_m2v_moz", versions={}) == ["Widerstand"]
    assert await labels(connection, document, sought, "m2v", versions={}) == []


@pytest.mark.parametrize(
    "text", [SIGNS, f"Widerstand {SIGNS} Spannung", "a\\b 'c' https://example.org/a'b?c=1&d"]
)
async def test_a_label_of_operators_and_quotes_is_searched_as_words(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, text: str
) -> None:
    known(sync, None, "Widerstand")
    known(sync, None, "Spannung")
    known(sync, None, SIGNS + " a")
    expected = {"Widerstand", "Spannung"} if "Widerstand" in text else set()

    assert set(await labels(connection, document, seek(sync, document.id, text))) - {SIGNS + " a"} == expected
    assert {hit.label for hit in await search_concepts(connection, text, document_id=None)} >= expected


@pytest.mark.parametrize("variant", ["text", "m2v", "text_m2v_moz"])
async def test_no_other_document_s_proposal_is_a_candidate(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    stranger: uuid.UUID,
    variant: Variant,
) -> None:
    near = (1.0, 0.0)
    general = known(sync, None, "Widerstand", near)
    own = known(sync, document.id, "Widerstand", near)
    known(sync, stranger, "Widerstand", near)
    # nor is what the editors took out, or what is no content
    known(sync, document.id, "Widerstände", near, review_status_iri=REJECTED)
    merge(sync, known(sync, document.id, "Ohmscher Widerstand", near), general)
    competency = add_competency(sync, None, general, pref_label="Widerstand anwenden")
    embed(sync, competency, None, "Widerstand anwenden", near)

    candidates = await found(connection, document, seek(sync, document.id, "Widerstand", near), variant)

    assert {each.concept_id for each in candidates} == {general, own}


async def test_a_proposal_confirmed_is_every_document_s_candidate(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, stranger: uuid.UUID
) -> None:
    concept = known(sync, stranger, "Widerstand", (1.0, 0.0))
    sought = seek(sync, document.id, "Resistanz", (1.0, 0.0))
    assert await found(connection, document, sought, "m2v") == []

    confirm(sync, concept)

    assert await labels(connection, document, sought, "m2v") == ["Widerstand"]


@pytest.mark.parametrize("variant", ["text", "m2v", "text_m2v", "text_m2v_moz"])
async def test_the_same_question_gives_the_same_list(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, variant: Variant
) -> None:
    alike = [
        known(sync, None, "Widerstand", (0.6, 0.8), qualifier=qualifier) for qualifier in "abcdefgh"
    ]  # fmt: skip
    for concept in alike:
        embed(sync, concept, None, "Widerstand", (0.6, 0.8), model="moz")
    sought = seek(sync, document.id, "Widerstand", (1.0, 0.0))
    embed(sync, sought.subject_id, document.id, sought.text, (1.0, 0.0), model="moz")
    # the rows lie otherwise in the table, the last first
    for concept in reversed(alike):
        sync.execute("UPDATE concept SET revision = revision + 1 WHERE id = %s", (concept,))
        sync.execute("UPDATE embedding SET made_at = now() WHERE subject_id = %s", (concept,))

    first = await found(connection, document, sought, variant, limit=5)

    assert [each.concept_id for each in first] == sorted(alike)[:5]
    assert await found(connection, document, sought, variant, limit=5) == first
    # what the pool leaves out is no chance either
    of_three = await found(connection, document, sought, variant, pool=3)
    assert [each.concept_id for each in of_three] == sorted(alike)[:3]


async def test_a_tie_of_the_two_channels_goes_by_the_id(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # each first in one channel and second in the other
    by_vector = known(sync, None, "Elektrischer Widerstand", (1.0, 0.0))
    by_words = known(sync, None, "Widerstand", (0.6, 0.8))
    sought = seek(sync, document.id, "Widerstand", (1.0, 0.0))

    first, second = await found(connection, document, sought, "text_m2v")

    assert (dict(first.ranks), dict(second.ranks)) == ({"text": 2, "m2v": 1}, {"text": 1, "m2v": 2})
    assert first.score == second.score
    assert [first.concept_id, second.concept_id] == sorted([by_vector, by_words])


async def test_moz_reorders_the_pool_and_adds_nothing(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    place = {"eins": (1.0, 0.0), "zwei": (0.96, 0.28), "drei": (0.8, 0.6), "vier": (0.6, 0.8)}
    concepts = {label: known(sync, None, label, vector) for label, vector in place.items()}
    outside = known(sync, None, "fünf", (0.0, 1.0))
    # moz has the third nearest, then the second; the first and the fourth it has not embedded
    for concept, vector in (
        (concepts["drei"], (0.0, 1.0)),
        (concepts["zwei"], (0.6, 0.8)),
        (outside, (0.0, 1.0)),
    ):
        embed(sync, concept, None, "?", vector, model="moz")
    sought = seek(sync, document.id, "Kapazität", (1.0, 0.0))
    # nor does it count what another version of moz said
    embed(sync, concepts["eins"], None, "?", (0.0, 1.0, 0.0), model="moz", version="ba9876543210/0")
    embed(sync, concepts["drei"], None, "?", (0.0, 1.0, 0.0), model="moz", version="ba9876543210/0")
    before = await found(connection, document, sought, "text_m2v_moz", pool=4)
    embed(sync, sought.subject_id, document.id, sought.text, (0.0, 1.0), model="moz")

    after = await found(connection, document, sought, "text_m2v_moz", pool=4)

    assert [each.label for each in before] == ["eins", "zwei", "drei", "vier"]
    assert [(each.label, dict(each.ranks)) for each in after] == [
        ("drei", {"m2v": 3, "moz": 1}), ("zwei", {"m2v": 2, "moz": 2}), ("eins", {"m2v": 1}),
        ("vier", {"m2v": 4}),
    ]  # fmt: skip
    # the pool is reordered before it is cut
    assert await labels(connection, document, sought, "text_m2v_moz", pool=4, limit=1) == ["drei"]


async def test_a_candidate_comes_with_what_tells_it_from_its_twin(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, stranger: uuid.UUID
) -> None:
    def under(concept: uuid.UUID, broader: uuid.UUID) -> None:
        sync.execute("INSERT INTO concept_broader VALUES (%s, %s)", (concept, broader))

    electric = known(sync, None, "Spannung", qualifier="Elektrik")
    mechanic = known(sync, None, "Spannung", qualifier="Mechanik")
    general = known(sync, None, "Größe")
    merged = known(sync, document.id, "Physikalische Größe")
    merge(sync, merged, general)
    under(electric, merged)
    under(mechanic, known(sync, stranger, "Fremder Oberbegriff"))
    under(mechanic, known(sync, document.id, "Abgelehnt", review_status_iri=REJECTED))

    candidates = await found(connection, document, seek(sync, document.id, "Spannung"))
    hits = await search_concepts(connection, "Spannung", document_id=None)

    expected = {(electric, "Elektrik", "Größe"), (mechanic, "Mechanik", None)}
    assert {(each.concept_id, each.qualifier, each.broader) for each in candidates} == expected
    assert {(each.concept_id, each.qualifier, each.broader) for each in hits} == expected
    under(mechanic, known(sync, document.id, "Bildungsinhalt"))
    under(mechanic, known(sync, None, "Festigkeitslehre"))
    broader = {each.concept_id: each.broader for each in await found(
        connection, document, seek(sync, document.id, "Spannung")
    )}  # fmt: skip
    assert broader[mechanic] == "Bildungsinhalt"


class Counting(psycopg.AsyncCursor[Any]):
    asked = 0

    async def execute(self, *args: Any, **how: Any) -> Any:
        type(self).asked += 1
        return await super().execute(*args, **how)


async def test_many_subjects_are_searched_in_as_many_queries_as_one(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Widerstand", (1.0, 0.0))
    known(sync, None, "Spannung", (0.0, 1.0))
    many = [
        seek(sync, document.id, "Spannung", (0.0, 1.0)), seek(sync, document.id, "???"),
        seek(sync, document.id, "Widerstand", (1.0, 0.0)), seek(sync, document.id, "Reihenwiderstand"),
    ]  # fmt: skip
    connection.cursor_factory = Counting

    async def asked(*sought: Sought) -> tuple[list[list[Candidate]], int]:
        Counting.asked = 0
        lists = await candidates_for(
            connection, sought, document_id=document.id, versions=VERSIONS, variant="text_m2v_moz"
        )
        return lists, Counting.asked

    together, queries = await asked(*many)
    single = [await asked(each) for each in many]

    assert together == [lists[0] for lists, _ in single]
    assert [[each.label for each in one] for one in together] == [
        ["Spannung", "Widerstand"], [], ["Widerstand", "Spannung"], ["Widerstand"],
    ]  # fmt: skip
    assert {queries} == {count for _, count in single}
    assert await asked() == ([], 0)


async def settings(connection: psycopg.AsyncConnection) -> tuple[Any, ...]:
    return await one(
        connection, "SELECT current_setting('jit'), current_setting('pg_trgm.similarity_threshold')"
    )


async def test_the_search_s_settings_go_with_its_transaction(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    async def candidates() -> None:
        await found(connection, document, seek(sync, document.id, "Widerstand"))

    async def hits() -> None:
        await search_concepts(connection, "Widerstand", document_id=None)

    await connection.execute("SELECT similarity('a', 'b')")  # loads what knows the threshold
    before = await settings(connection)
    assert before == ("on", "0.3")
    for searched in (candidates, hits):
        async with connection.transaction():
            await searched()
            assert await settings(connection) == ("off", "0.3")
        # the connection's next user finds it as it was
        await searched()
        assert await settings(connection) == before


async def test_each_search_is_planned_for_its_own_texts(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    sought = seek(sync, document.id, "Widerstand")

    for _ in range((connection.prepare_threshold or 0) + 2):
        await found(connection, document, sought)
        await search_concepts(connection, "Widerstand", document_id=None)

    kept = "SELECT count(*) FROM pg_prepared_statements WHERE statement LIKE '%%by_text%%'"
    assert await one(connection, kept) == (0,)


async def test_a_label_of_a_stop_word_is_found_where_nothing_else_is_said(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Ich")
    known(sync, None, "Widerstand")
    lists = await candidates_for(
        connection,
        [seek(sync, document.id, text) for text in ("das Ich", "ich messe den Widerstand")],
        document_id=document.id, versions={}, variant="text",
    )  # fmt: skip

    assert [[each.label for each in one] for one in lists] == [["Ich"], ["Widerstand"]]
    assert [hit.label for hit in await search_concepts(connection, "Ich", document_id=None)] == ["Ich"]


async def test_a_text_in_parted_signs_is_read_as_one_in_whole_ones(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    known(sync, None, "Größe", (1.0, 0.0))
    known(sync, None, "Gro")  # what the parted word is broken into
    parted = unicodedata.normalize("NFD", "Größe")
    sought = seek(sync, document.id, parted, (1.0, 0.0))

    first, *_ = await found(connection, document, sought, "text_m2v")

    # the vector is of the text to the letter
    assert (first.label, dict(first.ranks)) == ("Größe", {"text": 1, "m2v": 1})
    hits = await search_concepts(connection, parted, document_id=None)
    assert hits[0].label == "Größe"


async def test_a_long_search_is_read_as_far_as_its_bound(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    known(sync, None, "Widerstand")
    known(sync, None, "Optik")
    words = "Widerstand " + " ".join(f"w{number}" for number in range(40_000)) + " Optik"

    assert [hit.label for hit in await search_concepts(connection, words, document_id=None)] == ["Widerstand"]
    assert len(words) > SEARCHED_SIGNS


async def test_a_merged_concept_s_names_lead_to_what_it_was_merged_into(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    survivor = known(sync, None, "Widerstand")
    between = known(sync, None, "Resistanz")
    merged = known(sync, document.id, "Ohmzahl")
    name(sync, merged, "Leitungshemmung")
    merge(sync, merged, between)
    merge(sync, between, survivor)

    async def led(text: str) -> list[tuple[uuid.UUID, str, dict[str, int]]]:
        candidates = await found(connection, document, seek(sync, document.id, text))
        hits = await search_concepts(connection, text, document_id=document.id)
        assert [hit.concept_id for hit in hits] == [each.concept_id for each in candidates]
        return [(each.concept_id, each.label, dict(each.ranks)) for each in candidates]

    for text in (
        "Ohmzahl",
        "Leitungshemmung",
        "Restleitungshemmung",
        "Resistanz",
        "Ohmzahl Resistanz Widerstand",
    ):
        assert await led(text) == [(survivor, "Widerstand", {"text": 1})]
    merge(sync, between, None)
    assert await led("Ohmzahl") == [(between, "Resistanz", {"text": 1})]
    merge(sync, merged, None)
    assert await led("Ohmzahl") == [(merged, "Ohmzahl", {"text": 1})]
    assert await led("Widerstand") == [(survivor, "Widerstand", {"text": 1})]


async def test_a_survivor_counts_by_its_best_name(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # its own label is said to a third, the merged one's whole
    survivor = known(sync, None, "Elektrischer Widerstand Metall")
    merge(sync, known(sync, document.id, "Widerstand"), survivor)
    other = known(sync, None, "Widerstand Leiter")

    candidates = await found(connection, document, seek(sync, document.id, "Widerstand"))

    assert [each.concept_id for each in candidates] == [survivor, other]


async def test_a_merged_concept_s_names_lead_to_nothing_the_document_may_not_find(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, stranger: uuid.UUID
) -> None:
    merge(sync, known(sync, stranger, "Ohmzahl"), known(sync, stranger, "Widerstand"))
    rejected = known(sync, document.id, "Resistanz", review_status_iri=REJECTED)
    merge(sync, known(sync, document.id, "Hemmung"), rejected)
    # what the editors rejected leads nowhere, first or in between
    general = known(sync, None, "Größe")
    refused = known(sync, document.id, "Dimension", review_status_iri=REJECTED)
    merge(sync, refused, general)
    merge(sync, known(sync, document.id, "Maßzahl"), refused)
    own = known(sync, document.id, "Leitwert")
    merge(sync, known(sync, document.id, "Konduktanz"), own)

    for text in ("Ohmzahl", "Hemmung", "Dimension", "Maßzahl"):
        assert await labels(connection, document, seek(sync, document.id, text)) == []
    assert await labels(connection, document, seek(sync, document.id, "Konduktanz")) == ["Leitwert"]
    assert await search_concepts(connection, "Konduktanz", document_id=None) == []


async def test_concepts_are_searched_by_words(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, stranger: uuid.UUID
) -> None:
    general = known(sync, None, "Widerstand")
    competency = add_competency(sync, None, general, pref_label="Widerstand anwenden")
    own = known(sync, document.id, "Widerstandsmessung")
    known(sync, stranger, "Widerstandskennlinie")
    known(sync, document.id, "Widerstandsfarbcode", review_status_iri=REJECTED)

    async def searched(words: str, document_id: uuid.UUID | None, limit: int = 20) -> list[tuple[Any, ...]]:
        hits = await search_concepts(connection, words, document_id=document_id, limit=limit)
        return [(hit.concept_id, hit.concept_class, hit.confirmed) for hit in hits]

    first, second = (general, "content", True), (competency, "competency", True)
    assert await searched("Widerstand", None) == [first, second]
    assert await searched("Widerstand", document.id) == [first, second, (own, "content", False)]
    assert await searched("Widerstand", document.id, limit=1) == [first]
    # as somebody types it
    assert (await searched("Widers", None))[0] == first
    assert await searched(" ", document.id) == await searched("", None) == []
