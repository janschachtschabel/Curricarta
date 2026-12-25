"""What a curriculum is counted by on the map (plan M4 A1, app/db/facets.py): reckoned of a draft as its
freeze writes it, set by hand on its row's revision, taken along by a draft's copy - and never owing X5 a
check."""

import asyncio
from collections.abc import Iterator
from typing import Any, get_args
from uuid import UUID

import psycopg
import pytest
from psycopg import errors

from app.db.draft_copy import copy_document
from app.db.editing import StaleRevision
from app.db.facets import Facet, reckoned, set_facets, write_facets
from app.db.freezing import freeze
from app.db.nodes import lock_tree
from app.db.runs import x5_owed
from app.domain.facets import Basis, Fact
from app.domain.grades import Stage
from app.domain.map_rules import MAP_RULES
from tests.db.l1 import CV, add_conversion, add_document, add_entity, add_specification, listed_values
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, ready
from tests.db.test_nodes import connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

CONFIRMED = CV + "rev_confirmed"
STORED = """
SELECT subject_key, grade_from, grade_to, stages, school_forms, subject_basis, grades_basis, stages_basis,
    forms_basis, disagrees, rule_version, revision FROM specification_facet WHERE specification_id = %s
"""


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


def seeded(sync: psycopg.Connection, source: UUID, subject: str | None = "physik", first: int | None = 5,
           last: int | None = 9, form: str | None = "Gymnasium") -> None:  # fmt: skip
    """What the seed says of the entry."""
    sync.execute(
        "INSERT INTO source_seed (source_id, dataset, seed_key, subject_key, grade_from, grade_to,"
        " school_form) VALUES (%s, 'vergleichsdatensatz-v62.493', %s, %s, %s, %s, %s)",
        (source, str(source), subject, first, last, form),
    )


def another_entry(sync: psycopg.Connection, **columns: Any) -> UUID:
    made = add_entity(sync, "source")
    values = {"provenance": "vergleichsdatensatz-v62.493"} | columns
    names = ", ".join(values)
    sync.execute(
        f"INSERT INTO source (id, {names}) VALUES (%s, {', '.join(['%s'] * len(values))})",  # noqa: S608
        (made, *values.values()),
    )
    return made


async def the_one(connection: psycopg.AsyncConnection, document_id: UUID) -> Facet:
    [facet] = await reckoned(connection, document_id)
    return facet


def said(facet: Facet) -> tuple[Any, ...]:
    told = facet.facets
    return told.subject, told.grades, told.stages, told.school_forms


