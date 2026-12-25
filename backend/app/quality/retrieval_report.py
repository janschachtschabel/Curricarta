"""``python -m app.quality.retrieval_report <document> [<document> ...]``: how well the search for candidates
(app/db/candidates.py) finds the concepts people chose (plan M3b I1), a table for its variants.

Each text with a link somebody set or confirmed is searched anew, among what the document is offered now: the
rank a concept had when it was proposed is not read. For each variant:

- ``recall@40``: the share of the concepts judged right that are among the first 40, with their number;
- ``nDCG@10``: how near the top they stand, the mean over the texts, with their number.

Each is told apart for four groups. ``free search``: the concept was chosen by hand (method manual), proposed
before or not. ``proposal confirmed``: the search had offered it, or a rule its label, so these favour the
search and say little of what it misses. ``same label``: the text reads as the concept's label or another name
of it; the link stage knows these without a search, so they are left out of the group they would belong to. A
merged concept counts as the one it was merged into; of a text's concepts those of its other groups count
neither for nor against. A rate of no case is a dash.

A concept a person proposed for a text is in no group there: no search had found it, and named after the
text it would be found now, which favours the search. How many such links there are is told. Who finds the
concept later, for another text, has searched, and that link counts. In a draft copy the two are not told
apart: the links by hand it took over to concepts still proposed in the document, by a person or changed by
one, are all left out.

What reads alike in a document is one text, as the link stage asks for it once; ``holders`` says of how many
places it was judged. A document and its draft copy hold the same judgements, so they are refused together.

Beside it: how many of the texts, and of the concepts judged right, have a vector the search compares -
without them a variant is the words alone, or nothing -, how many of the cases of ``free search`` had a
candidate's rank, so were proposed before they were chosen, how many links are left out, their text or concept
gone since, and the verbs no operator lemma was found for, the most frequent first. Those verbs are the only
words told. Who chooses freely searches by words, so ``free search`` favours the variant ``text``: it does not
tell what the words weigh against the vectors.

Read in one snapshot that refuses every write (app/db/snapshot.py). Exit code 1 for a document that is not
there or given with another revision of it, 2 for a call amiss."""

import argparse
import asyncio
import logging
import math
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any, Final, LiteralString, get_args
from uuid import UUID

import psycopg

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.candidates import Variant, candidates_for
from app.db.documents import document_for_job
from app.db.search_judgements import Judged, judgements, verbs_without_lemma
from app.db.snapshot import snapshot
from app.embedding.base import MOZ

log = logging.getLogger("app.quality.retrieval_report")  # also when run as __main__

FIRST: Final = 40  # what the link stage is offered
TOP: Final = 10
NO_RATE: Final = "\N{EN DASH}"
BATCH: Final = 100  # texts a search
VARIANTS: Final[tuple[Variant, ...]] = get_args(Variant)
GROUPS: Final = (
    "free search",
    "free search, same label",
    "proposal confirmed",
    "proposal confirmed, same label",
)

_WITH_VECTOR = """
SELECT count(*) FROM embedding e JOIN unnest(%(ids)s::uuid[], %(texts)s::text[]) AS a (id, text)
    ON e.subject_id = a.id AND e.text_hash = encode(sha256(convert_to(a.text, 'UTF8')), 'hex')
WHERE e.model = %(model)s AND e.model_version = %(version)s AND e.vector IS NOT NULL
"""
# A concept's counts although it was renamed since, as in the search
_CONCEPTS_WITH_VECTOR = """
SELECT count(*) FROM embedding WHERE subject_id = ANY(%(ids)s)
    AND model = %(model)s AND model_version = %(version)s AND vector IS NOT NULL
"""
_REVISIONS = "SELECT count(iri) > count(DISTINCT iri) FROM document WHERE id = ANY(%s)"


class Refused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Rate:
    judged: int  # concepts judged right, each of a text
    recall: float
    texts: int
    ndcg: float


@dataclass(frozen=True)
class Report:
    documents: int
    texts: int
    holders: int  # of the texts
    concepts: int  # judged right, each once
    left_out: int
    by_hand: int  # links a person proposed the concept for, in no group
    with_vector: int  # of the texts
    concepts_with_vector: int
    offered_before: int  # of the cases of a free search, those that had a rank
    rates: Mapping[tuple[Variant, str], Rate]  # by variant and group
    verbs: Mapping[str, int]  # the most frequent first
    other_actions: int


def recall_at(ranks: Sequence[int | None], k: int) -> float:
    """The share of ``ranks`` - of what was sought, from 1, None where it was not found - up to ``k``; NaN
    where nothing was sought."""
    if not ranks:
        return math.nan
    return sum(rank is not None and rank <= k for rank in ranks) / len(ranks)


def ndcg_at(ranked: Sequence[Sequence[bool]], relevant: Sequence[int], k: int) -> float:
    """The mean over the lists ``ranked`` of nDCG at ``k``: whether what stands at each place was sought, and
    ``relevant``, how many were sought for that list, found or not, one at least. NaN where there is no
    list."""
    if not ranked:
        return math.nan
    return math.fsum(
        _gain(hits[:k]) / _gain([True] * min(sought, k))
        for hits, sought in zip(ranked, relevant, strict=True)
    ) / len(ranked)


def _gain(hits: Sequence[bool]) -> float:
    return math.fsum(1 / math.log2(place + 1) for place, hit in enumerate(hits, 1) if hit)


