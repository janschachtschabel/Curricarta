"""What the tests of N2's choice (app/pipeline/n2_choose.py) share: an account that starts it, its job, cases
the rules left open, and a model that chooses by what its question lists. Every entry is invented."""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import psycopg
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import account_lane, complete, enqueue
from app.pipeline.alignment import ALIGN_KIND, ALIGNMENT_KEY, CHOOSE_KIND, align_concepts
from app.pipeline.n2_choose import choose_entries
from tests.db.concept_rows import add_concept
from tests.db.test_authority_search import entry, load
from tests.pipeline.n1_support import answered, claimed
from tests.pipeline.test_run import rows
from tests.pipeline.test_x3_frame import prompt_of
from tests.usage.test_admission import an_account

_ENTRY = re.compile(r"^(e\d+)\nBezeichnung: (.*)\n((?:\w+: .*\n)*)Kandidaten:\n((?:  \d+: .*\n)*)", re.M)
COUNTS = (
    "chosen", "none", "changed", "candidate_gone", "no_candidate", "too_long", "cut", "unformed",
    "unanswered",
)  # fmt: skip


@dataclass(frozen=True)
class Asked:
    key: str
    label: str
    beside: str  # its further lines
    candidates: tuple[str, ...]  # as the question shows them, from number 1


def asked_in(messages: list[ModelMessage]) -> list[Asked]:
    return [
        Asked(key, label, beside, tuple(re.findall(r"^  \d+: (.*)$", listed, re.M)))
        for key, label, beside, listed in _ENTRY.findall(prompt_of(messages))
    ]


def choice(asked: Asked, candidate: int | None = None, relation: str | None = None) -> dict[str, Any]:
    if candidate is not None and relation is None:
        relation = "closeMatch"
    return {"itemId": asked.key, "candidate": candidate, "relation": relation}


def first(asked: Asked) -> dict[str, Any]:
    return choice(asked, 1)


def none_fits(asked: Asked) -> dict[str, Any]:
    return choice(asked)


class Chooser:
    """Answers each entry with ``choose``: a choice, several, or none - left out. ``asked`` are the entries of
    each request."""

    def __init__(self, choose: Callable[[Asked], Any] = first) -> None:
        self.choose = choose
        self.asked: list[list[Asked]] = []
        self.prompts: list[str] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        entries = asked_in(messages)
        self.asked.append(entries)
        self.prompts.append(prompt_of(messages))
        choices: list[Any] = []
        for each in entries:
            said = self.choose(each)
            choices += said if isinstance(said, list) else [] if said is None else [said]
        return answered({"choices": choices}, info)

    @property
    def labels(self) -> list[list[str]]:
        return [[each.label for each in request] for request in self.asked]


async def ruled(db: psycopg.AsyncConnection, context: JobContext) -> None:
    """A run of the rules, which leaves the cases open; its job done with."""
    await enqueue(db, ALIGN_KIND, "rules", unique_key=ALIGNMENT_KEY)
    job = await claimed(db, ALIGN_KIND)
    await align_concepts(context, job)
    await complete(db, job, None)


async def homonyms(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context: JobContext, *labels: str
) -> list[uuid.UUID]:
    """A confirmed concept of each label, left open by the rules between two titles of its word: "Folge
    (Film)" and "Folge (Kunst)"; the items are numbered on from Q900000001, two a label, in this order."""
    concepts = [add_concept(sync, None, label) for label in labels]
    titles = [f"{label} ({of})" for label in labels for of in ("Film", "Kunst")]
    await load(
        db, "wikidata", *(entry(f"Q9{number:08}", title) for number, title in enumerate(titles, start=1))
    )
    await ruled(db, context)
    return concepts


async def chosen(
    db: psycopg.AsyncConnection, context: JobContext, account: uuid.UUID | None = None, *,
    payload: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """How a start of the choice ended, and the result of its run, {} where it left none; its job is done
    with."""
    lane = account_lane(account or await an_account(db, None))
    await enqueue(db, CHOOSE_KIND, lane, payload or {}, unique_key=ALIGNMENT_KEY)
    job = await claimed(db, CHOOSE_KIND)
    ended = "done"
    try:
        await choose_entries(context, job)
    except PermanentError as error:
        ended = error.code
    finally:
        await complete(db, job, None)
    found = await rows(db, "SELECT result FROM alignment_run WHERE job_id = %s", job.id)
    return ended, found[0][0] if found else {}


def counted(result: dict[str, Any]) -> dict[str, int]:
    """The counts of a run's result that are not 0."""
    assert set(result["counts"]) == set(COUNTS)
    return {kind: count for kind, count in result["counts"].items() if count}


async def noted(db: psycopg.AsyncConnection, concept: uuid.UUID) -> tuple[Any, ...]:
    """The outcome of the concept's look-up in Wikidata, and by which question it was asked."""
    [found] = await rows(
        db,
        "SELECT outcome, asked_model, asked_prompt FROM alignment_lookup"
        " WHERE source_id = %s AND system = 'wikidata'",
        concept,
    )
    return found
