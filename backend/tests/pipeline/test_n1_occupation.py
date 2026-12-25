"""The rule n1.occupation of interpret.link (app/pipeline/n1_occupation.py; plan M3c F1): which occupation a
vocational document's specifications name. No model is asked. Every name and code is invented."""

from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.db.authority import Relation
from app.db.occupation_search import directory_names
from app.db.occupations import occupations_of, review_occupation
from app.db.source_queries import SERVICE
from app.domain.occupation import OccupationName
from app.jobs.context import JobContext
from app.pipeline import n1_occupation
from app.pipeline.n1_occupation import OpenSpecification, open_occupations
from app.pipeline.occupation_said import occupations_said
from tests.db.occupation_rows import BASE, FALTER, KNICKER, directory, of_esco, specification
from tests.db.test_authority_search import iri, load
from tests.pipeline.n1_link_support import linked
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.test_n2_job import aligned, counted, looked_up
from tests.pipeline.test_n2_job import linked as targets
from tests.pipeline.test_run import CV, a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture

SCHOOL = CV + "sec_school"
CONFIRMED, REJECTED = CV + "rev_confirmed", CV + "rev_rejected"


@pytest.fixture
def context(setup: Any, tmp_path: Path, database_url: str) -> JobContext:
    return n1_context(setup[0], tmp_path, None, database_url)


@pytest.fixture
def db(setup: Any) -> psycopg.AsyncConnection:
    connection: psycopg.AsyncConnection = setup[1]
    return connection


async def a_training_plan(
    db: psycopg.AsyncConnection, *fields: str | None, title: str = "Lehrplan", sector: str = "sec_vocational"
) -> Any:
    """A document of vocational education with a specification for each of ``fields``."""
    document = await a_document(db)
    await db.execute("UPDATE document SET sector_iri = %s WHERE id = %s", (CV + sector, document.id))
    for number, field in enumerate(fields):
        await specification(db, document.id, field, title, key=f"s{number}")
    return document


def document_of(made: Any, sector: str = "sec_vocational") -> Any:
    """The document as it is read once its sector is the one ``a_training_plan`` gave it."""
    return replace(made, sector_iri=CV + sector)


async def named(db: psycopg.AsyncConnection, document: Any) -> list[tuple[str | None, str | None]]:
    return [(link.name, link.mention_text) for link in await occupations_of(db, document.id, SERVICE)]


async def reworded(db: psycopg.AsyncConnection, document: Any, field: str) -> None:
    await db.execute("UPDATE specification SET field_text = %s WHERE document_id = %s", (field, document.id))