async def test_wording_goes_before_the_register(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    seeded(sync, document.source_id)
    made = add_specification(sync, document.id, title="Plan")
    assert said(await the_one(connection, document.id)) == (
        "physik",
        (5, 9),
        ("lower_secondary",),
        ("gymnasium",),
    )

    sync.execute(
        "UPDATE specification SET field_text = 'Chemie', title = 'Realschule' WHERE id = %s", (made,)
    )

    found = await the_one(connection, document.id)
    assert said(found) == ("chemie", (5, 9), ("lower_secondary",), ("realschule",))
    assert (found.facets.subject_basis, found.facets.grades_basis) == ("wording", "register")
    assert found.facets.disagrees == ("subject", "school_forms")


async def test_a_degree_in_physics_is_no_school_subject(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    seeded(sync, document.source_id)
    sync.execute("UPDATE document SET sector_iri = %s WHERE id = %s", (CV + "sec_higher", document.id))
    add_specification(sync, document.id, title="Physik", field_text="Physik")

    found = await the_one(connection, document.id)

    assert (found.facets.subject, found.facets.subject_basis) == (None, "none")
    assert (found.facets.grades, found.facets.stages) == (None, ("higher",))


async def test_a_draft_is_reckoned_as_its_freeze_would_write_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    seeded(sync, document.source_id, "chemie")
    made = add_specification(sync, document.id, title="Klassen 5\u201310", field_text="Physik")
    await ready(connection, document)
    draft = await the_one(connection, document.id)
    assert draft.revision is None

    await freeze(connection, document.id, BASE, accept_violations=False)

    frozen = await the_one(connection, document.id)
    assert (frozen.facets, frozen.revision) == (draft.facets, 1)
    assert await one(connection, STORED, made) == (
        "physik", 5, 10, ["lower_secondary"], ["gymnasium"], "wording", "wording", "wording", "register",
        ["subject", "grades"], MAP_RULES, 1,
    )  # fmt: skip


async def test_a_facet_set_by_hand_outlives_a_freeze_and_a_copy(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, "a", title="Klassen 5\u201310", field_text="Physik")
    add_specification(sync, document.id, "b", title="Deutsch")
    await ready(connection, document)
    await set_facets(connection, document.id, made, None, {"subject": "chemie", "school_forms": ()})
    before = [facet.facets for facet in await reckoned(connection, document.id)]
    assert (before[0].subject, before[0].forms_basis, before[0].grades) == ("chemie", "human", (5, 10))

    await freeze(connection, document.id, BASE, accept_violations=False)
    assert [facet.facets for facet in await reckoned(connection, document.id)] == before
    assert (await one(connection, STORED, made))[-1] == 1  # what the freeze wrote was there already

    copy = await copy_document(connection, document.id)
    copied = await reckoned(connection, copy)
    assert [facet.facets for facet in copied] == before
    # the rows with a word of a hand alone: the rest of a draft is reckoned
    assert [facet.revision for facet in copied] == [1, None]


async def test_a_subject_by_hand_leaves_the_grades_to_the_rule(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Klassen 5\u20136", field_text="Physik")
    await set_facets(connection, document.id, made, None, {"subject": "chemie"})

    sync.execute("UPDATE specification SET title = 'Klassen 11\u201312' WHERE id = %s", (made,))
    found = await the_one(connection, document.id)
    assert said(found) == ("chemie", (11, 12), ("upper_secondary",), ())

    # grades by hand lead the stage; given back, both follow the wording again, and the subject stays
    await set_facets(connection, document.id, made, 1, {"grades": (1, 4)})
    assert said(await the_one(connection, document.id)) == ("chemie", (1, 4), ("primary",), ())
    await set_facets(connection, document.id, made, 2, {"grades": None})
    found = await the_one(connection, document.id)
    assert said(found) == ("chemie", (11, 12), ("upper_secondary",), ())
    assert (found.revision, found.facets.grades_basis, found.facets.stages_basis) == (3, "wording", "wording")
    assert (await one(connection, STORED, made))[:3] == ("chemie", 11, 12)


async def test_a_facet_is_set_on_the_revision_read(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Plan", field_text="Physik")
    with pytest.raises(StaleRevision):
        await set_facets(connection, document.id, made, 1, {"subject": "chemie"})
    # what changes nothing of what is set by hand writes nothing
    found = await set_facets(connection, document.id, made, None, {"subject": None})
    assert found is not None and (found[0].revision, found[1]) == (None, False)

    await set_facets(connection, document.id, made, None, {"subject": "chemie"})
    for revision in (None, 2):
        with pytest.raises(StaleRevision):
            await set_facets(connection, document.id, made, revision, {"subject": "biologie"})
    assert (await the_one(connection, document.id)).facets.subject == "chemie"

    other = add_document(sync, add_conversion(sync, b"\x02" * 32))
    assert await set_facets(connection, other, made, 1, {"subject": "biologie"}) is None


async def test_written_again_a_facet_takes_the_new_rules_and_no_new_revision(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Plan", field_text="Physik")
    await write_facets(connection, document.id)
    sync.execute("UPDATE specification_facet SET rule_version = 77")

    await write_facets(connection, document.id)
    assert (await one(connection, STORED, made))[-2:] == (MAP_RULES, 1)

    sync.execute("UPDATE specification SET field_text = 'Chemie' WHERE id = %s", (made,))
    await write_facets(connection, document.id)
    assert (await one(connection, STORED, made))[-2:] == (MAP_RULES, 2)


async def test_a_facet_owes_no_check(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Physik")
    await ready(connection, document)
    assert not await x5_owed(connection, document.id)

    await set_facets(connection, document.id, made, None, {"subject": "chemie"})

    assert not await x5_owed(connection, document.id)


async def test_two_first_facets_at_once_are_one(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Plan")

    async def first(connection: psycopg.AsyncConnection, subject: str) -> Any:
        async with connection.transaction():
            await lock_tree(connection, document.id)
            return await set_facets(connection, document.id, made, None, {"subject": subject})

    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as second:
        async with connection.transaction():
            await first(connection, "physik")
            waiting = asyncio.create_task(first(second, "chemie"))
            async with await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher:
                await waiting_for_a_lock(watcher, second.info.backend_pid)
        with pytest.raises(StaleRevision):
            await waiting

    assert (await one(connection, STORED, made))[0] == "physik"


def test_the_table_lists_what_the_rules_say(sync: psycopg.Connection) -> None:
    assert listed_values(sync, "specification_facet", "stages") == set(get_args(Stage))
    assert listed_values(sync, "specification_facet", "disagrees") == set(get_args(Fact))
    bases = sync.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE contypid = 'facet_basis'::regtype"
    ).fetchone()
    assert bases is not None
    assert all(f"'{basis}'" in bases[0] for basis in get_args(Basis))
    assert bases[0].count("::text") == len(get_args(Basis))


@pytest.mark.parametrize(
    ("columns", "check"),
    [
        ("grade_from = 5", "specification_facet_grades"),
        ("grade_from = 6, grade_to = 5", "specification_facet_grades"),
        ("grade_from = 5, grade_to = 14", "specification_facet_grade_to_check"),
        ("subject_key = 'Physik'", "specification_facet_subject_key_check"),
        ("subject_basis = 'model'", "facet_basis_check"),
    ],
)
async def test_the_table_takes_no_other(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, columns: str, check: str
) -> None:
    add_specification(sync, document.id, title="Plan")
    await write_facets(connection, document.id)

    with pytest.raises(errors.CheckViolation) as refused:
        sync.execute(f"UPDATE specification_facet SET {columns}")  # noqa: S608
    assert refused.value.diag.constraint_name == check
