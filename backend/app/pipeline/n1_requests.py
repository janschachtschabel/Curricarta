"""The requests of one run of N1 (plan M3b, E2 and E5), and what stops them: a budget spent, a provider's
error, the first of them kept, or a model that answers nothing (app/pipeline/in_vain.py). Once stopped, none
further begins; what is asking is answered and written, and the run ends by what stopped it (``end``)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic_ai.messages import UserContent

from app.db.decompose_notes import Asker
from app.llm.calls import StageAgent
from app.llm.metering import BudgetExhausted
from app.llm.settings import LLMSettings
from app.pipeline.asking import AnswerCut, Unanswered
from app.pipeline.in_vain import Failure, InVain
from app.pipeline.side_by_side import PROVIDER_ERRORS, fail_by_provider, first_of


def asker_for(llm: LLMSettings, prompt_version: str) -> Asker:
    """What a worker with these settings asks with; the notes of the runs before are read by it."""
    return Asker(llm.openai_model, prompt_version, llm.llm_max_output_tokens)


class Answering(Protocol):
    """What asks for a run, whoever is charged: ``Asking`` for one of a document."""

    async def answer(
        self, stage: StageAgent, purpose: str, prompt: str | Sequence[UserContent]
    ) -> dict[str, Any]: ...


@dataclass
class Requests[T]:
    asking: Answering
    purpose: str  # as the ledger books them
    spent: BudgetExhausted | None = None
    broken: Exception | None = None  # the first error of the provider, or what kept the run from asking
    in_vain: InVain[T] = field(default_factory=InVain)

    @property
    def stopped(self) -> bool:
        return self.spent is not None or self.broken is not None or self.in_vain.failed is not None

    async def answer(self, stage: StageAgent, task: str) -> dict[str, Any] | Failure | None:
        """The answer to ``task``; how it failed where asking for less may help; None where the budget or the
        provider ended it, or the run is stopped, and nothing is asked."""
        if self.stopped:
            return None
        try:
            return await self.asking.answer(stage, self.purpose, task)
        except BudgetExhausted as spent:
            self.spent = spent
        except PROVIDER_ERRORS as error:
            self.broken = first_of(self.broken, error)
        except AnswerCut:
            return "cut"
        except Unanswered:
            return "unformed"
        return None

    @property
    def to_settle(self) -> bool:
        """Whether items that failed alone wait for whose fault it is. Not after a provider's error: one going
        down answers out of form first, and the job's attempts would hold back some more each."""
        return bool(self.in_vain.waiting) and self.in_vain.failed is None and self.broken is None

    def end(self) -> None:
        """Raise what stopped the requests, where something did."""
        if self.spent is not None:
            raise self.spent
        if self.broken is not None:
            fail_by_provider(self.broken)
        if self.in_vain.failed is not None:
            raise self.in_vain.failed