async def retrieval_report(connection: psycopg.AsyncConnection, document_ids: Sequence[UUID]) -> Report:
    """The report as the module says; each document once. Refused where one is not there, or two are
    revisions of one."""
    texts: list[Judged] = []
    lists: dict[Variant, list[list[UUID]]] = {variant: [] for variant in VARIANTS}
    verbs: Counter[str] = Counter()
    left_out = by_hand = other_actions = 0
    documents = list(dict.fromkeys(document_ids))
    cursor = await connection.execute(_REVISIONS, (documents,))
    if await cursor.fetchone() == (True,):
        raise Refused("same_document", "two of the documents are revisions of one: name one of them")
    for document_id in documents:
        if await document_for_job(connection, document_id) is None:
            raise Refused("unknown_document", f"no document {document_id}")
        read = await judgements(connection, document_id)
        texts += read.texts
        left_out += read.left_out
        by_hand += read.by_hand
        for variant in VARIANTS:
            for some in batched(read.texts, BATCH, strict=False):
                found = await candidates_for(
                    connection, [each.sought for each in some], document_id=document_id, version=MOZ.version,
                    variant=variant, limit=FIRST,
                )  # fmt: skip
                lists[variant] += [[candidate.concept_id for candidate in each] for each in found]
        unknown, others = await verbs_without_lemma(connection, document_id)
        verbs += unknown
        other_actions += others
    concepts = {concept for each in texts for concept in each.free | each.confirmed}
    pinned = {"model": MOZ.name, "version": MOZ.version}
    texts_with = await _count(connection, _WITH_VECTOR, pinned | {
        "ids": [each.sought.subject_id for each in texts], "texts": [each.sought.text for each in texts],
    })  # fmt: skip
    concepts_with = await _count(connection, _CONCEPTS_WITH_VECTOR, pinned | {"ids": list(concepts)})
    return Report(
        documents=len(documents),
        texts=len(texts),
        holders=sum(len(each.holders) for each in texts),
        concepts=len(concepts),
        left_out=left_out,
        by_hand=by_hand,
        with_vector=texts_with,
        concepts_with_vector=concepts_with,
        offered_before=sum(len(each.offered & _of_group(each, GROUPS[0])) for each in texts),
        rates={
            (variant, group): _rate(texts, lists[variant], group) for variant in VARIANTS for group in GROUPS
        },
        verbs=dict(sorted(verbs.items(), key=lambda verb: (-verb[1], verb[0]))),
        other_actions=other_actions,
    )


async def _count(connection: psycopg.AsyncConnection, query: LiteralString, values: Mapping[str, Any]) -> int:
    cursor = await connection.execute(query, values)
    (counted,) = await cursor.fetchone() or (0,)
    return int(counted)


def _of_group(text: Judged, group: str) -> set[UUID]:
    of_method = text.free if group.startswith("free") else text.confirmed
    return of_method & text.same_label if group.endswith("same label") else of_method - text.same_label


def _rate(texts: Sequence[Judged], lists: Sequence[Sequence[UUID]], group: str) -> Rate:
    ranks: list[int | None] = []
    hits: list[list[bool]] = []
    relevant: list[int] = []
    for text, found in zip(texts, lists, strict=True):
        if not (sought := _of_group(text, group)):
            continue
        ranks += [found.index(each) + 1 if each in found else None for each in sought]
        others = (text.free | text.confirmed | text.by_hand) - sought
        hits.append([each in sought for each in found if each not in others])
        relevant.append(len(sought))
    return Rate(len(ranks), recall_at(ranks, FIRST), len(hits), ndcg_at(hits, relevant, TOP))


def printed(made: Report) -> str:
    row = "{:<14}{:<34}{:>8}{:>11}{:>8}{:>10}\n".format
    told = [
        f"documents: {made.documents}, texts judged: {made.texts}, their holders: {made.holders},"
        f" links left out: {made.left_out}, to concepts proposed by hand: {made.by_hand}\n",
        f"with a vector: {made.with_vector}/{made.texts} texts,"
        f" {made.concepts_with_vector}/{made.concepts} concepts\n",
        f"{GROUPS[0]}, proposed before: {made.offered_before}/{made.rates['text', GROUPS[0]].judged}\n",
        "\n",
        row("variant", "group", "judged", f"recall@{FIRST}", "texts", f"nDCG@{TOP}"),
        *(
            row(variant, group, rate.judged, _share(rate.recall), rate.texts, _share(rate.ndcg))
            for (variant, group), rate in made.rates.items()
        ),
        f"\nverbs without a lemma: {len(made.verbs)}, actions of more words: {made.other_actions}\n",
        *(f"{count:>6}  {verb}\n" for verb, count in made.verbs.items()),
    ]
    return "".join(told)


def _share(rate: float) -> str:
    return NO_RATE if math.isnan(rate) else f"{rate:.3f}"


async def _report(settings: Settings, document_ids: Sequence[UUID]) -> Report:
    async with snapshot(settings.database_url.get_secret_value()) as connection:  # read only, one snapshot
        return await retrieval_report(connection, document_ids)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.quality.retrieval_report", description="How well the candidate search finds."
    )
    parser.add_argument("documents", type=UUID, nargs="+", metavar="document")
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        made = asyncio.run(_report(settings, args.documents), loop_factory=asyncio.SelectorEventLoop)
    except Refused as refused:
        log.error("%s", refused)
        return 1
    sys.stdout.buffer.write(printed(made).encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
