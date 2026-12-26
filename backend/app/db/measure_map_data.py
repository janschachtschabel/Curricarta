"""What the measure of the map's queries reads (plan M4 A6; app/db/measure_map.py): invented curricula, each
of ``NODES`` sections and ``STATEMENTS`` statements, written into a database of its own (``fill``).

A fifth is not published, half of that drafts X5 has checked, which the editors' list shows; half have an
entry whose rights keep their wording back; one of fifty has a rejected section with others under it.
Countries and subjects are as uneven as a real stock: a few have most. Beside them a register, as large as the
one the service brings.

The rows go through the triggers of the tables like any other, a batch in a transaction of its own; the first
one tells how long the rest takes. Two things are not as the service would have them: no statement has an
anchor - the trigger that asks for one is off while they are written -, and no document has blocks, for none
of the queries measured reads either but for the anchors not looked for yet, which a checked draft has none
of. The words and ids follow from the seed, so two runs of one seed read the same.
"""

import logging
import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Final

import psycopg

from app.db.anchors import CV
from app.db.map_rules import renew_map
from app.db.measure_data import copy_rows
from app.db.measure_words import vocabulary
from app.exports.kern_rdf import KERN_GRAPH_VERSION

log = logging.getLogger("app.db.measure_map")

STATEMENTS: Final = 612  # of a document, as the pilot's curricula had
AREAS, UNDER = 6, 9  # sections of a document at the top, and under each
NODES: Final = AREAS * (1 + UNDER)
BATCH: Final = 20_000 // STATEMENTS  # documents
WORDS: Final = 5_000
UNKNOWN: Final = "Quastenflosser"  # no word of the vocabulary, nor the beginning of one
_REGISTER: Final = 1_500
_SCHOOL, _VOCATIONAL = CV + "sec_school", CV + "sec_vocational"

# the first far more often than the last
_COUNTRIES: Final = [
    "DE-NW", "DE-BY", "DE-BW", "DE-NI", "DE-HE", "DE-SN", "DE-RP", "DE-BE", "DE-SH", "DE-BB", "DE-ST",
    "DE-TH", "DE-HH", "DE-MV", "DE-SL", "DE-HB",
]  # fmt: skip
_SUBJECTS: Final = {  # as a title says it, and the register's key
    "Deutsch": "deutsch", "Mathematik": "mathematik", "Englisch": "englisch", "Physik": "physik",
    "Biologie": "biologie", "Chemie": "chemie", "Geschichte": "geschichte", "Französisch": "franzoesisch",
    "Kunst": "kunst", "Musik": "musik", "Sport": "sport", "Informatik": "informatik", "Latein": "latein",
    "Spanisch": "spanisch", "Geographie": "geographie", "Technik": "technik", "Russisch": "russisch",
    "Psychologie": "psychologie", "Theater": "theater", "Astronomie": "astronomie",
}  # fmt: skip
_SCHOOLS: Final = {  # with their grades
    "Gymnasium": (5, 9), "Gesamtschule": (5, 10), "Realschule": (5, 10), "Grundschule": (1, 4),
    "Hauptschule": (5, 9),
}  # fmt: skip

# a draw from 0 to below 1 of the place ``key``, the same for the same seed
_DRAWN = "((hashint8extended({key}, %(seed)s) & 4294967295) / 4294967296.0)"
_ID = "md5(%(seed)s || '{kind}' || {key})::uuid"
_WORDS = f"""(SELECT string_agg(w.word, ' ' ORDER BY turn.at)
    FROM generate_series({{first}}, {{last}}) turn (at)
    JOIN invented_word w ON w.place = floor(
        {WORDS} * {_DRAWN.format(key="{key} * 32 + turn.at")} ^ 2)::integer)"""  # noqa: S608 - fixed parts
