"""What N1's question offers to choose from (app/pipeline/n1_lists.py; plan M3b E2): the lemmas, and the
dimensions of those competency models of the vocabulary that the document itself has - none is guessed."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE, Reader
from app.db.values import replace_values
from app.domain.l2 import Holder, LevelDraft, ValueDrafts
from app.pipeline.n1_decompose import interpret_document
from app.pipeline.n1_lists import Dimension, choices_of, model_named
from tests.pipeline.n1_support import (
    Decomposer,
    a_model_of,
    a_plan,
    answered,
    entry,
    n1_context,
    n1_job,
    statement_named,
)
from tests.pipeline.test_run import a_document, setup

ADULT = "https://w3id.org/wlo/curriculum/profile/adult-education#"
LVL = "https://w3id.org/wlo/curriculum/level/"
KD = "https://w3id.org/wlo/curriculum/dimension/"
__all__ = ["setup"]  # the fixture, shared with test_run


def dimensions(scheme: str, top: tuple[str, ...], below: tuple[str, ...] = ()) -> list[Dimension]:
    return [Dimension(f"{scheme}/{name}", scheme, frozenset({name}), name in top) for name in (*top, *below)]


THREE = dimensions("three", ("fach", "selbst", "sozial"), ("methoden", "lernen"))
FOUR = dimensions("four", ("fach", "selbst", "sozial", "methoden"))


@pytest.mark.parametrize(
    ("named", "model"),
    [
        ({"fach", "selbst", "sozial"}, "three"),  # its top dimensions, no more
        ({"fach", "selbst", "sozial", "methoden"}, "four"),
        ({"fach", "lernen"}, "three"),  # the only one that has both
        ({"fach", "zeichnen"}, None),  # a model of the document's own
        ({"fach"}, None),  # one label says no model
        (set(), None),
    ],
)
def test_the_model_a_document_names_is_the_one_whose_dimensions_fit_best(
    named: set[str], model: str | None
) -> None:
    assert model_named(named, [*THREE, *FOUR]) == model


def test_two_models_that_fit_alike_are_none() -> None:
    assert (
        model_named(
            {"fach", "selbst"}, [*dimensions("a", ("fach", "selbst")), *dimensions("b", ("fach", "selbst"))]
        )
        is None
    )


@pytest.mark.pg
@pytest.mark.anyio
class TestStore:
    async def test_the_lemmas_are_offered_by_label_and_found_by_every_name(self, setup: Any) -> None:
        _, connection = setup
        document = await a_document(connection)

        found = await choices_of(connection, document.id)

        labels = found.operators.split(", ")
        assert labels == sorted(labels, key=str.casefold) and "auswählen" in labels
        lemma = "https://w3id.org/wlo/curriculum/operator/auswaehlen"
        assert found.operator_iris["auswählen"] == found.operator_iris["wählen … aus"] == lemma
        assert found.codes["Autonomies"]["guided"].endswith("#aut_guided")
        assert found.codes["KnowledgeTypes"]["factual"].endswith("#kt_factual")
        assert (found.dimensions, found.dimension_iris) == ("", {})  # the document has no model

    async def test_a_retired_lemma_is_not_offered(self, setup: Any) -> None:
        _, connection = setup
        document = await a_document(connection)
        await connection.execute(
            "UPDATE vocab_concept SET retired_in = (SELECT max(id) FROM vocab_release)"
            " WHERE iri = 'https://w3id.org/wlo/curriculum/operator/auswaehlen'"
        )

        found = await choices_of(connection, document.id)

        assert "auswählen" not in found.operators.split(", ")
        assert "wählen … aus" not in found.operator_iris

    async def test_the_dimensions_of_the_vocational_model_are_told_from_the_general_ones(
        self, setup: Any
    ) -> None:
        _, connection = setup
        document = await a_document(connection)
        await a_model_of(connection, document, "Fachkompetenz", "Selbstkompetenz", "Sozialkompetenz")

        found = await choices_of(connection, document.id)

        assert set(found.dimension_iris.values()) == {
            KD + name
            for name in (
                "kmk-subject", "kmk-self", "kmk-social", "kmk-method", "kmk-communication", "kmk-learning",
            )
        }  # fmt: skip
        assert list(found.dimension_iris) == ["D1", "D2", "D3", "D4", "D5", "D6"]

    async def test_the_model_of_a_dimension_set_at_a_level_is_offered(self, setup: Any) -> None:
        _, connection = setup
        document = await a_plan(connection, "Sie messen Strom.")
        target, revision, _ = await statement_named(connection, document, "Sie messen Strom.")
        level = LevelDraft(LVL + "cefr-B1", competence_dimension=ADULT + "act-lesen")
        assert await replace_values(
            connection, Reader(document.owner_id, sees_all=False), Holder("statement", target), revision,
            ValueDrafts(levels=(level,)),
        )  # fmt: skip

        found = await choices_of(connection, document.id)

        assert len(found.dimension_iris) == 8
        assert all(iri.startswith(ADULT + "act-") for iri in found.dimension_iris.values())

        await connection.execute(
            "UPDATE level_assignment SET review_status_iri = %s",
            ("https://w3id.org/wlo/curriculum/vocab#rev_rejected",),
        )
        assert (await choices_of(connection, document.id)).dimension_iris == {}


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_dimensions_are_those_of_the_document_s_own_competency_model(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    await a_model_of(
        connection, document, "Sachkompetenz", "Erkenntnisgewinnung", "Kommunikation", "Bewertung"
    )
    model = Decomposer()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        model(messages, info)
        return answered({"decompositions": [entry("a1", "messen", "Strom", competenceDimension="D2")]}, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
    )

    listed = model.prompts[0].split("(competenceDimension) ===\n")[1].split("\n\n")[0].splitlines()
    assert listed == [
        "D1: Kommunikationskompetenz", "D2: Bewertungskompetenz", "D3: Erkenntnisgewinnungskompetenz",
        "D4: Sachkompetenz",
    ]  # fmt: skip
    [made] = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    assert made.competence_dimension == "https://w3id.org/wlo/curriculum/dimension/nw-evaluation"
