"""Batches for the tests of the beat: entries of no account, as the seeds leave them, their files and
conversions written straight into the tables, and the ends of jobs no worker runs here."""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.core.ids import new_id
from app.db.runs import stage_iri
from app.llm.client import price_of
from app.pipeline.reckon_ahead import reckoned_for
from app.vocab.lookup import REGIONS
from tests.db.l1 import CV, add_document, add_run, seed_vocabulary
from tests.llm.test_client import llm_settings
from tests.support import make_settings

HOST = "lehrplaene.example"
LLM = llm_settings()  # what a source is reckoned for
DE_NW = "https://w3id.org/wlo/curriculum/region/DE-NW"


def seed_names(url: str) -> None:
    """The vocabulary with the sector and the region a source of a batch names."""
    with psycopg.connect(url) as connection:
        seed_vocabulary(connection)
        seed_vocabulary(connection, {REGIONS: [(DE_NW, [], [])]})
        for iri, notation in ((CV + "sec_school", "school"), (DE_NW, "DE-NW")):
            connection.execute("UPDATE vocab_concept SET notation = %s WHERE iri = %s", (notation, iri))


@dataclass
class World:
    """The database of a test, and the editor whose batches they are."""

    url: str = field(repr=False)  # a failure prints no connection string
    who: UUID

    def rows(self, query: str, *values: Any) -> list[dict[str, Any]]:
        with psycopg.connect(self.url, row_factory=dict_row) as connection:
            cursor = connection.execute(query, values)
            return cursor.fetchall() if cursor.description else []

    def entry(self, *, file: bool = False, host: str = HOST, **columns: Any) -> UUID:
        source_id = new_id()
        values = {
            "provenance": "vergleichsdatensatz-v62.493",
            "url": f"https://{host}/{source_id}.pdf",
            **columns,
        }
        names, marks = ", ".join(values), ", ".join(["%s"] * len(values))
        with psycopg.connect(self.url) as connection:
            connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'source')", (source_id,))
            connection.execute(
                f"INSERT INTO source (id, {names}) VALUES (%s, {marks})",  # noqa: S608 - the test's names
                (source_id, *values.values()),
            )
        if file:
            self.file(source_id)
        return source_id

    def file(self, source_id: UUID, *, mime: str = "application/pdf", name: str = "lp.pdf") -> UUID:
        file_id = new_id()
        with psycopg.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO source_file (id, sha256, size_bytes, storage_key) VALUES (%s, %s, 4, %s)",
                (file_id, new_id().bytes * 2, f"sources/{file_id}"),
            )
            connection.execute(
                "UPDATE source SET file_id = %s, file_name = %s, mime = %s, register_status = 'acquired'"
                " WHERE id = %s",
                (file_id, name, mime, source_id),
            )
        return file_id

    def batch(self, *sources: UUID | None, who: UUID | None = None, **columns: Any) -> UUID:
        batch = new_id()
        values = {"id": batch, "account_id": who or self.who, "title": "Physik"}
        values |= {"request_key": new_id(), "request_digest": bytes(32), **columns}
        if values.get("state") in ("running", "held"):
            values = {"released_for": price_of(LLM)} | values
        names, marks = ", ".join(values), ", ".join(["%s"] * len(values))
        with psycopg.connect(self.url) as connection:
            connection.execute(
                f"INSERT INTO batch ({names}) VALUES ({marks})",  # noqa: S608 - the test's names
                list(values.values()),
            )
            for position, source in enumerate(sources, start=1):
                connection.execute(
                    "INSERT INTO batch_item (batch_id, position, source_id, sector)"
                    " VALUES (%s, %s, %s, 'school')",
                    (batch, position, source),
                )
        return batch

    def quota(self, tokens: int | None, *, who: UUID | None = None) -> None:
        self.rows(
            "INSERT INTO quota (account_id, token_limit) VALUES (%s, %s)"
            " ON CONFLICT (account_id) DO UPDATE SET token_limit = excluded.token_limit",
            who or self.who,
            tokens,
        )

    def set_item(self, batch: UUID, position: int = 1, **columns: Any) -> None:
        names = ", ".join(f"{name} = %s" for name in columns)
        self.rows(
            f"UPDATE batch_item SET {names} WHERE batch_id = %s AND position = %s",  # noqa: S608
            *columns.values(),
            batch,
            position,
        )

    def item(self, batch: UUID, position: int = 1) -> dict[str, Any]:
        [found] = self.rows("SELECT * FROM batch_item WHERE batch_id = %s AND position = %s", batch, position)
        return found

    def states(self, batch: UUID) -> list[tuple[str, str | None]]:
        found = self.rows("SELECT state, code FROM batch_item WHERE batch_id = %s ORDER BY position", batch)
        return [(row["state"], row["code"]) for row in found]

    def state(self, batch: UUID) -> str:
        return str(self.rows("SELECT state FROM batch WHERE id = %s", batch)[0]["state"])

    def jobs(self, *, status: str = "queued") -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM job WHERE status = %s ORDER BY created_at, id", status)

    def end(
        self, job_id: UUID, status: str = "done", *, code: str | None = None, host: str | None = None
    ) -> None:
        """The job at its end, as a worker writes it; ``host``: the one it found at rest."""
        progress = {"code": "host_resting", "params": {"host": host}} if host else None
        self.rows(
            "UPDATE job SET status = %s, finished_at = now(), error = %s, progress = %s, lease_owner = NULL,"
            " lease_token = NULL, lease_expires_at = NULL WHERE id = %s",
            status,
            Jsonb({"code": code, "message": ""}) if code else None,
            Jsonb(progress) if progress else None,
            job_id,
        )

    def fetched(self, source_id: UUID, *, code: str | None = None, host: str | None = None) -> None:
        """A fetch of the entry by somebody else, over now: with its file, or with what the host said."""
        self.rows("INSERT INTO job_lane (lane) VALUES ('hand') ON CONFLICT DO NOTHING")
        [job] = self.rows(
            "INSERT INTO job (id, kind, lane, payload, unique_key)"
            " VALUES (gen_random_uuid(), 'source.fetch_listed', 'hand', %s, %s) RETURNING id",
            Jsonb({"source_id": str(source_id)}),
            f"source.fetch:{source_id}",
        )
        self.end(job["id"], "failed" if code else "done", code=code, host=host)

    def converted(self, conversion_id: UUID, *, code: str | None = None) -> None:
        """The conversion done - or failed with ``code`` -, and its job with it."""
        status = "failed" if code else "done"
        result = "" if code else ", pages = 2, printed_pages = '[null, null]', markdown = ''"
        [row] = self.rows(
            "UPDATE conversion SET status = %s, error_code = %s, finished_at = now(),"  # noqa: S608
            f" engine_version = '0.11.10'{result} WHERE id = %s RETURNING job_id",
            status,
            code,
            conversion_id,
        )
        if row["job_id"]:
            self.end(row["job_id"], status, code=code)

    def reckoned(
        self, batch: UUID, position: int = 1, *, expected: int = 100, room: int = 0, **columns: Any
    ) -> None:
        """The figures of the item's reckoning, as its job writes them, for the settings of ``LLM``."""
        [release] = self.rows("SELECT max(id) AS id FROM vocab_release")
        figures = {"expected_tokens": expected, "unfavourable_tokens": 2 * expected}
        figures |= {"room_tokens": room, "whole_tokens": 0}
        held_for = {
            "price": price_of(LLM),
            "reckoned_for": reckoned_for(LLM, make_settings().extract_concurrency, release["id"]),
        }
        self.set_item(batch, position, **figures | held_for | columns)

    def prepared(self, *expected: int, room: int = 0, **columns: Any) -> UUID:
        """A batch of sources converted and reckoned, one for each of ``expected``; ``room``: each one's."""
        batch = self.batch(*(self.entry(file=True) for _ in expected), **columns)
        for position, tokens in enumerate(expected, start=1):
            conversion = new_id()
            self.rows("INSERT INTO entity (id, kind) VALUES (%s, 'conversion')", conversion)
            self.rows(
                "INSERT INTO conversion (id, source_file_id, engine, status, account_id)"
                " SELECT %s, file_id, 'pdfplumber', 'pending', %s FROM source WHERE id = %s",
                conversion,
                self.who,
                self.item(batch, position)["source_id"],
            )
            self.converted(conversion)
            self.reckoned(
                batch, position, expected=tokens, room=room, state="prepared", conversion_id=conversion
            )
        return batch

    def spend(self, job_id: UUID, tokens: int) -> None:
        self.rows(
            "INSERT INTO llm_usage (account_id, job_id, purpose, model, input_tokens, cached_input_tokens,"
            " output_tokens, requests, unanswered_requests, estimated)"
            " VALUES (%s, %s, 'x4.unit', 'gpt-6-luna', %s, 0, 0, 1, 0, false)",
            self.who,
            job_id,
            tokens,
        )

    def reserve(self, job_id: UUID, tokens: int) -> None:
        self.rows(
            "INSERT INTO usage_reservation (account_id, job_id, purpose, model, input_tokens, output_tokens)"
            " VALUES (%s, %s, 'x4.unit', 'gpt-6-luna', %s, 1)",
            self.who,
            job_id,
            tokens - 1,
        )

    def held(self, batch: UUID) -> str | None:
        [found] = self.rows("SELECT held_code FROM batch WHERE id = %s", batch)
        return None if found["held_code"] is None else str(found["held_code"])

    def raise_cap(self, batch: UUID, cap: int) -> None:
        """As a new release does it."""
        self.rows(
            "UPDATE batch SET state = 'running', held_code = NULL, cap_tokens = %s,"
            " released_for = %s WHERE id = %s",
            cap,
            price_of(LLM),
            batch,
        )

    def document(self, batch: UUID, position: int = 1, *, read: bool = False, **columns: Any) -> UUID:
        """A document of the item's entry and conversion, checked to its end where ``read``."""
        item = self.item(batch, position)
        made = {"source": item["source_id"], "conversion": item["conversion_id"], "owner": self.who}
        with psycopg.connect(self.url) as connection:
            document = add_document(connection, made, **columns)
        if read:
            self.read(document)
        return document

    def read_in_part(self, document: UUID, units: int, done: int) -> None:
        """X2 cut the document into ``units``, and X4 wrote ``done`` of them."""
        packages = [{"key": f"E{unit}", "job": "statements"} for unit in range(units)]
        packages.append({"key": f"E{units}", "job": "containers"})
        with psycopg.connect(self.url) as connection:
            run = add_run(connection, document, "stage_X2")
            connection.execute(
                "UPDATE extraction_run SET outcome = 'done', finished_at = now(), result = %s WHERE id = %s",
                (Jsonb({"packages": packages}), run),
            )
            for unit in range(done):
                connection.execute(
                    "INSERT INTO extraction_unit (document_id, unit_key, statements) VALUES (%s, %s, 1)",
                    (document, f"E{unit}"),
                )

    def read(self, document: UUID, outcome: str = "done") -> None:
        with psycopg.connect(self.url) as connection:
            run = add_run(connection, document, "stage_X5")
            assert stage_iri("X5").endswith("stage_X5")
            connection.execute(
                "UPDATE extraction_run SET outcome = %s, finished_at = now() WHERE id = %s", (outcome, run)
            )
