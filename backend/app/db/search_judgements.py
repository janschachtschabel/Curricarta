"""What people decided on a document's links to content concepts, as judgements of the search for candidates
(plan M3b I1, V13): of each text the concepts somebody chose by a search of their own (method manual) and
those somebody confirmed as they were proposed - from the search's own list, so these favour it. A concept a
person proposed for a text (app/db/concept_by_hand.py) is linked with the same method, though no search
found it: it was not there, and its name is from the text. That link is no judgement; a later one to the
same concept is. And what the statements ask for that no lemma was found for. Reads alone; held against the
search in app/quality/retrieval_report.py.
"""

import re
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

import psycopg

from app.db.candidates import Sought
from app.db.concept_standing import CONFIRMED, MANUAL
from app.db.concepts import canonical
from app.db.decompositions import REJECTED
from app.db.interpretations import LinkRow, interpretation_of
from app.db.source_queries import SERVICE
from app.domain.concepts import label_key
from app.domain.wording import folded

# A verb, or a separable one's two parts ("wählen … aus"): what else an action holds may be anybody's words
_VERB: Final = re.compile(r"[^\W\d_]{1,40}(?: ?(?:…|\.\.\.) ?[^\W\d_]{1,40})?")
_TEXTS: Final = """
SELECT id, original_title FROM node WHERE id = ANY(%(ids)s)
UNION ALL SELECT id, verbatim FROM statement WHERE id = ANY(%(ids)s)
"""
# The keys a label is known by without a search (app/db/concepts.py, by_label)
_KEYS: Final = """
SELECT c.id, array_agg(l.label_key) FROM concept c CROSS JOIN LATERAL (
    SELECT c.label_key UNION ALL
    SELECT label_key FROM concept_label WHERE concept_id = c.id AND role IN ('alt', 'hidden')
) AS l
WHERE c.id = ANY(%s) AND c.review_status_iri <> %s GROUP BY c.id
"""
# The links by hand made together with their concept: both have the time of the one transaction. A later one
# was searched for. A draft copy makes its proposals anew, and their links, taken over, are older: made
# together or not, they are left out, also those to what a run proposed and the editors changed, as the copy
# names no run
_WITH_ITS_CONCEPT: Final = """
SELECT l.id FROM concept_link l JOIN concept c ON c.id = l.concept_id
WHERE l.id = ANY(%(links)s) AND l.method_iri = %(manual)s AND l.candidate_rank IS NULL
    AND c.method_iri = %(manual)s AND c.run_id IS NULL AND l.created_at <= c.created_at
"""


@dataclass
class Judged:
    """A text of a document and the concepts it was found to speak of, each what it was merged into at last.
    What reads alike there is one text, as the link stage asks for it once: people who chose differently for
    two of its holders are both right."""

    sought: Sought  # of its first holder
    holders: set[UUID] = field(default_factory=set)
    free: set[UUID] = field(default_factory=set)  # chosen by hand, proposed before or not
    offered: set[UUID] = field(default_factory=set)  # of the free ones, those with a rank: proposed before
    confirmed: set[UUID] = field(default_factory=set)  # the others
    same_label: set[UUID] = field(default_factory=set)  # of either, those the text reads as
    by_hand: set[UUID] = field(default_factory=set)  # right as well, but proposed for it, not found


@dataclass(frozen=True)
class Judgements:
    texts: tuple[Judged, ...]
    # links confirmed that say nothing of the search now: the text was edited or rejected, or the concept
    left_out: int
    by_hand: int  # links a person proposed the concept for, which no search had found


async def judgements(connection: psycopg.AsyncConnection, document_id: UUID) -> Judgements:
    read = await interpretation_of(connection, document_id, SERVICE)
    said: list[tuple[LinkRow, str | None]] = []
    for each in read.decompositions:
        stands = each.applies and not each.stale and each.review_status != REJECTED
        said += [(link, each.object_text if stands else None) for link in _positive(each.links)]
    others = _positive(read.links)
    cursor = await connection.execute(_TEXTS, {"ids": [link.holder.id for link in others]})
    texts: dict[UUID, str | None] = dict(await cursor.fetchall())
    said += [(link, texts.get(link.holder.id)) for link in others]
    ends = await canonical(connection, {link.concept_id for link, _ in said})
    cursor = await connection.execute(_KEYS, (list(set(ends.values())), REJECTED))
    keys: dict[UUID, list[str]] = dict(await cursor.fetchall())
    cursor = await connection.execute(
        _WITH_ITS_CONCEPT, {"links": [link.id for link, _ in said], "manual": MANUAL}
    )
    with_its_concept = {link for (link,) in await cursor.fetchall()}
    judged: dict[str, Judged] = {}
    left_out = by_hand = 0
    for link, text in said:
        concept = ends[link.concept_id]
        if text is None or link.stale or not link.applies or concept not in keys:
            left_out += 1
            continue
        key = _key(text)
        of_text = judged.setdefault(key, Judged(Sought(link.holder.id, text)))
        if link.id in with_its_concept:
            of_text.by_hand.add(concept)
            by_hand += 1
            continue
        of_text.holders.add(link.holder.id)
        (of_text.free if link.method == MANUAL else of_text.confirmed).add(concept)
        if link.method == MANUAL and link.candidate_rank is not None:
            of_text.offered.add(concept)
        if key in keys[concept]:
            of_text.same_label.add(concept)
    for each_text in judged.values():  # one concept by two links: chosen is chosen
        each_text.offered |= each_text.free & each_text.confirmed
        each_text.confirmed -= each_text.free
    return Judgements(tuple(each for each in judged.values() if each.holders), left_out, by_hand)


async def verbs_without_lemma(
    connection: psycopg.AsyncConnection, document_id: UUID
) -> tuple[Counter[str], int]:
    """How often each verb is asked for that no operator lemma was found for, and how many such actions are
    more than a verb: their words stay untold."""
    verbs: Counter[str] = Counter()
    others = 0
    for each in (await interpretation_of(connection, document_id, SERVICE)).decompositions:
        if (
            each.operator_iri is None
            and each.action_text is not None
            and each.applies
            and each.review_status != REJECTED
        ):
            action = folded(each.action_text)
            if _VERB.fullmatch(action):
                verbs[action] += 1
            else:
                others += 1
    return verbs, others


def _positive(links: Iterable[LinkRow]) -> Collection[LinkRow]:
    return [link for link in links if link.relation == "mentions" and link.review_status == CONFIRMED]


def _key(text: str) -> str:
    try:
        return label_key(text)
    except ValueError:  # signs alone, and so no label's key
        return text
