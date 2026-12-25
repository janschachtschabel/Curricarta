"""The requests of N2's choice (plan M3c C4): the cases that go into one question (``batches_of``), what is
offered for each (``offers_of``, ``candidates_of``), and the question's text (``question_of``).

Wikidata's cases and ESCO's are asked apart: a relation is chosen for the second alone. So are the occupations
among ESCO's, whose candidates are occupations: those app/db/occupation_search.py has, in its order.
The GND's are not asked: its record follows the item chosen here, by rule, at the next align.run
(app/pipeline/alignment.py).

Never a candidate is an entry a person rejected, nor one that is nothing a concept can be: a page of homonyms
of Wikipedia, or an entry of ESCO that is no skill. Of what is left the first ``MOST_CANDIDATES`` are offered,
in this order: an entry named as the concept is, its qualifier with it; then those found by a name of the
concept, the best of each name in turn - its label's first, then its alternatives' - as the search ranks them
(app/db/authority_search.py); and for ESCO, behind them, those alike by words, the best fitting first.
An item goes with the introduction of its article in Wikipedia, where the active release has one
(app/db/introductions.py). A new release of these asks nothing again.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final
from uuid import UUID

import psycopg

from app.core.settings import Settings
from app.db.alignment_lookup import DueSource
from app.db.alignment_open import OpenCase, open_cases
from app.db.authority import active_release
from app.db.authority_search import Found, skills_like, titled
from app.db.decompose_notes import Asker
from app.db.introductions import introductions_of
from app.db.occupation_search import esco_occupations
from app.db.occupations import kldb_names
from app.domain.alignment import System, same_name, target_iri
from app.jobs.outcome import PermanentError
from app.llm.budget import count_tokens
from app.llm.settings import LLMSettings
from app.pipeline.interpretation import unlocked
from app.pipeline.n1_batches import packed, room_beside
from app.pipeline.n2_rules import keys_of
from app.pipeline.prompts.n2 import MOST_CANDIDATES, ChoiceItem, choice_task

PURPOSE: Final = "n2.choose"  # as the ledger books its requests
CHOSEN_IN: Final[tuple[System, ...]] = ("wikidata", "esco")
CASES_PER_REQUEST: Final = 10


@dataclass(frozen=True)
class Offered:
    case: OpenCase
    candidates: tuple[Found, ...]  # in the order of their numbers, from 1


@dataclass(frozen=True)
class Offers:
    """What a request is about: the cases still open with a candidate; how many were settled since the batch
    was read, and how many have none."""

    offered: list[Offered]
    changed: int
    no_candidate: int


async def startable(connection: psycopg.AsyncConnection, settings: Settings) -> None:
    """PermanentError where the job asks nothing whatever is due."""
    unlocked(settings)
    if not [each for each in CHOSEN_IN if await active_release(connection, each) is not None]:
        raise PermanentError("authority_not_loaded", "no release of Wikidata or ESCO is loaded")


def batches_of(cases: Sequence[OpenCase], llm: LLMSettings) -> tuple[list[Sequence[OpenCase]], int]:
    """The cases of each request, all of one system and all occupations or none, in their order, and how many
    are too long for any."""
    batches: list[Sequence[OpenCase]] = []
    too_long = 0
    for system, occupations in (*((each, False) for each in CHOSEN_IN), ("esco", True)):
        said = (
            (case, _said(case))
            for case in cases
            if case.system == system and _is_occupation(case.source) == occupations
        )
        room = room_beside(choice_task(system, [], occupations=occupations), llm)
        some, more = packed(said, room, llm, CASES_PER_REQUEST)
        batches += some
        too_long += more
    return batches, too_long


async def offers_of(connection: psycopg.AsyncConnection, asker: Asker, batch: Sequence[OpenCase]) -> Offers:
    """The cases of ``batch`` as they are now, each with its candidates in the active release."""
    system = batch[0].system
    still = await open_cases(connection, system, asker, [case.source.id for case in batch])
    refused = {case.source.id: case.refused for case in still}
    candidates = await candidates_of(connection, system, [case.source for case in still], refused)
    if system == "wikidata":
        candidates = await _introduced(connection, candidates)
    offered = [Offered(case, some) for case, some in zip(still, candidates, strict=True) if some]
    return Offers(offered, len(batch) - len(still), len(still) - len(offered))


async def _introduced(
    connection: psycopg.AsyncConnection, candidates: Sequence[tuple[Found, ...]]
) -> list[tuple[Found, ...]]:
    """The items with what their articles say, read once for all of them."""
    said = await introductions_of(connection, {each.id for some in candidates for each in some})
    return [
        tuple(replace(each, introduction=said[each.id].text) if each.id in said else each for each in some)
        for some in candidates
    ]


def question_of(batch: Sequence[Offered], llm: LLMSettings) -> tuple[list[ChoiceItem], str]:
    """The batch's cases under their keys in the question, and its text: with as many candidates of each as
    the model's window holds, but one at least."""
    room, most = room_beside("", llm), MOST_CANDIDATES
    first = batch[0].case
    while True:
        items = [
            _item(f"e{number}", each.case, each.candidates[:most]) for number, each in enumerate(batch, 1)
        ]
        task = choice_task(first.system, items, occupations=_is_occupation(first.source))
        if most == 1 or count_tokens(task) <= room:
            return items, task
        most //= 2