async def test_a_specification_is_linked_to_the_occupation_it_names(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(
        db, "Glimmerfalter und Glimmerfalterin", None, "Technik", title="Ausbildungsberuf Glimmerknicker/-in"
    )

    assert await linked(db, document, context) == "done"

    # the field before the title, which is read where that names none
    first, *others = await occupations_of(db, document.id, SERVICE)
    assert [(each.name, each.kldb_code) for each in others] == [("Glimmerknicker/in", "99999")] * 2
    assert (first.name, first.kldb_code, first.kldb_version, first.iri, first.mention_text) == (
        "Glimmerfalter/in", "99998", "2020", None, "Glimmerfalter und Glimmerfalterin",
    )  # fmt: skip
    assert (first.origin, first.rule_id, first.method, first.review_status, float(first.confidence or 0)) == (
        CV + "orig_rule", "n1.occupation", CV + "meth_lookup", CV + "rev_proposed", 0.9,
    )  # fmt: skip
    [(outcome, result)] = await n1_runs(db, document)
    assert (outcome, result["asked"], result["occupations"], result["occupations_open"]) == ("done", 0, 3, 0)
    assert await rows(db, "SELECT count(*) FROM occupation_link WHERE run_id IS NOT NULL") == [(3,)]
    # nothing left to do: no further run
    assert await linked(db, document, context) == "done"
    assert len(await n1_runs(db, document)) == 1


async def test_a_school_curriculum_names_no_occupation(
    db: psycopg.AsyncConnection, context: JobContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def asked(*_: Any) -> Any:
        raise AssertionError("the directory was asked")

    monkeypatch.setattr(n1_occupation, "directory_names", asked)
    monkeypatch.setattr(n1_occupation, "active_release", asked)
    await directory(db, FALTER)
    document = await a_training_plan(db, "Glimmerfalter/in", sector="sec_school")

    assert await linked(db, document, context) == "done"

    assert (await named(db, document), await n1_runs(db, document)) == ([], [])


async def test_without_the_kldb_nothing_is_said(db: psycopg.AsyncConnection, context: JobContext) -> None:
    document = await a_training_plan(db, "Glimmerfalter/in")

    assert await linked(db, document, context) == "done"

    assert (await named(db, document), await n1_runs(db, document)) == ([], [])


async def test_a_name_of_two_codes_is_counted_as_open(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER, KNICKER, OccupationName("99997", "Glimmerfalter/in"))
    document = await a_training_plan(db, "Glimmerfalter/in", "Glimmerknicker/in", title="Glimmerknicker/in")

    assert await linked(db, document, context) == "done"

    assert await named(db, document) == [("Glimmerknicker/in", "Glimmerknicker/in")]
    [(_, result)] = await n1_runs(db, document)
    assert (result["occupations"], result["occupations_open"]) == (1, 1)


async def test_what_nobody_decided_on_follows_the_text_and_the_directory(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)

    await reworded(db, document, "Glimmerknicker/in")
    await linked(db, document, context)
    assert await named(db, document) == [("Glimmerknicker/in", "Glimmerknicker/in")]

    longer = OccupationName("99997", "Glimmerknicker/in - Lampen")
    await directory(db, FALTER, longer, version="2021")
    await linked(db, document, context)
    assert await named(db, document) == []  # its code is gone
    await reworded(db, document, "Glimmerknicker/in für Lampen")
    await linked(db, document, context)
    assert await named(db, document) == [("Glimmerknicker/in - Lampen", "Glimmerknicker/in für Lampen")]


@pytest.mark.parametrize("status", [CONFIRMED, REJECTED])
async def test_what_a_person_decided_stays(
    db: psycopg.AsyncConnection, context: JobContext, status: str
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)
    [link] = await occupations_of(db, document.id, SERVICE)
    await review_occupation(db, document.id, link.id, status, revision=1, base=BASE)
    decided = await occupations_of(db, document.id, SERVICE)

    await directory(db, OccupationName("99998", "Schimmerfalter/in"), KNICKER, version="2021")  # renamed
    await linked(db, document, context)
    await directory(db, KNICKER, version="2022")  # gone
    await reworded(db, document, "Glimmerknicker/in")
    await linked(db, document, context)

    # confirmed, it settles the specification; rejected, that occupation alone
    stays, *others = await occupations_of(db, document.id, SERVICE)
    assert [stays] == decided
    assert [each.name for each in others] == ([] if status == CONFIRMED else ["Glimmerknicker/in"])
    await linked(db, document, context)
    assert len(await occupations_of(db, document.id, SERVICE)) == 1 + len(others)


async def test_a_specification_edited_or_decided_on_meanwhile_is_left(
    db: psycopg.AsyncConnection, context: JobContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(db, "Glimmerfalter/in")

    async def edited(*asked: Any) -> Any:
        found = await directory_names(*asked)
        await reworded(db, document, "Glimmerknicker/in")
        return found

    monkeypatch.setattr(n1_occupation, "directory_names", edited)

    assert await linked(db, document, context) == "done"

    assert await named(db, document) == []
    [(_, result)] = await n1_runs(db, document)
    assert result["occupations"] == 0


async def test_a_rejected_occupation_is_not_proposed_again(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)
    [link] = await occupations_of(db, document.id, SERVICE)
    await review_occupation(db, document.id, link.id, REJECTED, revision=1, base=BASE)

    await reworded(db, document, "Ausbildungsberuf Glimmerfalterin")
    await linked(db, document, context)

    assert [each.id for each in await occupations_of(db, document.id, SERVICE)] == [link.id]
    assert len(await n1_runs(db, document)) == 1


async def test_a_document_that_is_vocational_no_more_is_left(
    db: psycopg.AsyncConnection, context: JobContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    await directory(db, FALTER)
    document = await a_training_plan(db, "Glimmerfalter/in")

    async def moved(*asked: Any) -> Any:
        await db.execute("UPDATE document SET sector_iri = %s WHERE id = %s", (SCHOOL, document.id))
        return await directory_names(*asked)

    monkeypatch.setattr(n1_occupation, "directory_names", moved)

    assert await linked(db, document, context) == "done"

    assert await named(db, document) == []


async def test_a_link_has_the_words_as_they_are_now(db: psycopg.AsyncConnection, context: JobContext) -> None:
    await directory(db, FALTER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)

    await reworded(db, document, "Die Glimmerfalterin")
    await linked(db, document, context)

    assert await named(db, document) == [("Glimmerfalter/in", "Glimmerfalterin")]


async def test_what_is_left_open_can_be_asked_for(
    db: psycopg.AsyncConnection, context: JobContext, caplog: pytest.LogCaptureFixture
) -> None:
    more = [OccupationName(f"8{number:04}", "Schimmerfalter/in") for number in range(12)]
    await directory(db, FALTER, KNICKER, *more)
    document = await a_training_plan(
        db, "Glimmerfalter und Glimmerknicker", None, "Schimmerfalter/in", "Glimmerfalter/in", "Technik"
    )

    with caplog.at_level("INFO", logger=n1_occupation.__name__):
        assert await linked(db, document, context) == "done"

    ids = {key: made for key, made in await rows(db, "SELECT key, id FROM specification")}
    assert await open_occupations(context.pool, context.settings, document_of(document)) == [
        OpenSpecification(ids["s0"], ("Glimmerfalter und Glimmerknicker", "Lehrplan"), (FALTER, KNICKER)),
        OpenSpecification(ids["s2"], ("Schimmerfalter/in", "Lehrplan"), tuple(more[:10])),
    ]
    # the log has the count, and no word
    assert [record.getMessage() for record in caplog.records if record.name == n1_occupation.__name__] == [
        f"document {document.id}: 2 specifications name an occupation left open"
    ]


async def test_nothing_is_open_in_a_school_curriculum(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER, KNICKER)
    document = await a_training_plan(db, "Glimmerfalter und Glimmerknicker", sector="sec_school")

    assert await open_occupations(context.pool, context.settings, document_of(document, "sec_school")) == []


async def test_no_connection_is_held_while_names_are_compared(
    db: psycopg.AsyncConnection, context: JobContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    await directory(db, FALTER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    free = []

    async def compared(*asked: Any) -> Any:
        stats = context.pool.get_stats()
        free.append(stats["pool_available"] == stats["pool_size"])
        return await occupations_said(*asked)

    monkeypatch.setattr(n1_occupation, "occupations_said", compared)

    await linked(db, document, context)

    assert (free, len(await named(db, document))) == ([True], 1)


async def an_aligned(db: psycopg.AsyncConnection, context: JobContext, *, group: str = "9998") -> UUID:
    """The occupation of a document, confirmed there; the key leads to ``group``."""
    await directory(db, FALTER, key=(Relation("99998", group, 1),))
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)
    [link] = await occupations_of(db, document.id, SERVICE)
    await review_occupation(db, document.id, link.id, CONFIRMED, revision=1, base=BASE)
    return link.occupation_id


async def test_a_group_alone_proposes_nothing(db: psycopg.AsyncConnection, context: JobContext) -> None:
    occupation = await an_aligned(db, context)
    await load(db, "esco", of_esco(1, "Schimmerwart"))

    assert await aligned(db, context) == counted(open=1, not_loaded=2)

    assert (await targets(db, occupation), await looked_up(db, occupation)) == ({}, {"esco": "open"})


async def test_the_only_occupation_of_the_name_is_proposed(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    occupation = await an_aligned(db, context)
    await load(db, "esco", of_esco(1, "Schimmerwart"), of_esco(2, "Falterfachkraft", "Glimmerfalterin"))

    assert await aligned(db, context) == counted(linked=1, not_loaded=2)

    assert await targets(db, occupation) == {iri(2, "occupation"): "n2.occupation"}
    assert await rows(db, "SELECT relation_iri, method_iri, confidence::float8 FROM alignment") == [
        (CV + "rel_closeMatch", CV + "meth_lookup", 0.7)
    ]
    assert await aligned(db, context) == counted(not_loaded=2)


async def test_an_occupation_no_document_confirmed_is_not_looked_up(
    db: psycopg.AsyncConnection, context: JobContext
) -> None:
    await directory(db, FALTER)
    document = await a_training_plan(db, "Glimmerfalter/in")
    await linked(db, document, context)
    await load(db, "esco", of_esco(1, "Glimmerfalter"))

    assert await aligned(db, context) == counted(not_loaded=2)
