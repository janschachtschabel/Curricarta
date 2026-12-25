"""What each source says of a curriculum on the map (plan M4 A1, app/db/facets.py): which entries of the
register are asked, which values and words of a specification are read, and whose country it is."""

from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.db.document_meta import NewWork, set_work
from app.db.draft_copy import copy_document
from app.db.facets import reckoned, set_facets, write_facets
from app.db.freezing import freeze
from app.domain.subjects import subject_of
from tests.db.l1 import CV, add_specification
from tests.db.l2 import add_value
from tests.db.test_editing import document
from tests.db.test_facets import CONFIRMED, another_entry, said, seeded, sync, the_one
from tests.db.test_freeze import BASE, ready
from tests.db.test_nodes import connection, owner, url
from tests.domain.plan_titles import TITLES

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_facets


async def test_the_register_is_asked_at_every_entry_of_the_address_and_the_file(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    add_specification(sync, document.id, title="Plan")
    address = "https://example.org/plan.pdf"
    other = another_entry(sync, url=address)
    seeded(sync, other, "chemie", 5, 10)
    sync.execute("UPDATE source SET url = %s WHERE id = %s", (address, document.source_id))
    # an entry the seed does not know is told nothing by another's
    assert said(await the_one(connection, document.id)) == (None, None, (), ())

    seeded(sync, document.source_id)
    assert said(await the_one(connection, document.id)) == (None, None, (), ("gymnasium",))

    sync.execute("UPDATE source SET url = 'https://example.org/other.pdf' WHERE id = %s", (other,))
    assert said(await the_one(connection, document.id))[0] == "physik"

    sync.execute(
        "UPDATE source o SET file_id = s.file_id, file_name = s.file_name, mime = s.mime,"
        " register_status = 'acquired' FROM source s WHERE s.id = %s AND o.id = %s",
        (document.source_id, other),
    )
    assert said(await the_one(connection, document.id))[0] is None


async def test_the_register_speaks_of_no_one_among_several_specifications(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    seeded(sync, document.source_id)
    add_specification(sync, document.id, "a", title="Plan")
    add_specification(sync, document.id, "b", title="Chemie")

    first, second = await reckoned(connection, document.id)

    assert (said(first), said(second)) == ((None, None, (), ()), ("chemie", None, (), ()))


async def test_what_x1_read_stands_back_behind_the_contexts_of_the_editors(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    made = add_specification(sync, document.id, title="Physik", applicability=Jsonb({
        "sector": CV + "sec_school", "timeText": "Klassen 5\u201310", "institutionText": "Gymnasium",
    }))  # fmt: skip
    assert said(await the_one(connection, document.id)) == (
        "physik", (5, 10), ("lower_secondary",), ("gymnasium",),
    )  # fmt: skip

    # proposed it says nothing yet, but X1's reading is no longer the last word
    context = add_value(
        sync, "applicability_context", document.id, "specification_id", made, institution_text="Realschule"
    )
    add_value(sync, "time_span", document.id, "applicability_context_id", context, span_from=7, span_to=8)
    assert said(await the_one(connection, document.id)) == ("physik", None, (), ())

    sync.execute("UPDATE time_span SET review_status_iri = %s", (CONFIRMED,))
    assert said(await the_one(connection, document.id)) == ("physik", None, (), ())  # its context is not

    sync.execute("UPDATE applicability_context SET review_status_iri = %s", (CONFIRMED,))
    found = await the_one(connection, document.id)
    assert said(found) == ("physik", (7, 8), ("lower_secondary",), ("realschule",))
    assert (found.facets.grades_basis, found.facets.forms_basis) == ("value", "value")


@pytest.mark.parametrize(
    "span",
    [
        {"time_relation_scheme": CV + "TimeRelations", "time_relation_iri": CV + "trel_endOf"},
        {"span_to": None},
        {"span_from": 5.5},
        {"span_to": 14},
    ],
)
async def test_a_confirmed_level_that_is_no_span_leaves_the_grades_open(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, span: dict[str, Any]
) -> None:
    seeded(sync, document.source_id)  # the register's 5 to 9 is not asked against what the editors confirmed
    made = add_specification(sync, document.id, title="Physik")
    add_value(sync, "time_span", document.id, "specification_id", made,
              **({"review_status_iri": CONFIRMED} | span))  # fmt: skip

    assert (await the_one(connection, document.id)).facets.grades is None


@pytest.mark.parametrize(
    "span", [{"time_kind_iri": CV + "time_trainingYear"}, {"review_status_iri": CV + "rev_proposed"}]
)
async def test_a_value_of_another_kind_or_not_confirmed_says_nothing_of_the_grades(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, span: dict[str, Any]
) -> None:
    seeded(sync, document.source_id)
    made = add_specification(sync, document.id, title="Physik")
    add_value(sync, "time_span", document.id, "specification_id", made,
              **({"review_status_iri": CONFIRMED} | span))  # fmt: skip

    assert (await the_one(connection, document.id)).facets.grades == (5, 9)


async def test_the_first_country_of_the_document_goes_before_its_work_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    add_specification(sync, document.id, title="Klassen 5\u20136")
    await set_work(connection, owner(document), document.id, NewWork("Lehrplan", "DE-BE", "lp"))
    assert (await the_one(connection, document.id)).facets.stages == ("primary",)

    sync.execute("UPDATE document SET regions = ARRAY['DE-NW', 'DE-BB'] WHERE id = %s", (document.id,))
    assert (await the_one(connection, document.id)).facets.stages == ("lower_secondary",)


async def test_a_title_s_subject_is_stored_as_the_reader_takes_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    for number, (title, _) in enumerate(TITLES):
        add_specification(sync, document.id, f"s-{number}", title=title)

    await write_facets(connection, document.id)

    stored = sync.execute(
        "SELECT s.title, f.subject_key FROM specification s JOIN specification_facet f"
        " ON f.specification_id = s.id WHERE s.document_id = %s",
        (document.id,),
    ).fetchall()
    assert dict(stored) == {title: subject_of(title) for title, _ in TITLES}


async def test_no_grades_by_hand_outlive_a_freeze_and_a_copy(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    seeded(sync, document.source_id)
    made = add_specification(sync, document.id, title="Klassen 5\u201310", field_text="Physik")
    await ready(connection, document)
    await set_facets(connection, document.id, made, None, {"grades": "none"})

    await freeze(connection, document.id, BASE, accept_violations=False)
    await write_facets(connection, document.id)
    copy = await copy_document(connection, document.id)

    for held in (document.id, copy):
        found = await the_one(connection, held)
        assert (found.facets.grades, found.facets.grades_basis, found.facets.stages) == (None, "human", ())
        assert (found.facets.subject, found.revision) == ("physik", 1)
