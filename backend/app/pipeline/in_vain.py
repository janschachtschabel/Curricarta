"""Whose fault it is where a request gets no answer (plan M3b, N1): that of the item asked about, or the
model's. A batch whose answer is cut at the output cap, or never takes the form, is asked in halves down to
the one item it fails on (``ask_in_halves``); ``InVain`` keeps those that failed alone.

They wait until an answer in form comes, from whatever batch: the model answers then, so the fault is their
own, and the caller notes them, lest they are paid for at every start. ``MOST_IN_A_ROW`` with no answer
between them are the model's fault: the run asks no more and fails, with none of them noted. What still waits
when all batches are through is the items' own where the run had an answer at all, or a run before had."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from app.pipeline.asking import AnswerCut, Unanswered

MOST_IN_A_ROW: Final = 25
Failure = Literal["cut", "unformed"]


@dataclass
class InVain[T]:
    waiting: list[tuple[Failure, T]] = field(default_factory=list)
    failed: Unanswered | None = None  # once set, nothing further is asked

    def alone(self, failure: Failure, item: T) -> None:
        """``item`` was asked about alone, and ``failure`` befell it."""
        self.waiting.append((failure, item))
        if len(self.waiting) >= MOST_IN_A_ROW:
            self._fail()

    def answer(self) -> list[tuple[Failure, T]]:
        """An answer in form came: what waited, to be noted; nothing once the run has failed."""
        if self.failed is not None:
            return []
        held, self.waiting = self.waiting, []
        return held

    def end(self, *, answered: bool) -> list[tuple[Failure, T]]:
        """Nothing is asked any more: what waited, to be noted, where the model has ``answered`` in form, in
        this run or one before; else none, and ``failed`` is set where something waited."""
        if self.waiting and not answered:
            self._fail()
        return self.answer()

    def _fail(self) -> None:
        if self.failed is None:
            cut = self.waiting[-1][0] == "cut"
            self.failed = (AnswerCut if cut else Unanswered)(
                f"{len(self.waiting)} requests in a row, each for one item, had no answer in form"
            )


async def ask_in_halves[T](
    batch: Sequence[T], ask: Callable[[Sequence[T]], Awaitable[Failure | None]], in_vain: InVain[T],
    still: Callable[[Sequence[T]], Awaitable[Sequence[T]]] | None = None,
) -> None:  # fmt: skip
    """``ask`` for the batch, and where that fails for its halves, one after the other; ``ask`` returns how
    it failed, None where it did not or asks no more. ``still`` says which of a half are to be asked yet, if
    some may be settled meanwhile."""
    if (failure := await ask(batch)) is None:
        return
    if len(batch) == 1:
        in_vain.alone(failure, batch[0])
        return
    half = len(batch) // 2
    for part in (batch[:half], batch[half:]):
        if left := part if still is None else await still(part):
            await ask_in_halves(left, ask, in_vain, still)