def _is_occupation(source: DueSource) -> bool:
    return source.concept_class == "occupation"


def _said(case: OpenCase) -> str:
    source = case.source
    names = (source.label, source.qualifier, *source.alternatives)
    return "\n".join((*names, case.broader or "", case.definition or ""))


def _item(key: str, case: OpenCase, candidates: tuple[Found, ...]) -> ChoiceItem:
    source = case.source
    return ChoiceItem(
        key, source.label, source.qualifier, source.alternatives, case.broader, case.definition, candidates
    )


async def candidates_of(
    connection: psycopg.AsyncConnection, system: System, sources: Sequence[DueSource],
    refused: Mapping[UUID, Collection[str]] | None = None,
) -> list[tuple[Found, ...]]:  # fmt: skip
    """What Wikidata or ESCO has for each concept, in the order the model sees it, as the module says; without
    the entries ``refused`` for it, given as IRIs by its id. A question too long shows fewer of them, the
    first (``question_of``)."""
    without = refused or {}
    occupations = await _occupations(connection, [each for each in sources if _is_occupation(each)], without)
    everything, sources = sources, [each for each in sources if not _is_occupation(each)]
    keys = [keys_of(source) for source in sources]
    found = await titled(connection, system, {key for some in keys for key in some})
    alike: Sequence[Sequence[Found]] = [()] * len(sources)
    if system == "esco":
        most = MOST_CANDIDATES + max(map(len, without.values()), default=0)
        alike = await skills_like(connection, [source.label for source in sources], limit=most)
    picked = occupations | {
        source.id: _picked(system, source, [found[key] for key in some], like, without.get(source.id, ()))
        for source, some, like in zip(sources, keys, alike, strict=True)
    }
    return [picked[source.id] for source in everything]


async def _occupations(
    connection: psycopg.AsyncConnection, sources: Sequence[DueSource], refused: Mapping[UUID, Collection[str]]
) -> dict[UUID, tuple[Found, ...]]:
    names = await kldb_names(connection, [source.id for source in sources])
    found = await esco_occupations(connection, [names[source.id] for source in sources])
    return {
        source.id: tuple(
            each for each in some.candidates if target_iri("esco", each.id) not in refused.get(source.id, ())
        )[:MOST_CANDIDATES]
        for source, some in zip(sources, found, strict=True)
    }


def _picked(
    system: System, source: DueSource, named: Sequence[Collection[Found]], alike: Sequence[Found],
    refused: Collection[str],
) -> tuple[Found, ...]:  # fmt: skip
    """The candidates of the concept, as the module says: ``named`` are those found by each of its keys."""
    name = f"{source.label} ({source.qualifier})" if source.qualifier else source.label
    by_name = sorted(
        ((each, place) for place, some in enumerate(named) for each in some),
        key=lambda found: (not same_name(found[0].label, name), found[0].rank, found[1]),
    )
    fit = {
        each.id: each
        for each in [*(each for each, _ in by_name), *alike]
        if not each.ambiguous
        and (system != "esco" or each.kind == "skill")
        and target_iri(system, each.id) not in refused
    }
    return tuple(fit.values())[:MOST_CANDIDATES]
