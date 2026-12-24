"""What N1's question offers to choose from, and the IRIs its answer is read by (plan M3b E2): the active
operator lemmas, the codes of its schema's schemes, and the competence dimensions of the document's own
competency models - the schema asks for a dimension of the document's model, none of a list in general.

X3 keeps a document's model as it is worded (a frame part), and a decomposition names a dimension of the
vocabulary by its IRI. So the vocabulary's model is offered whose dimensions, by any of their labels, hold
every label of the document's, two at least (``model_named``); one of the document's own - a subject's areas
the vocabulary does not hold - is not offered, as nothing could be stored of it. Offered too is a model a
dimension of which an editor set at one of the document's levels, unless the level is rejected. Whole models
only, as long as they come to no more than ``MOST_DIMENSIONS``."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg

from app.db.decompositions import REJECTED
from app.db.frame_parts import frame_parts_of
from app.domain.wording import folded
from app.pipeline.n1_read import operator_names
from app.pipeline.prompts.n1 import dimension_list
from app.vocab.lookup import CUR, SKOS, ConceptText, concept_details, concept_texts, notations_of

CV: Final = "https://w3id.org/wlo/curriculum/vocab#"
LEMMAS: Final = "https://w3id.org/wlo/curriculum/operator/Lemmas"
MOST_DIMENSIONS: Final = 40  # the vocabulary's largest model has 12

_LEMMAS = """
SELECT iri, coalesce(jsonb_path_query_array(properties -> %s, '$[*].value'), '[]')
FROM vocab_concept WHERE scheme_iri = %s AND retired_in IS NULL
"""
_DIMENSIONS = """
SELECT c.iri, c.scheme_iri, c.properties ? %(top)s
FROM vocab_concept c JOIN vocab_scheme s ON s.iri = c.scheme_iri
WHERE %(type)s = ANY (c.types) AND c.retired_in IS NULL AND s.retired_in IS NULL
ORDER BY c.scheme_iri, c.iri
"""
_MODELS_SET = """
SELECT DISTINCT c.scheme_iri
FROM level_assignment l JOIN vocab_concept c ON c.iri = l.competence_dimension_iri
WHERE l.document_id = %s AND l.review_status_iri <> %s
"""


@dataclass(frozen=True)
class Choices:
    operators: str  # as the task lists them (prompts/n1.py)
    dimensions: str
    operator_iris: Mapping[str, str]  # as the answer is read by them (n1_read.py)
    dimension_iris: Mapping[str, str]
    codes: Mapping[str, Mapping[str, str]]


@dataclass(frozen=True)
class Dimension:
    """A competence dimension of the vocabulary: the model it is of, its labels folded, and whether it is one
    of the model's top ones."""

    iri: str
    model: str
    labels: frozenset[str]
    top: bool


async def choices_of(connection: psycopg.AsyncConnection, document_id: UUID) -> Choices:
    """What a run of N1 on the document offers, the same for each of its requests."""
    cursor = await connection.execute(_LEMMAS, (SKOS + "hiddenLabel", LEMMAS))
    hidden = {iri: names for iri, names in await cursor.fetchall()}
    lemmas = await concept_details(connection, hidden)
    labels = {iri: lemma.label for iri, lemma in lemmas.items()}
    texts, iris = dimension_list(await _dimensions(connection, document_id))
    return Choices(
        operators=", ".join(sorted(labels.values(), key=str.casefold)),
        dimensions=texts,
        operator_iris=operator_names(
            labels, {iri: lemma.alt_labels for iri, lemma in lemmas.items()}, hidden
        ),
        dimension_iris=iris,
        codes={name: await notations_of(connection, CV + name) for name in ("Autonomies", "KnowledgeTypes")},
    )


async def _dimensions(connection: psycopg.AsyncConnection, document_id: UUID) -> list[ConceptText]:
    """The dimensions offered for the document, model by model."""
    cursor = await connection.execute(_MODELS_SET, (document_id, REJECTED))
    models = {model for (model,) in await cursor.fetchall()}
    named = [
        {folded(given["label"]) for given in part.content["dimensions"]}
        for part in await frame_parts_of(connection, document_id)
        if part.kind == "competencyModels"
    ]
    if not models and not named:
        return []
    cursor = await connection.execute(
        _DIMENSIONS, {"top": SKOS + "topConceptOf", "type": CUR + "CompetenceDimension"}
    )
    rows = await cursor.fetchall()
    details = await concept_details(connection, [iri for iri, _, _ in rows])
    known = [
        Dimension(iri, model, frozenset(map(folded, (details[iri].label, *details[iri].alt_labels))), top)
        for iri, model, top in rows
    ]
    models |= {model for labels in named if (model := model_named(labels, known)) is not None}
    offered: list[str] = []
    for model in sorted(models):
        of_model = [dimension.iri for dimension in known if dimension.model == model]
        if len(offered) + len(of_model) <= MOST_DIMENSIONS:
            offered += of_model
    texts = await concept_texts(connection, offered)
    return [texts[iri] for iri in offered]


def model_named(named: Collection[str], known: Sequence[Dimension]) -> str | None:
    """The model of the ``known`` dimensions that a document's model of the folded labels ``named`` is: it has
    a dimension for each, two at least, and its top ones differ the least from those named - the models share
    labels ("Fachkompetenz"). None where no model has them all, or two fit alike."""
    fits: dict[str, int] = {}
    for model in {dimension.model for dimension in known}:
        own = [dimension for dimension in known if dimension.model == model]
        meant = {dimension.iri for dimension in own if not dimension.labels.isdisjoint(named)}
        if len(meant) >= 2 and all(any(label in item.labels for item in own) for label in named):
            fits[model] = len(meant ^ {dimension.iri for dimension in own if dimension.top})
    best = [model for model, apart in fits.items() if apart == min(fits.values())]
    return best[0] if len(best) == 1 else None
