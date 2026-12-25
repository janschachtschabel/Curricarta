"""The tables of the alignments (migration alignment; plan M3c C1; cur:Alignment): what an alignment must say,
one row a target, one confirmed exact match a system, and of what - a confirmed concept, a content to
Wikidata and the GND, a competency to ESCO."""

import uuid
from collections.abc import Iterator
from typing import Any, get_args

import psycopg
import pytest
from psycopg import errors

from app.core.auth import Role
from app.db.migrate import migrate
from app.db.runs import RunOutcome
from app.domain.alignment import System
from tests.db.alignment_rows import ITEM, add_alignment, seed_alignment_vocabulary
from tests.db.concept_rows import add_competency, add_concept, confirm
from tests.db.l1 import CV, add_conversion, add_document, add_entity, listed_values

pytestmark = pytest.mark.pg

CONFIRMED = CV + "rev_confirmed"
OTHER_ITEM = "http://www.wikidata.org/entity/Q900000002"


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_alignment_vocabulary(opened)
        yield opened


@pytest.fixture
def content(connection: psycopg.Connection) -> uuid.UUID:
    return add_concept(connection, None)


def add_run(connection: psycopg.Connection, **columns: Any) -> uuid.UUID:
    run = add_entity(connection, "alignment_run")
    names = "".join(f", {name}" for name in columns)
    marks = ", %s" * len(columns)
    connection.execute(
        f"INSERT INTO alignment_run (id{names}) VALUES (%s{marks})",  # noqa: S608 - the tests' own names
        (run, *columns.values()),
    )
    return run


def add_lookup(connection: psycopg.Connection, source: uuid.UUID, **columns: Any) -> None:
    values = {
        "source_id": source, "system": "wikidata", "source_hash": "a" * 64, "release_id": uuid.uuid4(),
        "outcome": "open",
    } | columns  # fmt: skip
    connection.execute(
        f"INSERT INTO alignment_lookup ({', '.join(values)})"  # noqa: S608 - the tests' own names
        f" VALUES ({', '.join(['%s'] * len(values))})",
        tuple(values.values()),
    )


def refused(error: pytest.ExceptionInfo[psycopg.Error]) -> str | None:
    return error.value.diag.constraint_name


# What a row may not say -> the constraint that says so
REFUSED: dict[str, tuple[dict[str, Any], str]] = {
    "a rule not named": ({"origin_iri": CV + "orig_rule"}, "alignment_rule_named"),
    "a rule beside a model": ({"rule_id": "n2.title"}, "alignment_rule_named"),
    "a model without its confidence": ({"confidence": None}, "alignment_model_has_confidence"),
    "a target that is no address": ({"target_iri": "Q900000001"}, "alignment_target_iri_check"),
    "a target of 2001 signs": ({"target_iri": "http://" + "x" * 1994}, "alignment_target_iri_check"),
    "a target without a label": ({"target_label": "\u00a0"}, "alignment_target_label_check"),
    "a target of no version": ({"target_version": " "}, "alignment_target_version_check"),
    "a confidence past one": ({"confidence": 1.1}, "alignment_confidence_check"),
    "a confidence that is no number": ({"confidence": float("nan")}, "alignment_confidence_check"),
    "a rank before the first": ({"candidate_rank": 0}, "alignment_candidate_rank_check"),
    "a rationale of spaces": ({"rationale": " "}, "alignment_rationale_check"),
    "a person's name": ({"reviewed_by_role": "Erika Beispiel"}, "alignment_reviewed_by_role_check"),
    "a hash that is none": ({"source_hash": "strom"}, "alignment_source_hash_check"),
}


