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
from app.db.concept_merging import merge, undo_merge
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
    assert [
        hit.concept_id for hit in await search_concepts(connection, "Strom", document_id=None, former=True)
    ] == [concept]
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
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID], carried: str
) -> None:
    concept = add_concept(sync, None, "Strom")
    named = {"qualifier": "Physik"} if carried == "as its label" else {}
    other = add_concept(sync, None, "Strom" if named else "Ladung", **named)
    if carried == "beside its label":
        await edit_concept(connection, other, 1, {"labels": [ConceptLabel("Strom", "alt")]})
    if carried == "by what was merged into it":
        await merge(connection, add_concept(sync, homes[0], "Strom"), other, 1)

    await edit_concept(connection, concept, 1, {"label": "Flusslauf"})

    assert sync.execute("SELECT count(*) FROM concept_label WHERE role = 'hidden'").fetchone() == (0,)


async def test_a_former_label_of_what_was_merged_into_the_concept_is_kept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Strom")
    await merge(connection, add_concept(sync, None, "Strom", qualifier="Physik"), concept, 1)

    await edit_concept(connection, concept, 1, {"label": "Ladungsbewegung"})

    assert sync.execute("SELECT concept_id, label FROM concept_label").fetchall() == [(concept, "Strom")]


@pytest.mark.parametrize("why", ["renamed", "confirmed otherwise", "merged"])
async def test_a_name_that_needed_a_qualifier_leads_nowhere(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID], why: str
) -> None:
    home = None if why == "renamed" else homes[1]
    river = add_concept(sync, home, "Strom", qualifier="Fluss")
    if why == "renamed":
        await edit_concept(connection, river, 1, {"label": "Großer Fluss", "qualifier": ""})
    elif why == "confirmed otherwise":
        await confirmed(connection, river, label="Großer Fluss")
    else:
        await merge(connection, river, add_concept(sync, None, "Großer Fluss"), 1)
    names = [] if why == "merged" else [("Strom", "ambiguous")]
    assert sync.execute("SELECT label, role FROM concept_label").fetchall() == names

    assert await by_label(connection, homes[0], ["strom"]) == {"strom": []}
    electric = NewConcept("content", "Strom", CV + "orig_model", CV + "meth_llmChoice")
    made = await propose(connection, homes[0], electric)

    assert await row(connection, made, "home_document_id") == (homes[0],)
    # whoever chooses among the candidates is shown it, by its former name too
    hits = await search_concepts(connection, "Strom", document_id=None, former=True)
    assert [hit.label for hit in hits] == ["Großer Fluss"]


