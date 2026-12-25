"""What became of a confirmed concept in a system, as the report on the alignments counts it and its sample is
drawn (app/quality/alignment_report.py, app/quality/alignment_draw.py)."""

from collections.abc import Collection
from typing import Final, LiteralString

from app.db.alignment_source import SOURCES
from app.db.alignments import AlignmentRow
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED

STATES: Final = ("linked", "open", "without", "not_looked_up")
BATCH: Final = 100  # concepts a query

# Those of the classes given, each once
CONCEPTS: Final[LiteralString] = f"""
SELECT id, concept_class FROM {SOURCES} c
WHERE home_document_id IS NULL AND merged_into_id IS NULL AND concept_class = ANY(%s) ORDER BY id
"""  # noqa: S608 - fixed parts


def state_of(rows: Collection[AlignmentRow], outcome: str | None) -> str:
    """A concept's in a system, by its alignments there and what its last look-up came to. What a rule linked
    and the editors rejected is a case left open, as one it found several entries for."""
    statuses = {row.review_status for row in rows}
    if CONFIRMED in statuses:
        return "linked"
    if PROPOSED in statuses or outcome in ("linked", "open"):
        return "open"
    return "not_looked_up" if outcome is None else "without"