@pytest.mark.parametrize(("columns", "constraint"), REFUSED.values(), ids=REFUSED.keys())
def test_what_no_alignment_may_say_is_refused(
    connection: psycopg.Connection, content: uuid.UUID, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_alignment(connection, content, **columns)

    assert refused(error) == constraint


def test_a_person_and_a_rule_need_no_confidence(connection: psycopg.Connection, content: uuid.UUID) -> None:
    by_hand = {"origin_iri": CV + "orig_human", "reviewed_by_role": "admin"}
    add_alignment(connection, content, **by_hand, confidence=None)
    add_alignment(
        connection, content, target_iri="http://" + "x" * 1993, origin_iri=CV + "orig_rule",
        rule_id="n2.title", confidence=None,
    )  # fmt: skip


@pytest.mark.parametrize("column", ["relation", "origin", "method", "review_status"])
def test_a_value_of_another_list_is_refused(
    connection: psycopg.Connection, content: uuid.UUID, column: str
) -> None:
    with pytest.raises(errors.ForeignKeyViolation) as error:
        add_alignment(connection, content, **{f"{column}_iri": CV + "gran_topic"})

    assert refused(error) == f"alignment_{column}_scheme_{column}_iri_fkey"


def test_the_lists_are_those_of_the_code(connection: psycopg.Connection) -> None:
    for table in ("alignment", "alignment_lookup"):
        assert listed_values(connection, table, "system") == set(get_args(System))
    assert listed_values(connection, "alignment", "reviewed_by_role") == set(get_args(Role))
    assert listed_values(connection, "alignment_run", "outcome") == set(get_args(RunOutcome))
    assert listed_values(connection, "alignment_lookup", "outcome") == {"linked", "open", "none"}


def test_a_target_is_named_once_by_its_source(connection: psycopg.Connection, content: uuid.UUID) -> None:
    add_alignment(connection, content, review_status_iri=CV + "rev_rejected")  # a rejected one holds it too

    with pytest.raises(errors.UniqueViolation) as error:
        add_alignment(connection, content)

    assert refused(error) == "alignment_once"
    add_alignment(connection, content, target_iri=OTHER_ITEM)
    add_alignment(connection, add_concept(connection, None, "Strom"))


def test_one_confirmed_target_of_a_system_is_exact(
    connection: psycopg.Connection, content: uuid.UUID
) -> None:
    exact = {"relation_iri": CV + "rel_exactMatch"}
    add_alignment(connection, content, **exact, review_status_iri=CONFIRMED)

    with pytest.raises(errors.UniqueViolation) as error:
        add_alignment(connection, content, target_iri=OTHER_ITEM, **exact, review_status_iri=CONFIRMED)

    assert refused(error) == "alignment_one_confirmed"
    add_alignment(connection, content, target_iri=OTHER_ITEM, **exact)  # proposed, not confirmed
    add_alignment(connection, content, target_iri=ITEM + "3", review_status_iri=CONFIRMED)  # close, not exact
    add_alignment(connection, content, system="gnd", **exact, target_iri="https://d-nb.info/gnd/900000001",
                  review_status_iri=CONFIRMED)  # fmt: skip


def test_a_proposal_of_a_document_takes_no_alignment(connection: psycopg.Connection) -> None:
    proposed = add_concept(connection, add_document(connection, add_conversion(connection)))

    with pytest.raises(errors.CheckViolation) as error:
        add_alignment(connection, proposed)

    assert refused(error) == "alignment_fits"
    confirm(connection, proposed)
    add_alignment(connection, proposed)


def test_an_area_takes_no_alignment(connection: psycopg.Connection) -> None:
    area = add_concept(connection, None, concept_class="area")

    for system in get_args(System):
        with pytest.raises(errors.CheckViolation) as error:
            add_alignment(connection, area, system=system)
        assert refused(error) == "alignment_fits"


def test_a_content_is_aligned_to_items_and_records_a_competency_to_skills(
    connection: psycopg.Connection, content: uuid.UUID
) -> None:
    competency = add_competency(connection, None, content)

    for source, systems in ((content, {"wikidata", "gnd"}), (competency, {"esco"})):
        for system in get_args(System):
            if system in systems:
                add_alignment(connection, source, system=system, target_iri=f"https://example.org/{system}")
                continue
            with pytest.raises(errors.CheckViolation) as error:
                add_alignment(connection, source, system=system)
            assert refused(error) == "alignment_fits"
    with pytest.raises(errors.CheckViolation) as moved:
        connection.execute("UPDATE alignment SET system = 'esco' WHERE source_id = %s", (content,))
    assert refused(moved) == "alignment_fits"


def test_what_is_no_concept_takes_no_alignment(connection: psycopg.Connection) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_alignment(connection, add_entity(connection, "work"))

    assert refused(error) == "alignment_fits"


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        ({"outcome": "done"}, "alignment_run_ends_with_its_outcome"),
        ({"finished_at": "infinity"}, "alignment_run_ends_with_its_outcome"),
        ({"outcome": "done", "finished_at": "-infinity"}, "alignment_run_ends_after_its_start"),
        ({"attempt": 0}, "alignment_run_attempt_check"),
        ({"result": "[]"}, "alignment_run_result_check"),
    ],
    ids=["no end", "no outcome", "ended before", "attempt", "result"],
)
def test_what_no_run_may_say_is_refused(
    connection: psycopg.Connection, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_run(connection, **columns)

    assert refused(error) == constraint


def test_a_run_and_its_job_taken_away_leave_what_was_made(
    connection: psycopg.Connection, content: uuid.UUID
) -> None:
    job = uuid.uuid4()
    connection.execute("INSERT INTO job_lane (lane) VALUES ('a')")
    connection.execute(
        "INSERT INTO job (id, kind, lane, payload) VALUES (%s, 'align.run', 'a', '{}')", (job,)
    )
    run = add_run(connection, job_id=job)
    add_alignment(connection, content, run_id=run)

    connection.execute("DELETE FROM job")
    assert connection.execute("SELECT job_id FROM alignment_run").fetchall() == [(None,)]
    connection.execute("DELETE FROM alignment_run")
    assert connection.execute("SELECT run_id FROM alignment").fetchall() == [(None,)]


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        ({"asked_model": "m"}, "alignment_lookup_asked_by_both"),
        ({"asked_prompt": "n2/1"}, "alignment_lookup_asked_by_both"),
        ({"source_hash": "strom"}, "alignment_lookup_source_hash_check"),
    ],
    ids=["model alone", "prompt alone", "hash"],
)
def test_what_no_lookup_may_say_is_refused(
    connection: psycopg.Connection, content: uuid.UUID, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_lookup(connection, content, **columns)

    assert refused(error) == constraint


def test_a_concept_is_looked_up_once_in_a_system(connection: psycopg.Connection, content: uuid.UUID) -> None:
    add_lookup(connection, content)  # of a release nobody holds (any more): no foreign key asks for it
    add_lookup(connection, content, system="gnd", asked_model="m", asked_prompt="n2/1")

    with pytest.raises(errors.UniqueViolation) as error:
        add_lookup(connection, content)

    assert refused(error) == "alignment_lookup_pkey"
