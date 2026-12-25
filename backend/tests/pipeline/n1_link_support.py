"""What the tests of N1's choice of concepts (app/pipeline/n1_link.py) share: a document with texts to link,
its job, and a model that chooses by what its question lists."""

import re
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.concept_links import Holder
from app.db.decompositions import NewDecomposition, replace_decompositions
from app.db.documents import Document
from app.db.interpretations import LinkRow, interpretation_of
from app.db.nodes import write_subtree
from app.db.runs import RunStart, start_run
from app.db.source_queries import SERVICE
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, account_lane, complete, enqueue
from app.pipeline.interpretation import LINK_KIND, interpretation_key
from app.pipeline.n1_link import link_document
from tests.db.concept_rows import OP
from tests.db.test_nodes import node, statement
from tests.pipeline.n1_support import answered, claimed
from tests.pipeline.test_run import CV, a_document, rows
from tests.pipeline.test_x3_frame import prompt_of

_ENTRY = re.compile(r"^(e\d+) \| (.*?) \| (.*)\nText: (.*)\nKandidaten:(.*(?:\n  \d+: .*)*)", re.M)


MEASURE = OP + "messen"
# the texts of a run by what became of them
NONE = dict.fromkeys(
    ("known", "linked", "none", "rejected", "cut", "unformed", "unanswered", "held", "too_long", "nameless"),
    0,
)


REJECTED = {"review_status_iri": CV + "rev_rejected"}


@pytest.fixture
def sync(setup: Any, database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True) as opened:
        yield opened


async def a_plan_of(
    connection: psycopg.AsyncConnection,
    *objects: str,
    titles: Sequence[str] = (),
    content: Sequence[str] = (),
    operator: str | None = None,
    addressee: str = "addr_learner",
    token_limit: int | None = None,
) -> Document:
    """A document under the title "Elektrik": a learning outcome "messen <object>." decomposed for each of
    ``objects``, statements of ``content``, and units of these ``titles``."""
    document = await a_document(connection, token_limit=token_limit)
    said = [statement(f"messen {each}.", addressees=(CV + addressee,)) for each in objects]
    said += [statement(each, kind=CV + "kind_content") for each in content]
    units = tuple(node("fn_unit", original_title=title) for title in titles)
    top = node(original_title="Elektrik", statements=tuple(said), children=units)
    await write_subtree(connection, document.id, top)
    run = await start_run(connection, RunStart(document.id, None, None, "N1", None, None, None, None))
    for each in objects:
        [(target, text_hash)] = await rows(
            connection, "SELECT id, text_hash FROM statement WHERE document_id = %s AND verbatim = %s",
            document.id, f"messen {each}.",
        )  # fmt: skip
        made = NewDecomposition("messen", each, operator_iri=operator)
        assert await replace_decompositions(connection, document.id, run, target, text_hash, [made]) == 1
    await connection.execute("DELETE FROM extraction_run")  # so that the runs are the choice's alone
    return document


async def link_job(connection: psycopg.AsyncConnection, document: Any) -> Job:
    """The job that links the document, running."""
    await enqueue(
        connection, LINK_KIND, account_lane(document.owner_id), {"document_id": str(document.id)},
        unique_key=interpretation_key(document.id, LINK_KIND),
    )  # fmt: skip
    return await claimed(connection, LINK_KIND)


async def linked(connection: Any, document: Any, context: Any) -> str:
    """How a start of the job ended; the job done with, for the next."""
    job = await link_job(connection, document)
    try:
        await link_document(context, job)
    except PermanentError as ended:
        return ended.code
    finally:
        await complete(connection, job, None)
    return "done"


@dataclass(frozen=True)
class Asked:
    key: str
    kinds: str
    context: str
    text: str
    candidates: tuple[str, ...]  # as the question shows them, from number 1


def asked_in(messages: list[ModelMessage]) -> list[Asked]:
    return [
        Asked(key, kinds, context, text, tuple(re.findall(r"^  \d+: (.*)$", listed, re.M)))
        for key, kinds, context, text, listed in _ENTRY.findall(prompt_of(messages))
    ]


def choice(entry: Asked, **said: Any) -> dict[str, Any]:
    return {
        "itemId": entry.key, "mentionText": entry.text, "candidate": None, "newLabel": None,
        "granularity": None, "broader": None,
    } | said  # fmt: skip


def new_label(entry: Asked) -> dict[str, Any]:
    """The text as a label of its own."""
    return choice(entry, newLabel=entry.text, granularity="concept")


def first_candidate(entry: Asked) -> dict[str, Any]:
    return choice(entry, candidate=1) if entry.candidates else new_label(entry)


class Chooser:
    """Answers each entry with ``choose``: a choice, several, or none - left out. ``asked`` are the entries of
    each request."""

    def __init__(self, choose: Callable[[Asked], Any] = new_label) -> None:
        self.choose = choose
        self.asked: list[list[Asked]] = []
        self.prompts: list[str] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        entries = asked_in(messages)
        self.asked.append(entries)
        self.prompts.append(prompt_of(messages))
        choices: list[Any] = []
        for entry in entries:
            said = self.choose(entry)
            choices += said if isinstance(said, list) else [] if said is None else [said]
        return answered({"choices": choices}, info)

    @property
    def texts(self) -> list[list[str]]:
        return [[entry.text for entry in request] for request in self.asked]


async def links_of(
    connection: psycopg.AsyncConnection, document: Any, relation: str = "mentions"
) -> list[LinkRow]:
    """All links of the document of the relation."""
    found = await interpretation_of(connection, document.id, SERVICE)
    every = [*found.links, *(link for each in found.decompositions for link in each.links)]
    return [link for link in every if link.relation == relation]


async def labels_linked(connection: psycopg.AsyncConnection, document: Any) -> dict[str, list[str]]:
    """The labels of the contents linked, by the text that names each, sorted."""
    said = await rows(
        connection,
        "SELECT coalesce(n.original_title, s.verbatim, d.object_text), c.pref_label"
        " FROM concept_link l JOIN concept c ON c.id = l.concept_id LEFT JOIN node n ON n.id = l.node_id"
        " LEFT JOIN statement s ON s.id = l.statement_id"
        " LEFT JOIN decomposition d ON d.id = l.decomposition_id"
        " WHERE l.document_id = %s AND l.relation = 'mentions' ORDER BY 1, 2",
        document.id,
    )
    found: dict[str, list[str]] = {}
    for text, label in said:
        found.setdefault(text, []).append(label)
    return found


async def holder_of(connection: psycopg.AsyncConnection, document: Any, object_text: str) -> Holder:
    [(found,)] = await rows(
        connection, "SELECT id FROM decomposition WHERE document_id = %s AND object_text = %s",
        document.id, object_text,
    )  # fmt: skip
    return Holder("decomposition", found)


async def concepts_of(connection: psycopg.AsyncConnection, document_id: UUID) -> list[str]:
    """The labels the document proposes."""
    found = await rows(
        connection, "SELECT pref_label FROM concept WHERE home_document_id = %s ORDER BY 1", document_id
    )
    return [label for (label,) in found]


def meanwhile(model: Chooser, change: Callable[[], Awaitable[Any]]) -> Any:
    """``model``, with ``change`` done before its first answer."""

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not model.asked:
            await change()
        return model(messages, info)

    return answer
