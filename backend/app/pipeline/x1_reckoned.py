"""X1 of a document as it will ask, counted before it does: for the estimate of a stored document
(app/pipeline/estimate.py) and of one not made yet (app/pipeline/reckon_ahead.py)."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass

import psycopg
from pydantic import SecretStr
from pydantic_ai.messages import UserContent
from pydantic_ai.models import Model

from app.conversion.base import Block
from app.core.ids import new_id
from app.db.documents import Document
from app.domain.lexicon import ActiveCue, active_cues
from app.llm.client import build_model
from app.llm.settings import LLMSettings
from app.pipeline.ground import Ground
from app.pipeline.skeleton import Skeleton, build_skeleton
from app.pipeline.toc import Contents
from app.pipeline.x1_question import outline_questions, profile_question
from app.pipeline.x2_segments import SegmentNode, depth_of, segments
from app.vocab.lookup import concept_texts

_NEVER_SENT = "reckoning-only"
type Prompts = list[tuple[str, str | list[UserContent]]]  # each with the purpose the ledger books it by


@dataclass(frozen=True)
class X1Reads:
    """What X1 reads of the document before it asks (app/pipeline/x1_stage.py)."""

    cues: list[ActiveCue]  # those active before its type is known
    contents: Contents
    skeleton: Skeleton  # by the type the editors set, where they set one: the outline is asked of it


def x1_reads(blocks: Sequence[Block], ground: Ground, document_type: str | None) -> X1Reads:
    """CPU work: the skeleton of the blocks (all of a conversion's, in order)."""
    found = active_cues(ground.cues, ground.regions, None, None, wider_regions=ground.wider)
    skeleton = build_skeleton(blocks, found, ground.node_types)
    contents = skeleton.contents
    if document_type is not None:
        typed = active_cues(ground.cues, ground.regions, document_type, None, wider_regions=ground.wider)
        skeleton = build_skeleton(blocks, typed, ground.node_types)
    return X1Reads(found, contents, skeleton)


async def x1_prompts(
    connection: psycopg.AsyncConnection,
    document: Document,
    blocks: Sequence[Block],
    printed: Sequence[str | None],
    reads: X1Reads,
) -> Prompts:
    """X1's questions, each with its purpose. Of ``document`` the sector and the regions are read alone, so
    it may be one that is not stored (app/pipeline/reckon_ahead.py)."""
    profile = await profile_question(connection, document, blocks, printed, reads.contents, reads.cues)
    outline = await outline_questions(connection, document, reads.skeleton, blocks, [])
    return [("x1.profile", profile.prompt), *(("x1.outline", prompt) for prompt in outline.prompts)]


async def guessed_units(
    connection: psycopg.AsyncConnection, blocks: Sequence[Block], skeleton: Skeleton
) -> int:
    """X4's units of the skeleton cut as X2 cuts a tree: each heading a node, of its type's depth
    (X1 has given none a function yet)."""
    types = sorted({heading.node_type for heading in skeleton.headings if heading.node_type})
    texts = await concept_texts(connection, types)
    ids = {heading.key: new_id() for heading in skeleton.headings}
    nodes = [
        SegmentNode(
            ids[heading.key],
            None if heading.parent is None else ids[heading.parent],
            heading.position,
            depth_of(texts[heading.node_type].depth if heading.node_type in texts else None, ""),
            heading.title,
        )
        for heading in skeleton.headings
    ]
    return sum(package.job == "statements" for package in segments(blocks, nodes))


@asynccontextmanager
async def counting_model(llm: LLMSettings) -> AsyncIterator[Model]:
    """The worker's model, built as the worker builds it, to count by: a key it never sends stands in for its
    own."""
    model = build_model(llm.model_copy(update={"openai_api_key": SecretStr(_NEVER_SENT)}))
    try:
        yield model
    finally:
        await model.client.close()
