"""The requests of N2's choice (plan M3c C4): the cases that go into one question (``batches_of``), what is
offered for each (``offers_of``), and the question's text (``question_of``).

Wikidata's cases and ESCO's are asked apart: a relation is chosen for the second alone. The GND's are not
asked: its record follows the item chosen here, by rule, at the next align.run (app/pipeline/alignment.py).

Never a candidate is an entry a person rejected, nor one that is nothing a concept can be: a page of homonyms
of Wikipedia, or an entry of ESCO that is no skill. Of what is left the first ``MOST_CANDIDATES`` are offered,
in this order: an entry named as the concept is, its qualifier with it; then those found by a name of the
concept, the best of each name in turn - its label's first, then its alternatives' - as the search ranks them
(app/db/authority_search.py); and for ESCO, behind them, those alike by words, the best fitting first.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final

import psycopg

from app.core.settings import Settings
from app.db.alignment_open import OpenCase, open_cases
from app.db.authority import active_release
from app.db.authority_search import Found, skills_like, titled
from app.db.decompose_notes import Asker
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
    """The cases of each request, all of one system, in their order, and how many are too long for any."""
    batches: list[Sequence[OpenCase]] = []
    too_long = 0
    for system in CHOSEN_IN:
        said = ((case, _said(case)) for case in cases if case.system == system)
        some, more = packed(said, room_beside(choice_task(system, []), llm), llm, CASES_PER_REQUEST)
        batches += some
        too_long += more
    return batches, too_long


async def offers_of(connection: psycopg.AsyncConnection, asker: Asker, batch: Sequence[OpenCase]) -> Offers:
    """The cases of ``batch`` as they are now, each with its candidates in the active release."""
    system = batch[0].system
    still = await open_cases(connection, system, asker, [case.source.id for case in batch])
    candidates = await _candidates(connection, system, still)
    offered = [Offered(case, some) for case, some in zip(still, candidates, strict=True) if some]
    return Offers(offered, len(batch) - len(still), len(still) - len(offered))


def question_of(batch: Sequence[Offered], llm: LLMSettings) -> tuple[list[ChoiceItem], str]:
    """The batch's cases under their keys in the question, and its text: with as many candidates of each as
    the model's window holds, but one at least."""
    room, most = room_beside("", llm), MOST_CANDIDATES
    while True:
        items = [
            _item(f"e{number}", each.case, each.candidates[:most]) for number, each in enumerate(batch, 1)
        ]
        task = choice_task(batch[0].case.system, items)
        if most == 1 or count_tokens(task) <= room:
            return items, task
        most //= 2


def _said(case: OpenCase) -> str:
    source = case.source
    names = (source.label, source.qualifier, *source.alternatives)
    return "\n".join((*names, case.broader or "", case.definition or ""))


def _item(key: str, case: OpenCase, candidates: tuple[Found, ...]) -> ChoiceItem:
    source = case.source
    return ChoiceItem(
        key, source.label, source.qualifier, source.alternatives, case.broader, case.definition, candidates
    )


async def _candidates(
    connection: psycopg.AsyncConnection, system: System, cases: Sequence[OpenCase]
) -> list[tuple[Found, ...]]:
    keys = [keys_of(case.source) for case in cases]
    found = await titled(connection, system, {key for some in keys for key in some})
    alike: Sequence[Sequence[Found]] = [()] * len(cases)
    if system == "esco":
        most = MOST_CANDIDATES + max((len(case.refused) for case in cases), default=0)
        alike = await skills_like(connection, [case.source.label for case in cases], limit=most)
    return [
        _picked(case, [found[key] for key in some], like)
        for case, some, like in zip(cases, keys, alike, strict=True)
    ]


def _picked(case: OpenCase, named: Sequence[Collection[Found]], alike: Sequence[Found]) -> tuple[Found, ...]:
    """The candidates of the case, as the module says: ``named`` are those found by each of its keys."""
    source = case.source
    name = f"{source.label} ({source.qualifier})" if source.qualifier else source.label
    by_name = sorted(
        ((each, place) for place, some in enumerate(named) for each in some),
        key=lambda found: (not same_name(found[0].label, name), found[0].rank, found[1]),
    )
    fit = {
        each.id: each
        for each in [*(each for each, _ in by_name), *alike]
        if not each.ambiguous
        and (case.system != "esco" or each.kind == "skill")
        and target_iri(case.system, each.id) not in case.refused
    }
    return tuple(fit.values())[:MOST_CANDIDATES]
