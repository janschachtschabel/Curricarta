"""The links to contents interpret.link makes (app/pipeline/n1_link_write.py): by a text's label
(``by_label``), and as the model chose (``chosen_link``)."""

from decimal import Decimal
from typing import Final
from uuid import UUID

from app.db.anchors import CV
from app.db.candidates import Candidate
from app.db.concept_links import NewLink
from app.db.decompositions import MODEL
from app.db.link_choice import RULE
from app.db.link_work import Unlinked
from app.domain.interpretation import link_confidence
from app.domain.wording import folded
from app.pipeline.n1_link_read import Choice

LABEL_RULE: Final = "n1.label"


def by_label(said: Unlinked, concept: UUID, run_id: UUID) -> NewLink:
    return NewLink(
        said.holder, "mentions", concept, said.text_hash, origin=RULE, rule_id=LABEL_RULE,
        method=CV + "meth_lookup", mention_text=said.text, run_id=run_id,
        confidence=link_confidence(1, 2),  # as sure as the search is of any
    )  # fmt: skip


def chosen_link(said: Unlinked, choice: Choice, concept: UUID, run_id: UUID) -> NewLink:
    # another text of the entry may differ in its article or its case: then all of it
    mention = choice.mention if folded(choice.mention) in folded(said.text) else said.text
    return NewLink(
        said.holder, "mentions", concept, said.text_hash, origin=MODEL, method=CV + "meth_llmChoice",
        mention_text=mention, confidence=_confidence(choice.candidate), candidate_rank=choice.rank,
        run_id=run_id,
    )  # fmt: skip


def _confidence(candidate: Candidate | None) -> Decimal:
    if candidate is None:
        return link_confidence(None, 0)
    ranks = list(candidate.ranks.values())
    return link_confidence(min(ranks), ranks.count(min(ranks)))
