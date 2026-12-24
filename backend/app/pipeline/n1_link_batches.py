"""The requests of N1's choice of concepts (plan M3b E5): the texts to link, each asked once for all that says
it (``entries_of``), those that go into one question (``batches_of``), the candidates offered for them
(``candidates_of``), and its text (``question_of``).

Texts are one entry where their label's key is one (app/domain/concepts.py): "die Stromstärke" as an object
and "Stromstärke" as a title. The entry shows and is searched by the first of them in the document's order.
How many go into one request goes by the texts alone, as the candidates are looked up just before it is
asked - the batch before may have proposed some; where they would not fit the model's window, each entry
shows fewer.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg

from app.core.settings import Settings
from app.db.candidates import Candidate, Sought, candidates_for
from app.db.link_work import Unlinked
from app.domain.concepts import label_key
from app.embedding.base import EMBEDDERS
from app.llm.budget import count_tokens
from app.llm.settings import LLMSettings
from app.pipeline.n1_batches import packed, room_beside
from app.pipeline.prompts.n1_link import MOST_CANDIDATES, LinkItem, link_task

ENTRIES_PER_REQUEST: Final = 10  # V9


@dataclass(frozen=True)
class LinkEntry:
    """A text to link, by its label's key, and what says it, the first in the document first."""

    label_key: str
    said_by: tuple[Unlinked, ...]

    @property
    def text(self) -> str:
        return self.said_by[0].text

    @property
    def context(self) -> str:
        return " / ".join(self.said_by[0].path)

    @property
    def hash(self) -> str:
        """What a run notes the entry by (app/db/decompose_notes.py)."""
        return hashlib.sha256(self.label_key.encode()).hexdigest()


def entries_of(found: Sequence[Unlinked]) -> tuple[list[LinkEntry], int]:
    """The entries of what is unlinked, in its order, and how many texts are signs alone and name nothing."""
    said: dict[str, list[Unlinked]] = {}
    nameless = 0
    for each in found:
        try:
            said.setdefault(label_key(each.text), []).append(each)
        except ValueError:
            nameless += 1
    return [LinkEntry(key, tuple(by)) for key, by in said.items()], nameless


def batches_of(entries: Sequence[LinkEntry], llm: LLMSettings) -> tuple[list[Sequence[LinkEntry]], int]:
    """The entries of each request, in their order, and how many are too long for any."""
    said = ((entry, f"{entry.text}\n{entry.context}") for entry in entries)
    return packed(said, room_beside(link_task([]), llm), llm, ENTRIES_PER_REQUEST)


def versions_of(settings: Settings) -> dict[str, str]:
    """The version of each embedding model configured, by its name."""
    return {name: EMBEDDERS[name].version for name in settings.embedding_model_list}


async def candidates_of(
    connection: psycopg.AsyncConnection,
    entries: Sequence[LinkEntry],
    document_id: UUID,
    versions: Mapping[str, str],
) -> list[list[Candidate]]:
    """The candidates the search finds for each entry now; by its words alone without ``versions``."""
    return await candidates_for(
        connection,
        [Sought(entry.said_by[0].holder.id, entry.text) for entry in entries],
        document_id=document_id,
        versions=versions,
        variant="text_m2v_moz",  # a model without a version is left out
        limit=MOST_CANDIDATES,
    )


def question_of(
    batch: Sequence[LinkEntry], candidates: Sequence[Sequence[Candidate]], llm: LLMSettings
) -> tuple[list[LinkItem], str]:
    """The batch's entries under their keys in the question, each with the first of its ``candidates``, and
    the question's text: as many of them as the model's window holds, none where it holds the texts alone."""
    room = room_beside("", llm)
    most = MOST_CANDIDATES
    while True:
        items = [
            LinkItem(
                f"e{number}", entry.text, tuple(each.holder for each in entry.said_by),
                tuple(offered[:most]), entry.context,
            )
            for number, (entry, offered) in enumerate(zip(batch, candidates, strict=True), 1)
        ]  # fmt: skip
        task = link_task(items)
        if most == 0 or count_tokens(task) <= room:
            return items, task
        most //= 2