async def test_a_concept_called_by_its_ambiguous_label_has_no_second_name(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Strom", qualifier="Fluss")
    for revision, change in enumerate(
        ({"label": "Fluss", "qualifier": ""}, {"label": "Strom"}, {"label": "Ladungsbewegung"}), 1
    ):
        await edit_concept(connection, concept, revision, change)  # type: ignore[arg-type]

    # without a qualifier it was the one of the name
    found = sync.execute("SELECT label, role FROM concept_label ORDER BY label").fetchall()
    assert found == [("Fluss", "hidden"), ("Strom", "hidden")]


@pytest.mark.parametrize("how", ["confirmed", "renamed", "merged", "merged in a group", "taken apart"])
async def test_a_former_label_goes_to_who_is_called_so(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID], how: str
) -> None:
    # a document's own that was called so, and a confirmed one
    own = add_concept(sync, homes[2], "Strom")
    await edit_concept(connection, own, 1, {"label": "Fluss"})
    first = add_concept(sync, None, "Ladung" if how == "taken apart" else "Strom")
    second = add_concept(sync, None, "Strom") if how == "taken apart" else None
    if second is not None:
        await merge(connection, second, first, 1)
        await edit_concept(connection, first, 1, {"label": "Strom"})
    (revision,) = await row(connection, first, "revision")
    await edit_concept(connection, first, revision, {"label": "Ladungsbewegung"})
    assert sync.execute("SELECT count(*) FROM concept_label WHERE label = 'Strom'").fetchone() == (
        1 if how == "taken apart" else 2,  # called so again meanwhile, the first took it from the other
    )

    if how == "confirmed":
        second = await confirmed(connection, add_concept(sync, homes[0], "Strom"), label="Strom")
    elif how == "renamed":
        second = add_concept(sync, None, "Stromfluss")
        await edit_concept(connection, second, 1, {"label": "Strom"})
    elif how == "merged":
        second = add_concept(sync, None, "Stromfluss")
        await merge(connection, add_concept(sync, homes[0], "Strom"), second, 1)
    elif how == "merged in a group":
        group = [add_concept(sync, home, "Strom") for home in homes[:2]]
        second = await confirmed(connection, *group, label="Stromfluss")
    else:
        assert second is not None
        await undo_merge(connection, second, 2)

    ((found,),) = (await by_label(connection, homes[2], ["strom"])).values()
    assert found.id == second
    held = sync.execute("SELECT concept_id FROM concept_label WHERE label = 'Strom'").fetchall()
    assert held == ([(second,)] if how == "merged in a group" else [])
    # who has the first one open is told that its names changed
    with pytest.raises(StaleConcept):
        await edit_concept(connection, first, revision + 1, {"definition": "Bewegung."})
    if how.startswith("merged"):
        again = NewConcept("content", "Strom", CV + "orig_model", CV + "meth_llmChoice")
        assert await propose(connection, homes[2], again) == second


@pytest.mark.parametrize("how", ["confirmed", "renamed", "named so twice", "taken apart"])
async def test_a_former_label_is_left_to_the_search_where_a_qualified_name_takes_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID], how: str
) -> None:
    first, second = add_concept(sync, None, "Strom"), add_concept(sync, None, "Stromfluss")
    if how == "taken apart":
        second = add_concept(sync, homes[0], "Strom", qualifier="Physik")
        await confirmed(connection, second, label="Strom", qualifier="Physik")
        await merge(connection, second, add_concept(sync, None, "Fluss"), 2)
    change: ConceptChange = {"label": "Ladungsbewegung"}
    if how == "named so twice":
        change["labels"] = [ConceptLabel("Strom", "ambiguous"), ConceptLabel("Strom", "hidden")]
    elif how == "taken apart":  # by the editor: beside another of the name it is not kept by itself
        change["labels"] = [ConceptLabel("Strom", "hidden")]
    await edit_concept(connection, first, 1, change)

    if how == "confirmed":
        await confirmed(connection, add_concept(sync, homes[0], "Strom"), label="Strom", qualifier="Physik")
    elif how != "taken apart":
        await edit_concept(connection, second, 1, {"label": "Strom", "qualifier": "Physik"})
    else:
        await undo_merge(connection, second, 3)

    held = "SELECT concept_id, role FROM concept_label WHERE label = 'Strom'"
    assert sync.execute(held).fetchall() == [(first, "ambiguous")]
    assert first in [
        hit.concept_id for hit in await search_concepts(connection, "Strom", document_id=None, former=True)
    ]
    ((*found,),) = (await by_label(connection, homes[2], ["strom"])).values()
    assert first not in [each.id for each in found]
    again = NewConcept("content", "Strom", CV + "orig_model", CV + "meth_llmChoice")
    made = await propose(connection, homes[2], again)
    assert await row(connection, made, "home_document_id") == (homes[2],)  # which of the two is open
    with pytest.raises(StaleConcept):
        await edit_concept(connection, first, 2, {"definition": "Bewegung."})