_TEMPORARY = """
CREATE TEMP TABLE invented_word (place integer PRIMARY KEY, word text NOT NULL);
CREATE TEMP TABLE invented_plan (place integer PRIMARY KEY, id uuid NOT NULL, iri text NOT NULL,
    frozen boolean NOT NULL, published boolean NOT NULL, rejected boolean NOT NULL)
"""
_NODE = f"""
WITH made AS MATERIALIZED (
    SELECT p.id AS document, p.rejected, p.place * {NODES}::bigint + n AS key,
        p.place * {NODES}::bigint AS first, n
    FROM invented_plan p CROSS JOIN generate_series(0, {NODES - 1}) n
    WHERE p.place >= %(first)s AND p.place < %(last)s
), known AS (
    INSERT INTO entity (id, kind) SELECT {_ID.format(kind="node", key="key")}, 'node' FROM made
)
INSERT INTO node (id, document_id, parent_id, position, function_scheme, function_iri, original_title,
    origin_scheme, origin_iri, review_status_scheme, review_status_iri)
SELECT {_ID.format(kind="node", key="key")}, document,
    CASE WHEN n >= {AREAS} THEN {_ID.format(kind="node", key=f"(first + n %% {AREAS})")} END,
    CASE WHEN n >= {AREAS} THEN n / {AREAS} ELSE n + 1 END, '{CV}NodeFunctions', '{CV}fn_area',
    {_WORDS.format(key="(-key)", first=1, last=2)}, '{CV}Origins', '{CV}orig_source', '{CV}ReviewStatuses',
    CASE WHEN rejected AND n = {AREAS - 1} THEN '{CV}rev_rejected' ELSE '{CV}rev_proposed' END
FROM made
"""  # noqa: S608 - fixed parts
_STATEMENT = f"""
WITH made AS MATERIALIZED (
    SELECT p.id AS document, p.place * {STATEMENTS}::bigint + n AS key,
        p.place * {NODES}::bigint + n %% {NODES} AS node, n / {NODES} + 1 AS position
    FROM invented_plan p CROSS JOIN generate_series(0, {STATEMENTS - 1}) n
    WHERE p.place >= %(first)s AND p.place < %(last)s
), said AS MATERIALIZED (
    SELECT *, {_ID.format(kind="statement", key="key")} AS id,
        'Die Lernenden beschreiben ' || {_WORDS.format(key="key", first=1, last=6)} || ' und erklären '
            || {_WORDS.format(key="key", first=7, last=12)} || '.' AS verbatim
    FROM made
), known AS (
    INSERT INTO entity (id, kind) SELECT id, 'statement' FROM said
)
INSERT INTO statement (id, document_id, node_id, position, verbatim, statement_kind_scheme,
    statement_kind_iri, origin_scheme, origin_iri, review_status_scheme, review_status_iri, text_hash)
SELECT id, document, {_ID.format(kind="node", key="node")}, position, verbatim, '{CV}StatementKinds',
    CASE WHEN key %% 3 = 0 THEN '{CV}kind_content' ELSE '{CV}kind_learningOutcome' END,
    '{CV}Origins', '{CV}orig_source', '{CV}ReviewStatuses', '{CV}rev_proposed',
    encode(sha256(convert_to(verbatim, 'UTF8')), 'hex')
FROM said
"""  # noqa: S608 - fixed parts
_ADDRESSEE = f"""
INSERT INTO statement_addressee (statement_id, addressee_scheme, addressee_iri)
SELECT s.id, '{CV}Addressees', '{CV}addr_learner'
FROM statement s JOIN invented_plan p ON p.id = s.document_id
WHERE p.place >= %(first)s AND p.place < %(last)s
"""  # noqa: S608 - fixed parts
_FREEZE = """
UPDATE document d SET iri = p.iri, frozen_at = now() FROM invented_plan p
WHERE p.id = d.id AND p.frozen AND p.place >= %(first)s AND p.place < %(last)s
"""
_PUBLISH = """
INSERT INTO publication (document_id, audience, published_by)
SELECT p.id, 'accounts', %(editor)s FROM invented_plan p
WHERE p.published AND p.place >= %(first)s AND p.place < %(last)s
"""


@dataclass(frozen=True)
class Filled:
    documents: int
    editor: uuid.UUID  # who made every document
    drafts: Sequence[uuid.UUID]
    frequent: str  # a word many statements hold
    unknown: str  # one none does
    renewed: int  # documents written for the map, as python -m app.db.map_rules does
    renewed_s: float


@dataclass(frozen=True)
class _Plan:
    place: int
    id: uuid.UUID
    title: str
    country: str
    sector: str
    subject: str | None  # as the title names it
    frozen: bool
    published: bool
    locked: bool
    rejected: bool


