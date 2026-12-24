"""The requests of N1's decomposition (plan M3b E2): the statements that go into one question, and its text.

A batch holds ``STATEMENTS_PER_REQUEST`` statements at most, and of long ones fewer: an answer quotes them,
so together they come to no more than a quarter of its cap; one longer than that is asked alone. One the
model's window does not hold beside the rest of the question and the answer's cap is asked not at all - the
provider would refuse the request, and with it the run, at every start."""

from collections.abc import Sequence
from typing import Final

from app.db.decompositions import DueStatement
from app.llm.budget import count_tokens
from app.llm.client import context_tokens
from app.llm.settings import LLMSettings
from app.pipeline.n1_lists import Choices
from app.pipeline.prefix import prefix_budget
from app.pipeline.prompts import n1

STATEMENTS_PER_REQUEST = 25  # V9: room for the answers under the output cap
_SHARE_OF_CAP: Final = 4  # the rest of an answer: its form's names, its codes, the model's reasoning
_BESIDE: Final = 20  # tokens a statement's lines hold beside its wording, kind and titles, at most


def batches_of(
    due: Sequence[DueStatement], choices: Choices, llm: LLMSettings
) -> tuple[list[Sequence[DueStatement]], list[DueStatement]]:
    """The statements of each request, in the document's order, and those too long for any."""
    cap = llm.llm_max_output_tokens
    room = prefix_budget(context_tokens(llm), cap) - count_tokens(question_of([], choices)[1])
    share = min(room, cap // _SHARE_OF_CAP)
    batches: list[list[DueStatement]] = []
    too_long = []
    left = 0
    for statement in due:
        said = "\n".join((statement.verbatim, statement.kind, *statement.path))
        tokens = count_tokens(said) + _BESIDE
        if tokens > room:
            too_long.append(statement)
            continue
        if not batches or tokens > left or len(batches[-1]) == STATEMENTS_PER_REQUEST:
            batches.append([])
            left = share
        batches[-1].append(statement)
        left -= tokens
    return list(batches), too_long


def question_of(batch: Sequence[DueStatement], choices: Choices) -> tuple[list[n1.AskedStatement], str]:
    """The batch's statements under their keys in the question, and the question's text."""
    asked = [
        n1.AskedStatement(
            f"a{number}", due.statement_id, due.text_hash, due.verbatim, due.kind, " / ".join(due.path)
        )
        for number, due in enumerate(batch, 1)
    ]
    return asked, n1.decompose_task(asked, choices.operators, choices.dimensions)
