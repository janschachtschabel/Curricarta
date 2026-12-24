"""The concepts (migration concept; plan M3b B1; cur:ContentConcept, cur:CompetencyConcept, cur:AreaConcept):
a proposal is its document's, a confirmed one everyone's, with an IRI; one label is one concept - of its
document among the proposals, of all among the confirmed -; what merges, is made of or lies above another
closes no ring, and nothing outlives a document but points into it."""

import random
import uuid
from collections.abc import Iterator
from typing import Any, get_args

import psycopg
import pytest
from psycopg import errors

from app.db.concepts import ConceptClass
from app.db.migrate import migrate
from tests.db.concept_rows import (
    OP,
    add_competency,
    add_concept,
    confirm,
    merge,
    seed_concept_vocabulary,
)
from tests.db.l1 import CV, add_conversion, add_document, add_run, listed_values

pytestmark = pytest.mark.pg

REJECTED = CV + "rev_rejected"


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_concept_vocabulary(opened)
        yield opened


@pytest.fixture
def document(connection: psycopg.Connection) -> uuid.UUID:
    return add_document(connection, add_conversion(connection))


@pytest.fixture
def other(connection: psycopg.Connection) -> uuid.UUID:
    return add_document(connection, add_conversion(connection, b"\x02" * 32))


def broader(connection: psycopg.Connection, concept: uuid.UUID, above: uuid.UUID) -> None:
    connection.execute(
        "INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (concept, above)
    )


def label(connection: psycopg.Connection, concept: uuid.UUID, **columns: Any) -> None:
    values = {"label": "Strom", "label_key": "strom", "role": "alt"} | columns
    connection.execute(
        f"INSERT INTO concept_label (concept_id, {', '.join(values)}) VALUES (%s, %s, %s, %s)",  # noqa: S608
        (concept, *values.values()),
    )


def refused(error: pytest.ExceptionInfo[psycopg.Error]) -> str | None:
    return error.value.diag.constraint_name


# What a row may not say -> the constraint that says so
REFUSED: dict[str, tuple[dict[str, Any], str]] = {
    "confirmed in a document": (
        {"review_status_iri": CV + "rev_confirmed", "iri": "https://example.org/concept/1"},
        "concept_confirmed_is_general",
    ),
    "confirmed without an iri": (
        {"review_status_iri": CV + "rev_confirmed", "home_document_id": None},
        "concept_confirmed_is_general",
    ),
    "a proposal with an iri": ({"iri": "https://example.org/concept/1"}, "concept_confirmed_is_general"),
    "a proposal of no document": ({"home_document_id": None}, "concept_confirmed_is_general"),
    "a rejected one of no document": (
        {"review_status_iri": REJECTED, "home_document_id": None, "iri": "https://example.org/concept/1"},
        "concept_confirmed_is_general",
    ),
    "a competency without its parts": ({"concept_class": "competency"}, "concept_competency_has_its_parts"),
    "a competency without its content": (
        {"concept_class": "competency", "operator_iri": OP + "anwenden"},
        "concept_competency_has_its_parts",
    ),
    "a content with an operator": ({"operator_iri": OP + "anwenden"}, "concept_competency_has_its_parts"),
    "an area with a granularity": (
        {
            "concept_class": "area",
            "granularity_scheme": CV + "ContentGranularities",
            "granularity_iri": CV + "gran_topic",
        },
        "concept_granularity_of_content",
    ),
    "a granularity of no scheme": ({"granularity_iri": CV + "gran_topic"}, "concept_granularity_named"),
    "a merge without a target": ({"merge_id": uuid.uuid4()}, "concept_merge_id_of_a_merge"),
    "a qualifier of a space": ({"qualifier": " "}, "concept_qualifier_trimmed"),
    "a qualifier before a space": ({"qualifier": "Medizin "}, "concept_qualifier_trimmed"),
    "a qualifier of a sign unseen": ({"qualifier": "\u00a0"}, "concept_qualifier_trimmed"),
    "an unknown class": ({"concept_class": "context"}, "concept_concept_class_check"),
    "a label of spaces": ({"pref_label": "\u00a0"}, "concept_pref_label_check"),
    "a confidence past one": ({"confidence": 1.1}, "concept_confidence_check"),
    "a confidence that is no number": ({"confidence": float("nan")}, "concept_confidence_check"),
    "a rule not named": ({"origin_iri": CV + "orig_rule"}, "concept_rule_named"),
}


