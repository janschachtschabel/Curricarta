"""What the walks over the reading routes share (tests/test_reading_path.py, tests/test_third_party_reading.py
and tests/test_third_party_import.py): the app's own list of them, and a frozen import from MEM-Schule with a
value for every parameter. The published document two of them are asked about: tests/published_document.py."""

import time
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.routing import APIRoute, iter_route_contexts

from app.core.storage import FileSystemStorage
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from app.db.occupations import review_occupation
from app.domain.alignment import target_iri
from app.domain.occupation import OccupationName
from tests.api.test_alignments import load
from tests.api.test_concepts_export import interpreted
from tests.api.test_documents import an_account
from tests.api.test_exports import DOC, an_import
from tests.api.test_occupations import writing
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry
from tests.db.l1 import CV
from tests.db.occupation_rows import BASE, a_link, directory, of_esco, specification
from tests.db.test_authority_search import iri

INTERNAL = "http://testserver:9000"
DOCUMENT = "/api/v1/documents/{document_id}"
ITEMS = ("Q900000001", "Q900000002")


def a_batch(connection: psycopg.Connection, owner: object, source: object, document: object) -> str:
    """A batch of ``owner``'s with the document made of the entry in it."""
    batch = str(uuid4())
    connection.execute(
        "INSERT INTO batch (id, account_id, title, request_key, request_digest)"
        " VALUES (%s, %s, 'Physik', gen_random_uuid(), sha256(''))",
        (batch, owner),
    )
    connection.execute(
        "INSERT INTO batch_item (batch_id, position, source_id, document_id, sector)"
        " VALUES (%s, 1, %s, %s, 'school')",
        (batch, source, document),
    )
    return batch


def until_ready(client: Any) -> None:
    """The pool opens beside the app's start, and /ready gives its first connection 2 s: on a busy server
    that is not enough, and no route is to blame for it."""
    ends = time.monotonic() + 30
    while (answer := client.get(f"{INTERNAL}/ready")).status_code != 200:
        assert time.monotonic() < ends, answer.text
        time.sleep(0.2)


def reading_routes(app: Any) -> list[tuple[str, list[str]]]:
    """Each route the app answers a GET on, with the query parameters it requires."""
    routes = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if "GET" in (getattr(route, "methods", None) or ()):
            asked = route.dependant.query_params if isinstance(route, APIRoute) else []
            routes.append(
                (str(context.path), [each.alias for each in asked if each.field_info.is_required()])
            )
    assert "/api/v1/documents/{document_id}/concepts.ttl" in dict(routes)
    return routes


def query_parameters(app: Any) -> dict[str, list[str]]:
    """Every parameter of the query each of those routes takes, required or not."""
    return {
        str(context.path): [each.alias for each in route.dependant.query_params]
        for context in iter_route_contexts(app.routes)
        if isinstance(route := context.original_route, APIRoute) and "GET" in (route.methods or ())
    }


def everything(url: str, files: FileSystemStorage) -> dict[str, str]:
    """A value of every parameter a GET route takes: a frozen import, which every export takes, interpreted,
    its entry's file in the store, a job, and authority data with an entry for the words asked."""
    owner, _ = an_account(url)
    document, link = interpreted(url, owner, vocational(url, owner))
    concept = aligned(url, link)
    with psycopg.connect(url, autocommit=True) as connection:

        def one(query: str, value: object = document) -> str:
            row = connection.execute(query, (value,)).fetchone()
            assert row is not None
            return str(row[0])

        source = one("SELECT source_id FROM document WHERE id = %s")
        key = one("SELECT f.storage_key FROM source s JOIN source_file f ON f.id = s.file_id WHERE s.id = %s",
                  UUID(source))  # fmt: skip
        files.put(key, b"%PDF-1.7 (invented)")
        connection.execute("INSERT INTO job_lane (lane) VALUES (%s)", (str(owner),))
        job = one("INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'source.fetch', %s,"
                  " '{}') RETURNING id", str(owner))  # fmt: skip
        batch = a_batch(connection, owner, source, document)
        return {
            "account_id": str(owner), "batch_id": batch, "job_id": job, "source_id": source,
            "document_id": document,
            "node_id": one("SELECT id FROM node WHERE document_id = %s"),
            "statement_id": one("SELECT id FROM statement WHERE document_id = %s"),
            "concept_id": str(concept), "sector": "school", "page": "1", "q": "Strom", "kind": "unreviewed",
        }  # fmt: skip


def vocational(url: str, owner: UUID) -> str:
    """A frozen import of vocational education, with a specification that trains for an occupation of the KldB
    and one whose words name two; its id."""
    falter, knicker = OccupationName("99998", "Stromfalter/in"), OccupationName("99999", "Stromknicker/in")
    document = UUID(an_import(url, owner, frozen=False, sector_iri=CV + "sec_vocational"))

    async def written(connection: psycopg.AsyncConnection) -> None:
        await directory(connection, falter, knicker)
        of = await specification(connection, document, falter.name)
        await specification(connection, document, "Stromfalter und Stromknicker", key="b")
        await connection.execute("UPDATE specification SET iri = %s || '/spec/' || key", (DOC,))
        await connection.execute(
            "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (DOC, document)
        )
        link = await a_link(connection, document, of, falter)
        await review_occupation(connection, document, link, CONFIRMED, revision=1, base=BASE)

    writing(url, written)
    return str(document)


def aligned(url: str, link: UUID) -> UUID:
    """A release of each source beside the KldB with an entry for "Strom", their introductions,
    and the concept ``link`` leads to aligned to one item for certain and to another as a proposal; its id."""
    load(url, "wikidata", entry(ITEMS[0], "Strom (Physik)"), entry(ITEMS[1], "Strom (Technik)"))
    load(url, "wikipedia", *(
        entry(item, label, kind="article", description="Erfunden.")
        for item, label in zip(ITEMS, ("Strom (Physik)", "Strom (Technik)"), strict=True)
    ))  # fmt: skip
    load(url, "gnd", entry("900000001", "Strom"))
    load(url, "esco", entry(iri(1), "Strom messen", kind="skill"), of_esco(2, "Stromfalter"))
    with psycopg.connect(url, autocommit=True) as connection:
        row = connection.execute("SELECT concept_id FROM concept_link WHERE id = %s", (link,)).fetchone()
        assert row is not None
        concept: UUID = row[0]
        for item, label, status in (
            (ITEMS[0], "Strom (Physik)", CONFIRMED),
            (ITEMS[1], "Strom (Technik)", PROPOSED),
        ):
            target = {"target_iri": target_iri("wikidata", item), "target_label": label}
            add_alignment(connection, concept, **target, review_status_iri=status)
    return concept
