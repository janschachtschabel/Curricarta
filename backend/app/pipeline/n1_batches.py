"""The requests of N1 (plan M3b): how items are packed into them (``packed``), and those of the decomposition
(E2; the choice of concepts has n1_link_batches.py) - the statements that go into one question, and its text.

A batch holds ``STATEMENTS_PER_REQUEST`` statements at most, and of long ones fewer: an answer quotes them,
so together they come to no more than a quarter of its cap; one longer than that is asked alone. One the
model's window does not hold beside the rest of the question and the answer's cap is not asked: the provider
would refuse the request, and with it the run, at every start."""

from collections.abc import Iterable, Sequence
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


def room_beside(task: str, llm: LLMSettings) -> int:
    """The tokens the model's window leaves for the items of a question whose text without any is ``task``."""
    return prefix_budget(context_tokens(llm), llm.llm_max_output_tokens) - count_tokens(task)


def packed[T](
    items: Iterable[tuple[T, str]], room: int, llm: LLMSettings, most: int
) -> tuple[list[Sequence[T]], int]:
    """The items of each request, in their order, each given with what a question says of it, and how many are
    too long for any. A request holds ``most`` items, and of long ones fewer, as the module says."""
    share = min(room, llm.llm_max_output_tokens // _SHARE_OF_CAP)
    batches: list[list[T]] = []
    too_long = 0
    left = 0
    for item, said in items:
        tokens = count_tokens(said) + _BESIDE
        if tokens > room:
            too_long += 1
            continue
        if not batches or tokens > left or len(batches[-1]) == most:
            batches.append([])
            left = share
        batches[-1].append(item)
        left -= tokens
    return list(batches), too_long


def batches_of(
    due: Sequence[DueStatement], choices: Choices, llm: LLMSettings
) -> tuple[list[Sequence[DueStatement]], int]:
    """The statements of each request, in the document's order, and how many are too long for any."""
    said = ((each, "\n".join((each.verbatim, each.kind, *each.path))) for each in due)
    return packed(said, room_beside(question_of([], choices)[1], llm), llm, STATEMENTS_PER_REQUEST)


def question_of(batch: Sequence[DueStatement], choices: Choices) -> tuple[list[n1.AskedStatement], str]:
    """The batch's statements under their keys in the question, and the question's text."""
    asked = [
        n1.AskedStatement(
            f"a{number}", due.statement_id, due.text_hash, due.verbatim, due.kind, " / ".join(due.path)
        )
        for number, due in enumerate(batch, 1)
    ]
    return asked, n1.decompose_task(asked, choices.operators, choices.dimensions)