@pytest.mark.parametrize(("columns", "constraint"), REFUSED.values(), ids=REFUSED.keys())
def test_what_no_concept_may_say_is_refused(
    connection: psycopg.Connection, document: uuid.UUID, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_concept(connection, document, **columns)

    assert refused(error) == constraint


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        (
            {"granularity_scheme": CV + "ContentGranularities", "granularity_iri": CV + "meth_manual"},
            "concept_granularity_scheme_granularity_iri_fkey",
        ),
        ({"origin_iri": CV + "meth_manual"}, "concept_origin_scheme_origin_iri_fkey"),
        ({"method_iri": CV + "orig_human"}, "concept_method_scheme_method_iri_fkey"),
        ({"review_status_iri": CV + "orig_human"}, "concept_review_status_scheme_review_status_iri_fkey"),
    ],
    ids=["granularity", "origin", "method", "review status"],
)
def test_a_value_of_another_list_is_refused(
    connection: psycopg.Connection, document: uuid.UUID, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.ForeignKeyViolation) as error:
        add_concept(connection, document, **columns)

    assert refused(error) == constraint


def test_the_operator_is_a_lemma(connection: psycopg.Connection, document: uuid.UUID) -> None:
    content = add_concept(connection, document)

    with pytest.raises(errors.CheckViolation) as error:
        add_competency(connection, document, content, operator_iri=CV + "meth_manual")

    assert refused(error) == "concept_operator_fits"


def test_the_classes_and_the_roles_are_those_of_the_code(connection: psycopg.Connection) -> None:
    assert listed_values(connection, "concept", "concept_class") == set(get_args(ConceptClass))
    roles = {"alt", "hidden", "ambiguous", "context", "counter"}
    assert listed_values(connection, "concept_label", "role") == roles


