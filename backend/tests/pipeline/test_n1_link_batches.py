"""The requests of N1's choice of concepts (app/pipeline/n1_link_batches.py; plan M3b E5): one entry a text,
ten to a request, and as many candidates as the model's window holds."""

from uuid import UUID

import pytest

from app.db.candidates import Candidate
from app.db.concept_links import Holder, HolderKind
from app.db.link_work import Unlinked
from app.domain.wording import text_hash
from app.llm.budget import RESERVE_TOKENS, count_tokens
from app.llm.metering import MARGIN
from app.llm.settings import LLMSettings
from app.pipeline.n1_link_batches import LinkEntry, batches_of, entries_of, question_of
from app.pipeline.prompts.n1_link import link_task
from tests.llm.test_client import llm_settings


def said(number: int, text: str, kind: HolderKind = "decomposition") -> Unlinked:
    return Unlinked(Holder(kind, UUID(int=number)), text, text_hash(text), ("Elektrik", "Strom"))


def window_of(tokens: int) -> LLMSettings:
    """A model whose window holds a question of ``tokens``, and no more than a few beside."""
    cap = llm_settings().llm_max_output_tokens
    return llm_settings(llm_context_tokens=int(tokens * MARGIN) + 2 + RESERVE_TOKENS + cap)


def test_texts_of_one_label_are_one_entry_and_signs_alone_are_none() -> None:
    entries, nameless = entries_of(
        [said(1, "die Stromstärke"), said(2, "\N{EN DASH}"), said(3, "Licht"), said(4, "STROMSTÄRKE", "node")]
    )

    assert nameless == 1
    assert [(entry.text, len(entry.said_by), entry.context) for entry in entries] == [
        ("die Stromstärke", 2, "Elektrik / Strom"), ("Licht", 1, "Elektrik / Strom"),
    ]  # fmt: skip
    # what a run notes it by goes by the label alone, and does not tell it
    assert entries[0].hash == entries_of([said(9, "Stromstärke")])[0][0].hash != entries[1].hash


def test_ten_entries_go_into_a_request_and_a_text_past_the_window_into_none() -> None:
    entries, _ = entries_of([said(number, f"Strom {number}") for number in range(1, 24)])
    batches, too_long = batches_of(entries, llm_settings())
    assert ([len(batch) for batch in batches], too_long) == ([10, 10, 3], 0)

    long, _ = entries_of([said(1, "lang " * 2_000), said(2, "Licht")])
    batches, too_long = batches_of(long, window_of(count_tokens(link_task([])) + 1_000))
    assert ([[entry.text for entry in batch] for batch in batches], too_long) == ([["Licht"]], 1)


@pytest.mark.parametrize(("short_by", "shown"), [(0, 12), (10, 10), (800, 2), (100_000, 0)])
def test_an_entry_shows_the_first_of_its_candidates_as_many_as_the_window_holds(
    short_by: int, shown: int
) -> None:
    entry = LinkEntry("strom", (said(1, "Strom"),))
    offered = [
        Candidate(UUID(int=n), f"Strom {n} " + "lang " * 80, None, {"text": n}, 0.1) for n in range(12)
    ]
    whole = question_of([entry], [offered], llm_settings())[1]

    items, task = question_of([entry], [offered], window_of(max(count_tokens(whole) - short_by, 10)))

    assert items[0].candidates == tuple(offered[:shown])
    assert task == link_task(items)