async def fill(connection: psycopg.AsyncConnection, statements: int, seed: int) -> Filled:
    """Write curricula of ``statements`` statements together, or some more for the last to be whole, ANALYZE,
    and have the map told of what is frozen; on an autocommit connection a transaction for each batch."""
    chance = random.Random(seed)  # noqa: S311 - to be drawn alike again, not to be secret
    words = vocabulary(chance, WORDS)
    plans = _plans(chance, words, -(-statements // STATEMENTS))
    editor = _id(chance)
    async with connection.transaction():
        await connection.execute(_TEMPORARY)
        await copy_rows(connection, "invented_word (place, word)", enumerate(words))
        await copy_rows(connection, "invented_plan (place, id, iri, frozen, published, rejected)", (
            (each.place, each.id, f"https://example.org/plan/{each.id}", each.frozen, each.published,
             each.rejected) for each in plans
        ))  # fmt: skip
        await connection.execute("ANALYZE invented_word")
        await _documents(connection, chance, plans, editor)
        await _register(connection, chance)
        await connection.execute("ALTER TABLE statement DISABLE TRIGGER statement_anchored")
    begun = perf_counter()
    for first in range(0, len(plans), BATCH):
        last = min(first + BATCH, len(plans))
        await _batch(connection, {"seed": seed, "editor": editor, "first": first, "last": last})
        spent = perf_counter() - begun
        log.info("%d of %d curricula written, some %.0f s more", last, len(plans),
                 spent / last * (len(plans) - last))  # fmt: skip
    async with connection.transaction():
        await connection.execute("SET CONSTRAINTS ALL IMMEDIATE")  # none may wait while a table is altered
        await connection.execute("ALTER TABLE statement ENABLE TRIGGER statement_anchored")
        await connection.execute("DROP TABLE invented_word, invented_plan")
    await connection.execute("ANALYZE")  # without it the planner takes every table for a small one
    begun = perf_counter()
    renewed = await renew_map(connection)
    if renewed.failed:
        raise RuntimeError(f"{renewed.failed} documents could not be written for the map")
    return Filled(
        documents=len(plans), editor=editor, drafts=[each.id for each in plans if not each.frozen],
        frequent=words[0], unknown=UNKNOWN, renewed=renewed.documents, renewed_s=perf_counter() - begun,
    )  # fmt: skip


async def _batch(connection: psycopg.AsyncConnection, binds: dict[str, Any]) -> None:
    async with connection.transaction():
        await connection.execute("SET LOCAL jit = off")
        for query in (_NODE, _STATEMENT, _ADDRESSEE):
            await connection.execute(query, binds)
        await connection.execute("SET CONSTRAINTS ALL IMMEDIATE")  # what a commit asks, before the freeze
        await connection.execute("SET CONSTRAINTS ALL DEFERRED")
        await connection.execute(_FREEZE, binds)
        await connection.execute(_PUBLISH, binds)


def _id(chance: random.Random) -> uuid.UUID:
    return uuid.UUID(int=chance.getrandbits(128), version=4)


def _uneven[T](chance: random.Random, of: Sequence[T]) -> T:
    """One of them, the n-th with a chance of 1/n of the first's."""
    return chance.choices(of, [1 / place for place in range(1, len(of) + 1)])[0]


def _plans(chance: random.Random, words: Sequence[str], count: int) -> list[_Plan]:
    def some(share: int) -> set[int]:
        return set(chance.sample(range(count), share))

    unpublished = sorted(some(count // 5))
    drafts = set(unpublished[::2])
    locked, rejected = some(count // 2), some(-(-count // 50))
    plans = []
    for place in range(count):
        school = chance.random() < 0.9
        subject = _uneven(chance, list(_SUBJECTS)) if chance.random() < 0.85 else None
        named = subject or f"{chance.choice(words)} {chance.choice(words)}"
        form, (first, last) = _uneven(chance, list(_SCHOOLS.items()))
        title = f"Lehrplan {named} {form} Klassen {first} bis {last}" if school else f"Rahmenlehrplan {named}"
        plans.append(_Plan(
            place=place, id=_id(chance), title=title, country=_uneven(chance, _COUNTRIES),
            sector=_SCHOOL if school else _VOCATIONAL, subject=subject, frozen=place not in drafts,
            published=place not in unpublished, locked=place in locked, rejected=place in rejected,
        ))  # fmt: skip
    return plans


async def _documents(
    connection: psycopg.AsyncConnection, chance: random.Random, plans: Sequence[_Plan], editor: uuid.UUID
) -> None:
    """The documents as drafts, each of an entry of no account and of a work of its own, with a curriculum;
    of those that stay drafts every second lacks its work, its issuer and its edition."""
    ids = {
        kind: [_id(chance) for _ in plans]
        for kind in ("file", "source", "conversion", "work", "specification")
    }
    drafts = [each for each in plans if not each.frozen]
    bare = {each.place for each in drafts[::2]}
    runs = [(_id(chance), each.id, stage) for each in drafts for stage in ("stage_X4", "stage_X5")]
    # every twentieth takes the place of the one before it
    older = {each.place: plans[each.place - 1].id for each in plans[1:] if each.place % 20 == 0}
    await connection.execute("INSERT INTO account (id, name) VALUES (%s, 'measure')", (editor,))
    await copy_rows(connection, "source_file (id, sha256, size_bytes, storage_key)", (
        (id_, id_.bytes * 2, 1, f"sources/{id_.hex}") for id_ in ids["file"]
    ))  # fmt: skip
    await copy_rows(connection, "entity (id, kind)", (
        *((id_, kind) for kind in ("source", "conversion", "work", "specification") for id_ in ids[kind]),
        *((each.id, "document") for each in plans),
        *((run, "extraction_run") for run, _, _ in runs),
    ))  # fmt: skip
    await copy_rows(connection, "source (id, provenance, title, country, sector_scheme, sector_iri,"
        " rights_status, rights_evidence, register_status, file_id, file_name, mime)", (
        (ids["source"][each.place], "redaktion", each.title, each.country, CV + "EducationSectors",
         each.sector, "geschuetzt" if each.locked else "amtlich", "Impressum", "acquired",
         ids["file"][each.place], "plan.pdf", "application/pdf") for each in plans
    ))  # fmt: skip
    await copy_rows(connection, "conversion (id, source_file_id, engine, engine_version, status, pages,"
        " printed_pages, markdown, finished_at)", (
        (ids["conversion"][each.place], ids["file"][each.place], "pdfplumber", "1", "done", 0, "[]", "",
         "now")
        for each in plans
    ))  # fmt: skip
    await copy_rows(connection, "work (id, iri, title, region, short_title)", (
        (ids["work"][each.place], f"https://example.org/work/{each.place}", each.title, each.country,
         f"plan-{each.place}") for each in plans
    ))  # fmt: skip
    await copy_rows(connection, "document (id, source_id, conversion_id, owner_id, work_id, draft_iri, title,"
        " issuer, edition, issued, sector_scheme, sector_iri, regions, supersedes_id)", (
        (each.id, ids["source"][each.place], ids["conversion"][each.place], editor,
         None if each.place in bare else ids["work"][each.place], each.id.urn, each.title,
         None if each.place in bare else "Ministerium", None if each.place in bare else "2024", "2024",
         CV + "EducationSectors", each.sector, [each.country], older.get(each.place)) for each in plans
    ))  # fmt: skip
    await copy_rows(connection, "specification (id, document_id, key, spec_kind, title, field_text)", (
        (ids["specification"][each.place], each.id, "s1", "curriculum", each.title, each.subject)
        for each in plans
    ))  # fmt: skip
    await copy_rows(connection, "extraction_run (id, document_id, stage_scheme, stage_iri, finished_at,"
        " outcome, graph_version)", (
        (run, document, CV + "Stages", CV + stage, "now", "done",
         KERN_GRAPH_VERSION if stage == "stage_X5" else None) for run, document, stage in runs
    ))  # fmt: skip


async def _register(connection: psycopg.AsyncConnection, chance: random.Random) -> None:
    """Addresses of the seed for curricula that are not here."""
    entries = [(_id(chance), _uneven(chance, _COUNTRIES), _uneven(chance, list(_SUBJECTS)),
                _uneven(chance, list(_SCHOOLS.items()))) for _ in range(_REGISTER)]  # fmt: skip
    await copy_rows(connection, "entity (id, kind)", ((id_, "source") for id_, *_ in entries))
    await copy_rows(connection, "source (id, provenance, title, country, sector_scheme, sector_iri, url)", (
        (id_, "vergleichsdatensatz-v62.493", f"Lehrplan {subject} {form}", country, CV + "EducationSectors",
         _SCHOOL, f"https://example.org/plan/{id_}.pdf") for id_, country, subject, (form, _) in entries
    ))  # fmt: skip
    await copy_rows(connection, "source_seed (source_id, dataset, seed_key, school_form, subject_key,"
        " grade_from, grade_to)", (
        (id_, "vergleichsdatensatz-v62.493", str(place), form, _SUBJECTS[subject], first, last)
        for place, (id_, _, subject, (form, (first, last))) in enumerate(entries)
    ))  # fmt: skip