def test_one_label_is_one_proposal_of_its_document(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    add_concept(connection, document, review_status_iri=REJECTED)  # a rejected one holds its label too

    with pytest.raises(errors.UniqueViolation) as error:
        add_concept(connection, document)

    assert refused(error) == "concept_one_proposed_label"
    add_concept(connection, other)
    add_concept(connection, None)
    add_concept(connection, document, qualifier="Medizin")
    add_concept(connection, document, concept_class="area")
    add_concept(connection, document, language="en")


def test_one_label_is_one_confirmed_concept(connection: psycopg.Connection) -> None:
    first = add_concept(connection, None)

    with pytest.raises(errors.UniqueViolation) as error:
        add_concept(connection, None)

    assert refused(error) == "concept_one_confirmed_label"
    add_concept(connection, None, qualifier="Medizin")
    target = add_concept(connection, None, "Strom")
    merge(connection, first, target, uuid.uuid4())
    add_concept(connection, None)  # a merged one leaves its label to another


def test_one_operator_and_content_are_one_competency(
    connection: psycopg.Connection, document: uuid.UUID
) -> None:
    content = add_concept(connection, None)
    add_competency(connection, document, content)
    add_competency(connection, document, content, operator_iri=OP + "beschreiben")  # labels do not count
    add_competency(connection, None, content)

    for home in (document, None):  # NULLS NOT DISTINCT: the confirmed ones are of one home
        with pytest.raises(errors.UniqueViolation) as error:
            add_competency(connection, home, content)
        assert refused(error) == "concept_one_competency"


def test_a_concept_is_neither_merged_into_itself_nor_broader_than_itself(
    connection: psycopg.Connection, document: uuid.UUID
) -> None:
    concept = add_concept(connection, document)

    with pytest.raises(errors.CheckViolation) as merged:
        merge(connection, concept, concept, uuid.uuid4())
    with pytest.raises(errors.CheckViolation) as above:
        broader(connection, concept, concept)

    assert (refused(merged), refused(above)) == ("concept_no_self_merge", "concept_broader_no_self")


def test_a_ring_of_broader_concepts_is_refused(connection: psycopg.Connection, document: uuid.UUID) -> None:
    a, b, c = (add_concept(connection, document, name) for name in ("A", "B", "C"))
    broader(connection, a, b)
    broader(connection, b, c)
    broader(connection, a, c)  # two ways up are no ring

    with pytest.raises(errors.CheckViolation) as closed:
        broader(connection, c, a)
    assert refused(closed) == "concept_broader_without_ring"

    with pytest.raises(errors.CheckViolation) as moved:
        connection.execute("UPDATE concept_broader SET broader_id = %s WHERE concept_id = %s", (a, b))
    assert refused(moved) == "concept_broader_without_ring"


def test_a_ring_of_merged_concepts_is_refused(connection: psycopg.Connection) -> None:
    a, b, c = (add_concept(connection, None, name) for name in ("A", "B", "C"))
    merge(connection, a, b, uuid.uuid4())
    merge(connection, b, c, uuid.uuid4())

    with pytest.raises(errors.CheckViolation) as error:
        merge(connection, c, a, uuid.uuid4())

    assert refused(error) == "concept_merge_without_ring"


@pytest.mark.parametrize(
    "change",
    [
        "iri = 'https://example.org/concept/2'",
        "iri = NULL, review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_rejected',"
        " home_document_id = (SELECT id FROM document)",
    ],
    ids=["another", "taken back"],
)
def test_an_iri_once_given_stays(connection: psycopg.Connection, document: uuid.UUID, change: str) -> None:
    concept = add_concept(connection, document)
    confirm(connection, concept)

    with pytest.raises(errors.CheckViolation) as error:
        connection.execute(f"UPDATE concept SET {change}".encode())  # noqa: S608 - the test's own

    assert refused(error) == "concept_iri_stays"
    connection.execute("UPDATE concept SET iri = iri, pref_label = 'Strom'")  # said again it stays


def test_no_proposal_lies_under_another_document_s(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    own, foreign = add_concept(connection, document), add_concept(connection, other)
    above, general = add_concept(connection, document, "Strom"), add_concept(connection, None)

    with pytest.raises(errors.CheckViolation) as error:
        broader(connection, own, foreign)
    assert refused(error) == "concept_broader_fits"
    broader(connection, own, above)
    with pytest.raises(errors.CheckViolation) as moved:
        connection.execute("UPDATE concept_broader SET broader_id = %s", (foreign,))
    assert refused(moved) == "concept_broader_fits"
    broader(connection, foreign, general)
    broader(connection, general, above)  # confirming the narrower one first is no fault


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "SERIALIZABLE"])
def test_a_ring_is_looked_for_under_read_committed_alone(
    connection: psycopg.Connection, isolation: str
) -> None:
    # a snapshot from before the lock would not see the edge the other session closed the ring with
    a, b = add_concept(connection, None, "A"), add_concept(connection, None, "B")

    with pytest.raises(errors.InvalidTransactionState), connection.transaction():
        connection.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
        broader(connection, a, b)
    with pytest.raises(errors.InvalidTransactionState), connection.transaction():
        connection.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
        merge(connection, a, b, uuid.uuid4())


