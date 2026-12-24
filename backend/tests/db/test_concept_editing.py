"""What the editors change of a concept (app/db/concept_editing.py; plan M3b F1): its names, what is broader,
its granularity and definition - never its IRI -, and what is refused by name."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest

from app.db.candidates import search_concepts
from app.db.concept_editing import (
    BroaderRing,
    BroaderUnfit,
    ConceptChange,
    ConceptLabel,
    edit_concept,
)
from app.db.concept_merging import merge
from app.db.concept_standing import ConceptDecided, ConceptExists, NoConcept, StaleConcept
from app.db.concepts import NewConcept, by_label, propose
from app.vocab.form_values import FieldError
from tests.db.concept_rows import add_competency, add_concept
from tests.db.test_concept_review import confirmed, homes, row
from tests.db.test_decompositions import REJECTED, sync
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "homes", "sync", "url"]  # the fixtures, shared with test_concept_review


async def test_renaming_keeps_the_iri(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = await confirmed(connection, add_concept(sync, homes[0]))
    (iri,) = await row(connection, concept, "iri")

    assert await edit_concept(connection, concept, 2, {"label": "Die Elektrische Stromstärke"}) == 3

    assert await row(connection, concept, "iri, pref_label, label_key, origin_iri, method_iri") == (
        iri, "Die Elektrische Stromstärke", "elektrische stromstärke", CV + "orig_human", CV + "meth_manual",
    )  # fmt: skip


async def test_every_field_is_set_and_a_change_of_nothing_is_none(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    topic, field = add_concept(sync, None, "Elektrizität"), add_concept(sync, None, "Physik")
    concept = add_concept(sync, homes[0], origin_iri=CV + "orig_rule", rule_id="n1.new", confidence=0.7)
    change: ConceptChange = {
        "labels": [ConceptLabel("Ampere", "hidden"), ConceptLabel("Current", "alt", "en")],
        "broader": [topic, field],
        "granularity": CV + "gran_concept",
        "definition": " Ladung je Zeit. ",
    }

    assert await edit_concept(connection, concept, 1, change) == 2
    assert await edit_concept(connection, concept, 2, change) == 2
    assert await edit_concept(connection, concept, 2, {}) == 2

    assert await row(
        connection, concept, "granularity_iri, definition, origin_iri, rule_id, confidence, review_status_iri"
    ) == (CV + "gran_concept", "Ladung je Zeit.", CV + "orig_human", None, None, CV + "rev_proposed")
    names = sync.execute(
        "SELECT label, role, language, label_key FROM concept_label ORDER BY label"
    ).fetchall()
    assert names == [("Ampere", "hidden", "de", "ampere"), ("Current", "alt", "en", "current")]

    assert await edit_concept(
        connection, concept, 2, {"labels": [], "broader": [field], "granularity": None, "definition": None}
    ) == 3  # fmt: skip
    assert await row(connection, concept, "granularity_iri, granularity_scheme, definition") == (None,) * 3
    assert sync.execute("SELECT broader_id FROM concept_broader").fetchall() == [(field,)]
    assert sync.execute("SELECT count(*) FROM concept_label").fetchone() == (0,)


async def test_a_label_another_has_is_refused(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    general, other = add_concept(sync, None), add_concept(sync, None, "Strom")
    proposal = add_concept(sync, homes[0], "Ladung")
    down = add_concept(sync, homes[0], "Strom", review_status_iri=REJECTED)
    for concept, taken in ((general, other), (proposal, down)):
        with pytest.raises(ConceptExists) as exists:
            await edit_concept(connection, concept, 1, {"label": "der Strom"})
        assert exists.value.concept_id == taken

    # with a qualifier it is another; a proposal may be called as a confirmed one or a competency as any is
    assert await edit_concept(connection, general, 1, {"label": "Strom", "qualifier": "Fluss"}) == 2
    assert await edit_concept(connection, proposal, 1, {"label": "Stromstärke"}) == 2
    competency = add_competency(sync, None, general)
    assert await edit_concept(connection, competency, 1, {"label": "Strom"}) == 2


async def test_a_renamed_concept_is_found_by_its_former_label(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, None, "Strom")
    again = NewConcept("content", "der Strom", CV + "orig_model", CV + "meth_llmChoice")
    labels = [ConceptLabel("Current", "alt", "en")]
    await edit_concept(connection, concept, 1, {"label": "Ladungsbewegung", "labels": labels})

    ((found,),) = (await by_label(connection, homes[0], ["strom"])).values()
    assert found.id == concept
    assert await propose(connection, homes[0], again) == concept
    assert [hit.concept_id for hit in await search_concepts(connection, "Strom", document_id=None)] == [
        concept
    ]
    # another wording of it is no other name, and its own name none beside it
    await edit_concept(connection, concept, 2, {"label": "Die Ladungsbewegung"})
    names = "SELECT label, role FROM concept_label WHERE language = 'de'"
    assert sync.execute(names).fetchall() == [("Strom", "hidden")]
    await edit_concept(connection, concept, 3, {"label": "Strom"})
    assert sync.execute(names).fetchall() == [("Die Ladungsbewegung", "hidden")]

    # the editor may take it away
    await edit_concept(connection, concept, 4, {"labels": []})
    assert sync.execute("SELECT count(*) FROM concept_label").fetchone() == (0,)


async def test_a_renamed_proposal_is_not_proposed_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, homes[0], "Strom")
    await edit_concept(connection, concept, 1, {"label": "Ladungsbewegung"})
    again = NewConcept("content", "Strom", CV + "orig_model", CV + "meth_llmChoice")

    assert await propose(connection, homes[0], again) == concept
    # its own: another document proposes the label anew
    assert await propose(connection, homes[1], again) != concept


@pytest.mark.parametrize("carried", ["as its label", "beside its label", "by what was merged into it"])
async def test_a_former_label_another_concept_carries_is_not_kept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, carried: str
) -> None:
    concept = add_concept(sync, None, "Strom", qualifier="Fluss")
    other = add_concept(sync, None, "Strom" if carried == "as its label" else "Ladung")
    if carried == "beside its label":
        await edit_concept(connection, other, 1, {"labels": [ConceptLabel("Strom", "alt")]})
    if carried == "by what was merged into it":
        await merge(connection, add_concept(sync, None, "Strom"), other, 1)

    await edit_concept(connection, concept, 1, {"label": "Flusslauf", "qualifier": ""})

    assert sync.execute("SELECT count(*) FROM concept_label WHERE role = 'hidden'").fetchone() == (0,)


async def test_a_former_label_of_what_was_merged_into_the_concept_is_kept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Strom")
    await merge(connection, add_concept(sync, None, "Strom", qualifier="Physik"), concept, 1)

    await edit_concept(connection, concept, 1, {"label": "Ladungsbewegung"})

    assert sync.execute("SELECT concept_id, label FROM concept_label").fetchall() == [(concept, "Strom")]


async def test_two_renamed_alike_at_once_are_told_apart(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    first, second = add_concept(sync, None, "Strom"), add_concept(sync, None, "Ladung")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await edit_concept(other, first, 1, {"label": "Spannung"})
            waiting = asyncio.create_task(edit_concept(connection, second, 1, {"label": "Spannung"}))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(ConceptExists):
            await waiting


async def test_what_is_broader_makes_no_ring_and_names_no_other_document_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    general, topic = add_concept(sync, None), add_concept(sync, None, "Elektrizität")
    ours, foreign = add_concept(sync, homes[0], "Strom"), add_concept(sync, homes[1], "Strom")
    await edit_concept(connection, general, 1, {"broader": [topic]})

    for concept, broader in ((topic, general), (topic, topic)):
        with pytest.raises(BroaderRing):
            await edit_concept(connection, concept, 1, {"broader": [broader]})
    with pytest.raises(BroaderUnfit):
        await edit_concept(connection, ours, 1, {"broader": [foreign]})
    with pytest.raises(NoConcept):
        await edit_concept(connection, ours, 1, {"broader": [topic, uuid.uuid4()]})

    assert sync.execute("SELECT concept_id, broader_id FROM concept_broader").fetchall() == [(general, topic)]


async def test_a_concept_decided_on_or_seen_otherwise_is_not_changed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    general, merged = add_concept(sync, None), add_concept(sync, homes[0], "Strom")
    down = add_concept(sync, homes[0], "Ladung", review_status_iri=REJECTED)
    await merge(connection, merged, general, 1)

    for concept, revision in ((merged, 2), (down, 1)):
        with pytest.raises(ConceptDecided):
            await edit_concept(connection, concept, revision, {"label": "Volt"})
    with pytest.raises(StaleConcept):
        await edit_concept(connection, general, 2, {"label": "Volt"})


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"label": "  "}, "label"),
        ({"definition": "a" * 5001}, "definition"),
        ({"definition": "\x00"}, "definition"),
        ({"granularity": "gran_none"}, "granularity"),
        ({"labels": [ConceptLabel("...", "alt")]}, "labels"),
        ({"labels": [ConceptLabel("Volt", "pref")]}, "labels"),  # type: ignore[arg-type]
        ({"labels": [ConceptLabel("Volt", "alt", "Deutsch!")]}, "labels"),
        ({"labels": [ConceptLabel("Volt", "alt", "d\x00")]}, "labels"),
    ],
    ids=["blank", "long", "NUL", "granularity", "no letter", "role", "language", "language NUL"],
)
async def test_what_the_tables_do_not_keep_is_told_by_its_field(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, change: Any, field: str
) -> None:
    concept = add_concept(sync, None)

    with pytest.raises(FieldError) as refused:
        await edit_concept(connection, concept, 1, change)

    assert refused.value.key == field
    assert await row(connection, concept, "revision") == (1,)