async def test_a_former_label_that_a_qualified_name_carries_is_kept_for_the_search(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    concept, river = add_concept(sync, None, "Strom"), add_concept(sync, None, "Strom", qualifier="Fluss")

    await edit_concept(connection, concept, 1, {"label": "Ladungsbewegung"})

    held = "SELECT concept_id, role FROM concept_label WHERE label = 'Strom'"
    assert sync.execute(held).fetchall() == [(concept, "ambiguous")]
    # beside one called so without a qualifier it is that one's alone
    bare = add_concept(sync, None, "Strom")
    await edit_concept(connection, river, 1, {"label": "Bach", "qualifier": ""})
    other = add_concept(sync, None, "Volt")
    add_concept(sync, None, "Volt", qualifier="Einheit")
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, 'Volt', 'volt', 'alt')",
        (bare,),
    )
    await edit_concept(connection, other, 1, {"label": "Spannung"})
    assert sync.execute("SELECT concept_id FROM concept_label WHERE label = 'Volt'").fetchall() == [(bare,)]


async def test_a_former_label_stays_where_a_homonym_or_a_proposal_is_merged(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    first = add_concept(sync, None, "Strom")
    await edit_concept(connection, first, 1, {"label": "Ladungsbewegung"})
    river = add_concept(sync, homes[0], "Strom", qualifier="Fluss")

    await merge(connection, river, add_concept(sync, None, "Fluss"), 1)
    await merge(connection, add_concept(sync, homes[1], "Strom"), add_concept(sync, homes[1], "Bach"), 1)
    await merge(connection, add_concept(sync, homes[2], "Strom"), first, 1)  # into itself
    # homonyms confirmed under another name, and a proposal called so
    rivers = [add_concept(sync, home, "Strom", qualifier="Wasser") for home in homes[1:]]
    await confirmed(connection, *rivers, label="Großer Fluss")
    await edit_concept(connection, add_concept(sync, homes[0], "Strömung"), 1, {"label": "Strom"})

    held = "SELECT concept_id FROM concept_label WHERE label = 'Strom' AND role = 'hidden'"
    assert sync.execute(held).fetchall() == [(first,)]


async def test_a_former_label_is_kept_beside_who_does_not_take_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    # an ambiguous one is several concepts'; one merged into a document's proposal names nothing for others
    river, electric = add_concept(sync, None, "Strom", qualifier="Fluss"), add_concept(sync, None, "Strom")
    await edit_concept(connection, river, 1, {"label": "Großer Fluss"})
    volt = add_concept(sync, None, "Volt")
    await merge(connection, add_concept(sync, homes[0], "Volt"), add_concept(sync, homes[0], "Zahl"), 1)
    await edit_concept(connection, volt, 1, {"label": "Spannung"})
    held = "SELECT concept_id, label, role FROM concept_label ORDER BY label"
    assert sync.execute(held).fetchall() == [(river, "Strom", "ambiguous"), (volt, "Volt", "hidden")]

    # nor does it go to the concept it leads to already
    await merge(connection, volt, electric, 2)
    await edit_concept(connection, electric, 1, {"label": "Volt"})
    assert (volt, "Volt", "hidden") in sync.execute(held).fetchall()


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


async def test_a_name_is_kept_without_the_signs_nobody_sees(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept, other = add_concept(sync, None), add_concept(sync, None, "Strom")
    with pytest.raises(ConceptExists) as exists:
        await edit_concept(connection, concept, 1, {"label": "Str\x01om"})
    assert exists.value.concept_id == other

    await edit_concept(connection, concept, 1, {"label": "\u202eStrom", "qualifier": "Phy\u00adsik\u2800"})

    assert await row(connection, concept, "pref_label, label_key, qualifier") == ("Strom", "strom", "Physik")


async def test_a_name_kept_before_stays_as_it_is_until_it_is_changed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    label = "Strom\u00adstärke"
    concept = add_concept(sync, homes[0], label, label_key="stromstärke")
    named = "pref_label, qualifier, origin_iri"

    assert await edit_concept(connection, concept, 1, {"label": label}) == 1  # nothing changed
    await edit_concept(connection, concept, 1, {"label": label, "qualifier": "Physik"})
    assert await row(connection, concept, named) == (label, "Physik", CV + "orig_human")

    second = add_concept(sync, homes[1], label, label_key="stromstärke")
    await confirmed(connection, second, label=label)  # as proposed
    assert await row(connection, second, named) == (label, "", CV + "orig_model")