def test_a_concept_merges_into_one_of_its_class_general_or_of_its_document(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    general, proposed = add_concept(connection, None), add_concept(connection, document)
    twin, foreign = add_concept(connection, document, "Strom"), add_concept(connection, other)
    area = add_concept(connection, None, concept_class="area")

    # deleting the other document would take the target from under what merged into it
    for source, target in ((proposed, foreign), (general, proposed), (proposed, area)):
        with pytest.raises(errors.CheckViolation) as error:
            merge(connection, source, target, uuid.uuid4())
        assert refused(error) == "concept_merge_fits"
    merge(connection, twin, proposed)
    merge(connection, proposed, general)


def test_a_competency_is_of_a_content_general_or_of_its_document(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    proposed, area = add_concept(connection, document), add_concept(connection, None, concept_class="area")

    for home, content in ((None, proposed), (other, proposed), (document, area)):
        with pytest.raises(errors.CheckViolation) as error:
            add_competency(connection, home, content)
        assert refused(error) == "concept_content_fits"
    competency = add_competency(connection, document, proposed)
    with pytest.raises(errors.CheckViolation) as early:
        confirm(connection, competency)  # its content first
    assert refused(early) == "concept_content_fits"
    confirm(connection, proposed)
    confirm(connection, competency)


def test_a_group_of_three_documents_is_confirmed_merged_and_taken_apart(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    # what the editors' review does (plan M3b F1) runs against no constraint
    third = add_document(connection, add_conversion(connection, b"\x03" * 32))
    homes = (document, other, third)
    contents = [add_concept(connection, home) for home in homes]
    competencies = [
        add_competency(connection, home, content) for home, content in zip(homes, contents, strict=True)
    ]
    for first, *others in (contents, competencies):
        confirm(connection, first)
        operation = uuid.uuid4()
        for proposal in others:
            merge(connection, proposal, first, operation)
    twin = add_concept(connection, None, "Strom")
    twin_competency = add_competency(connection, None, twin)
    operation = uuid.uuid4()
    merge(connection, contents[0], twin, operation)
    merge(connection, competencies[0], twin_competency, operation)

    connection.execute(
        "UPDATE concept SET merged_into_id = NULL, merge_id = NULL WHERE merge_id = %s", (operation,)
    )
    connection.execute(
        "UPDATE concept SET review_status_iri = %s WHERE home_document_id = %s", (REJECTED, third)
    )

    standing = connection.execute(
        "SELECT id FROM concept WHERE merged_into_id IS NULL ORDER BY id"
    ).fetchall()
    assert [concept for (concept,) in standing] == sorted(
        [contents[0], competencies[0], twin, twin_competency]
    )


def test_the_longest_label_fits_its_indexes(connection: psycopg.Connection, document: uuid.UUID) -> None:
    # a btree takes no row over 2,704 bytes: signs of four bytes each, too mixed to be compressed
    signs = random.Random(1)  # noqa: S311 - a test's fixed mixture
    longest = "".join(chr(signs.randrange(0x20000, 0x2A000)) for _ in range(500))

    concept = add_concept(connection, document, longest, qualifier=longest[:100], language="de-" + "x" * 8)
    label(connection, concept, label=longest, label_key=longest)
    confirm(connection, concept)


def test_a_label_is_kept_once_in_each_role_and_goes_with_its_concept(
    connection: psycopg.Connection, document: uuid.UUID
) -> None:
    concept = add_concept(connection, document)
    label(connection, concept)
    label(connection, concept, role="ambiguous")

    with pytest.raises(errors.UniqueViolation) as error:
        label(connection, concept)
    assert refused(error) == "concept_label_pkey"
    connection.execute("DELETE FROM document WHERE id = %s", (document,))
    assert connection.execute("SELECT count(*) FROM concept_label").fetchone() == (0,)


def test_a_document_s_proposals_go_with_it_and_confirmed_concepts_stay(
    connection: psycopg.Connection, document: uuid.UUID, other: uuid.UUID
) -> None:
    run = add_run(connection, document)
    confirmed = add_concept(connection, document, run_id=run)
    confirm(connection, confirmed)
    merged = add_concept(connection, document, "Strom")
    merge(connection, merged, confirmed, uuid.uuid4())
    into = add_concept(connection, document, "Spannung", run_id=run)
    merge(connection, add_concept(connection, document, "U"), into, uuid.uuid4())
    add_competency(connection, document, into)
    broader(connection, confirmed, into)
    foreign = add_concept(connection, other, "Strom")

    connection.execute("DELETE FROM document WHERE id = %s", (document,))

    left = connection.execute("SELECT id, run_id FROM concept ORDER BY id").fetchall()
    assert left == [(concept, None) for concept in sorted([confirmed, foreign])]
    assert connection.execute("SELECT count(*) FROM concept_broader").fetchone() == (0,)


@pytest.mark.parametrize(
    ("table", "label", "index"),
    [
        ("concept", "pref_label", "concept_pref_label"), ("concept_label", "label", "concept_label"),
    ],
)  # fmt: skip
@pytest.mark.parametrize(
    ("asks", "how"),
    [
        ("{} % 'Strom'", "trigrams"),
        ("to_tsvector('german', {}) @@ to_tsquery('german', 'Strom')", "words"),
    ],
)
def test_the_words_of_a_label_are_found_by_an_index(
    connection: psycopg.Connection, table: str, label: str, index: str, asks: str, how: str
) -> None:
    everyone_s = "widely" if label == "label" else "(home_document_id IS NULL OR merged_into_id IS NOT NULL)"
    query = f"SELECT FROM {table} WHERE {asks.format(label)} AND {everyone_s}"
    # as the search for candidates asks (plan M3b E3); an empty table is read as a whole unless told not to
    for scan in ("seqscan", "indexscan", "indexonlyscan"):  # what is left is the bitmap a GIN index gives
        connection.execute(f"SET enable_{scan} = off".encode())

    plan = connection.execute(f"EXPLAIN {query}".encode()).fetchall()

    assert any(f"on {index}_{how}" in line for (line,) in plan)
