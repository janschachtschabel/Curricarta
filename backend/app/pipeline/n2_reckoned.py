"""What align.choose is expected to ask and to be charged (plan M3c C4), reckoned as N1's requests are
(app/pipeline/n1_reckoned.py): the cases due, batched, offered candidates and worded as the job does it.
Before its first request the job is held against it (``watch_requests``), and the command prints it:

    docker compose -f deploy/docker-compose.yml exec -T worker python -m app.pipeline.n2_reckoned <account>

``account`` is the one that is to start the job, as the job is charged to it. Nothing is asked and nothing
written; read is one snapshot. JSON on stdout, numbers alone: ``left_needed`` is what the account must have
left for the job to begin, ``tokens_left`` what it has (null without a limit), ``job_ends_as`` the code the
job ends with as things stand, whatever the numbers. Exit code 1 for an account that is not there, 2 for a
call amiss.

Beside what is counted: an answer cut or out of form is asked in halves (``one_always_cut_adds``), and a case
an answer leaves out is asked once more. Introductions of Wikipedia's articles loaded after the reckoning go
with each candidate that has one, which makes it too low: then reckon anew.
"""

import asyncio
import json
import logging
import sys
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import psycopg
from pydantic import SecretStr
from pydantic_ai.models import Model

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.accounts import get_account
from app.db.alignment_open import OpenCase, open_cases, was_answered
from app.db.decompose_notes import Asker
from app.db.snapshot import snapshot
from app.jobs.outcome import PermanentError
from app.llm.client import build_model, cost_weights
from app.llm.settings import LLMSettings
from app.pipeline.n1_estimate import sums
from app.pipeline.n1_reckoned import Connect, Reckoned
from app.pipeline.n1_requests import asker_for
from app.pipeline.n2_batches import CHOSEN_IN, PURPOSE, batches_of, offers_of, question_of, startable
from app.pipeline.prompts import n2
from app.pipeline.reckoned import Request, request_of, stage_agent
from app.usage.ledger import usage_of

log = logging.getLogger("app.pipeline.n2_reckoned")  # also when run as __main__
_NEVER_SENT = "reckoning-only"

# Assumptions, none of them measured yet: the pilot (plan M3c K2) puts measured values here
EXPECTED_ANSWER_TOKENS_PER_ENTRY: Final = 60
EXPECTED_REASONING_TOKENS: Final = 800  # beside them, a request
ASSUMPTIONS: Final[Mapping[str, int]] = {
    "answer_tokens_per_entry": EXPECTED_ANSWER_TOKENS_PER_ENTRY,
    "reasoning_tokens_per_request": EXPECTED_REASONING_TOKENS,
}


def choice_answer(entries: int) -> int:
    return entries * EXPECTED_ANSWER_TOKENS_PER_ENTRY + EXPECTED_REASONING_TOKENS


async def choice_requests(
    connect: Connect,
    batches: Sequence[Sequence[OpenCase]],
    asker: Asker,
    llm: LLMSettings,
    model: Model,
    ontology_dir: Path,
) -> Reckoned:
    """The requests align.choose asks for these batches, with the candidates the search finds now; no
    connection is held while they are counted."""
    stage = stage_agent(model, ontology_dir, n2)
    requests: list[Request] = []
    entries: list[int] = []
    for batch in batches:
        async with connect() as connection:
            offered = (await offers_of(connection, asker, batch)).offered
        if offered:
            _, task = await asyncio.to_thread(question_of, offered, llm)
            requests.append(await asyncio.to_thread(request_of, PURPOSE, task, stage))
            entries.append(len(offered))
    return Reckoned(requests, entries, choice_answer)


async def choice_estimate(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    account_id: UUID,
    model: Model,
) -> dict[str, Any]:
    """The estimate as the command prints it, read through ``connection`` alone, which may be a snapshot that
    refuses writes."""
    asker, weights = asker_for(llm, n2.PROMPT_VERSION), cost_weights(llm)
    cases = [case for system in CHOSEN_IN for case in await open_cases(connection, system, asker)]
    batches, too_long = await asyncio.to_thread(batches_of, cases, llm)
    reckoned = await choice_requests(
        lambda: nullcontext(connection), batches, asker, llm, model, settings.ontology_dir
    )
    return {
        "left_needed": reckoned.expected(weights) + reckoned.room(weights),
        "tokens_left": (await usage_of(connection, account_id)).tokens_left,
        "account_id": str(account_id),
        "job_ends_as": await _ends_as(connection, settings, asker, all_too_long=0 < too_long == len(cases)),
        "cases": len(cases),
        "too_long": too_long,
        "no_candidate": len(cases) - too_long - sum(reckoned.items),
        "weights": {"cached_input": str(weights.cached_input), "output": str(weights.output)},
        "assumptions": dict(ASSUMPTIONS),
    } | await sums(reckoned, weights)


async def _ends_as(
    connection: psycopg.AsyncConnection, settings: Settings, asker: Asker, *, all_too_long: bool
) -> str | None:
    try:
        await startable(connection, settings)
    except PermanentError as refused:
        return refused.code
    # as the job tells a window set too small (app/pipeline/n2_choose.py)
    return "prefix_too_long" if all_too_long and not await was_answered(connection, asker) else None


async def _estimated(settings: Settings, llm: LLMSettings, account_id: UUID) -> dict[str, Any] | None:
    # the worker's model, built as the worker builds it; a key it never sends stands in for its own
    model = build_model(llm.model_copy(update={"openai_api_key": SecretStr(_NEVER_SENT)}))
    try:
        async with snapshot(settings.database_url.get_secret_value()) as connection:
            if await get_account(connection, account_id) is None:
                return None
            return await choice_estimate(connection, settings, llm, account_id, model)
    finally:
        await model.client.close()


def main(argv: Sequence[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        account_id = UUID(args[0]) if len(args) == 1 else None
    except ValueError:
        account_id = None
    if account_id is None:
        log.error("usage: python -m app.pipeline.n2_reckoned <account id>")
        return 2
    made = asyncio.run(
        _estimated(settings, LLMSettings(), account_id), loop_factory=asyncio.SelectorEventLoop
    )
    if made is None:
        log.error("no account %s", account_id)
        return 1
    sys.stdout.buffer.write((json.dumps(made, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
