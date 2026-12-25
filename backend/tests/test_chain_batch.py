"""The mass run as an editor has it (plan M4v B6): fifty invented sources in one batch, made, released and
cancelled through the API, taken on by two worker processes with their beat, from a server of the test's to
the documents read. What stands in - the model, Docling, the hosts - is said in tests/batches/chain_worker.py;
the fetch with its robots.txt, pdfplumber in its child process, the reckoning, each stage and the budget are
the service's.

The chain shows that no model is asked before the release, that what a batch spent stays within its cap - at
its cancel, held at its cap, and at its end -, that a cancel stops the document being read, that a second
batch of the same sources reads none twice, and that a worker killed in the midst of a document costs the
answer it was waiting for and nothing else. It is slow (each file is converted in a process of its own):
what a single rule does is tested in tests/batches and tests/api, not here."""

import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from app.api.app import create_app
from app.db.migrate import migrate
from app.domain.batches import ENDED
from app.vocab.store import load_vocabulary
from tests.api.batch_client import PUBLIC, Headers, act, detail, make, release, run_beat
from tests.batches.chain_sources import ILL, serving, the_sources
from tests.batches.chain_worker import JOBS_AT_ONCE, chain_settings, ended, started, told
from tests.batches.made import World
from tests.support import ontology_vocabulary, seed_account, selector_client

pytestmark = pytest.mark.pg

AT_MOST_S = 240.0  # for each wait: only a chain that stands meets it; a whole test took 209 s at the most
UNITS = 3  # sections of a source the model is asked about, one statement each (chain_sources.lines_of)


STANDS = {
    "batches": "SELECT state, held_code, count(*) FROM batch GROUP BY 1, 2 ORDER BY 1, 2",
    "sources": "SELECT state, code, count(*) FROM batch_item GROUP BY 1, 2 ORDER BY 1, 2",
    "jobs": "SELECT kind, status, error->>'code' AS code, cancel_requested, lease_owner, count(*) FROM job"
    " GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5",
    "asked": "SELECT owner, hangs, count(*) FROM asked GROUP BY 1, 2 ORDER BY 1, 2",
}


@dataclass
class Chain:
    """The service of a test: its API, its workers, and what is in its database."""

    world: World
    client: TestClient
    who: Headers = field(repr=False)  # holds a token
    port: int
    folder: Path
    workers: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)

    def start(self, owner: str, *, hang: int = 0) -> None:
        log = self.folder / f"{owner}.log"
        self.workers[owner] = started(owner, self.world, self.port, self.folder / "store", log, hang=hang)

    def kill(self, *owners: str) -> None:
        for owner in owners:
            ended(self.workers.pop(owner))

    def stands(self) -> str:
        """Where it stands, for a failure: states and codes, no title, no address, no wording."""
        lines = [
            f"{name}: " + "; ".join(" ".join(map(str, row.values())) for row in self.world.rows(query))
            for name, query in STANDS.items()
        ]
        secrets = [self.world.url, str(conninfo_to_dict(self.world.url).get("password") or "")]
        for log in sorted(self.folder.glob("*.log")):
            said = log.read_text(encoding="utf-8", errors="replace")
            lines += [f"--- {log.stem}", told(said, secrets)]
        return "\n".join(lines)

    def until(self, there: Callable[[], bool], what: str) -> None:
        deadline = time.monotonic() + AT_MOST_S
        while not there():
            gone = [owner for owner, process in self.workers.items() if process.poll() is not None]
            if gone or time.monotonic() > deadline:
                why = f"the workers {gone} ended" if gone else "timed out"
                pytest.fail(f"{why}, waiting for {what}\n{self.stands()}", pytrace=False)
            time.sleep(0.05)

    def one(self, query: str, *values: Any) -> Any:
        [row] = self.world.rows(query, *values)
        [value] = row.values()
        return value

    def made(self, sources: list[Any]) -> str:
        answer = make(self.client, self.who, *sources, sector="school", regions=["DE-NW"])
        assert answer.status_code == 201, answer.text
        return str(answer.json()["id"])

    def shown(self, batch: str, **query: Any) -> Any:
        return detail(self.client, batch, self.who, **query)

    def comes_to(self, batch: str, state: str) -> Any:
        """The batch as the API shows it, once it is ``state`` and no job is under way."""
        self.until(
            lambda: (
                self.one("SELECT state = %s FROM batch WHERE id = %s", state, batch)
                and not self.one("SELECT count(*) FROM job WHERE status IN ('queued', 'running')")
            ),
            f"the batch to be {state}",
        )
        return self.shown(batch)

    def released(self, batch: str, cap: int | None = None) -> int:
        answer = release(self.client, batch, self.who, cap)
        assert answer.status_code == 200, answer.text
        return int(answer.json()["spending"]["cap_tokens"])

    def dies_reading(self, owner: str) -> str:
        """``owner`` is killed where its model does not answer it, its document's other units read; the
        question it waited for. Its lease then runs out at once, and another worker starts in its place."""
        self.until(lambda: self.hangs(owner), f"{owner} to hang")
        reading = "SELECT payload ->> 'document_id' FROM job WHERE lease_owner = %s AND status = 'running'"
        document = self.one(reading, owner)
        units = "SELECT count(*) = %s FROM extraction_unit WHERE document_id = %s"
        self.until(lambda: self.one(units, UNITS - 1, document), "the other units of its document")
        self.kill(owner)
        self.world.rows("UPDATE job SET lease_expires_at = now() WHERE lease_owner = %s", owner)
        self.start(f"{owner}-again")
        return str(self.one("SELECT question FROM asked WHERE hangs AND owner = %s", owner))

    def hangs(self, owner: str) -> bool:
        return bool(self.one("SELECT count(*) > 0 FROM asked WHERE hangs AND owner = %s", owner))

    def documents(self) -> int:
        return int(self.one("SELECT count(*) FROM document"))

    def asked_twice(self) -> list[str]:
        found = self.world.rows("SELECT question FROM asked GROUP BY question HAVING count(*) > 1")
        return [row["question"] for row in found]

    def within(self, batch: str, cap: int) -> int:
        """What the batch spent, booked to the end and within ``cap``."""
        spending = self.shown(batch)["spending"]
        assert spending["reserved_tokens"] == 0
        assert 0 < spending["spent_tokens"] <= cap
        return int(spending["spent_tokens"])


@pytest.fixture
def chain(database_url: str, preloaded_vocabulary: None, tmp_path: Path) -> Callable[..., Any]:
    migrate(database_url)
    load_vocabulary(database_url, ontology_vocabulary())
    account, who = seed_account(database_url, "Redaktion", ["redaktion"])
    world = World(database_url, account)
    world.quota(None)
    world.rows(
        "CREATE TABLE asked (owner text NOT NULL, question text NOT NULL, hangs boolean NOT NULL,"
        " at timestamptz NOT NULL DEFAULT clock_timestamp())"
    )

    @contextmanager
    def opened(files: dict[str, tuple[str, bytes]]) -> Iterator[Chain]:
        api = create_app(chain_settings(database_url, tmp_path / "store"))
        with serving(files) as (port, _), selector_client(api, base_url=PUBLIC) as client:
            running = Chain(world, client, who, port, tmp_path)
            try:
                yield running
            finally:
                running.kill(*list(running.workers))

    return opened


def test_fifty_sources_are_reckoned_released_and_cancelled(chain: Callable[..., Any]) -> None:
    files = the_sources(40, 6)
    assert len(files) == 50
    with chain(files) as running:
        world = running.world
        sources = [world.entry(url=f"http://{address}") for address in files]
        batch = running.made(sources)
        running.start("w1", hang=2)
        running.start("w2", hang=4 * UNITS + 2)  # in its fifth document

        # prepared: 46 reckoned, four failed, each with its reason, and no model asked
        shown = running.comes_to(batch, "ready")
        assert shown["counts"] == dict.fromkeys(shown["counts"], 0) | {"prepared": 46, "failed": 4}
        failed = running.shown(batch, state="failed")["items"]
        addresses = list(files)
        assert {addresses[item["position"] - 1].split("/")[1]: item["code"] for item in failed} == ILL
        assert shown["estimate"]["sources_without"] == 0
        assert 0 < shown["estimate"]["expected_tokens"] < shown["estimate"]["unfavourable_tokens"]
        assert running.one("SELECT count(*) FROM asked") == 0
        assert running.one("SELECT count(*) FROM llm_usage") == 0

        # released; a worker dies in the midst of a document, and after the tenth the batch is cancelled,
        # while the other worker reads one its model never answers for
        cap = running.released(batch)
        hung = running.dies_reading("w1")
        done = "SELECT count(*) FROM batch_item WHERE state = 'done'"
        running.until(
            lambda: running.one(done) >= 10 and running.hangs("w2"), "the tenth document, and w2 to hang"
        )
        under_way = running.one("SELECT id FROM job WHERE lease_owner = 'w2' AND status = 'running'")
        assert act(running.client, batch, "cancel", running.who).status_code == 200
        cancelled_at = running.one("SELECT clock_timestamp()")
        by_then = running.one(done)

        # what was under way is stopped - w2's would never end by itself -, the others are left
        ended_all = "SELECT bool_and(state = ANY(%s)) FROM batch_item"
        running.until(lambda: running.one(ended_all, list(ENDED)), "each source at its end")
        shown = running.comes_to(batch, "cancelled")
        assert running.one("SELECT status FROM job WHERE id = %s", under_way) == "cancelled"
        read = shown["counts"]["done"]
        assert 10 <= by_then <= read <= by_then + JOBS_AT_ONCE < 46
        assert (shown["counts"]["failed"], shown["counts"]["skipped"]) == (4, 46 - read)
        spent = running.within(batch, cap)
        assert running.one("SELECT sum(charged_tokens) FROM llm_usage") == spent
        assert set(running.asked_twice()) <= {hung}  # not even that where the cancel came before its turn
        assert 1 <= running.documents() - read <= JOBS_AT_ONCE

        # nothing starts any more, not by one more beat either
        running.kill(*list(running.workers))
        run_beat(world)
        assert running.one("SELECT count(*) FROM job WHERE created_at > %s", cancelled_at) == 0


def test_the_same_sources_once_more_are_read_to_the_end_and_none_twice(chain: Callable[..., Any]) -> None:
    files = the_sources(10, 1)
    with chain(files) as running:
        sources = [running.world.entry(url=f"http://{address}") for address in files]
        running.start("w1")
        running.start("w2")

        # its cap reached half way a batch is held; it is given up there
        first = running.made(sources)
        shown = running.comes_to(first, "ready")
        cap = running.released(first, shown["proposal"]["tokens"] // 2)
        shown = running.comes_to(first, "held")
        read = shown["counts"]["done"]
        assert shown["held_code"] == "cap_reached"
        assert 0 < read < 11
        running.within(first, cap)
        assert act(running.client, first, "cancel", running.who).status_code == 200
        half_read = running.documents() - read

        # the next one leaves what is read as it is, fails at the same four, and reads the others to its end
        second = running.made(sources)
        shown = running.comes_to(second, "ready")
        assert (shown["counts"]["skipped"], shown["counts"]["failed"]) == (read, 4)
        cap = running.released(second)
        shown = running.comes_to(second, "done")
        expected = {"done": 11 - read, "skipped": read, "failed": 4}
        assert shown["counts"] == dict.fromkeys(shown["counts"], 0) | expected
        running.within(second, cap)
        # one document for each source; beside them only those the first left half read, begun anew
        assert running.one("SELECT count(DISTINCT conversion_id) FROM document") == 11
        assert running.documents() == 11 + half_read


def test_a_worker_gone_changes_nothing_in_the_end(chain: Callable[..., Any]) -> None:
    files = the_sources(5, 1, ill=False)
    with chain(files) as running:
        batch = running.made([running.world.entry(url=f"http://{address}") for address in files])
        running.start("w1", hang=2)
        running.start("w2")
        running.comes_to(batch, "ready")
        cap = running.released(batch)

        hung = running.dies_reading("w1")
        shown = running.comes_to(batch, "done")

        assert shown["counts"]["done"] == len(files) == running.documents()
        for table in ("extraction_unit", "statement"):  # each unit once, with what it says
            found = running.world.rows(
                f"SELECT count(*) AS n FROM {table} GROUP BY document_id"  # noqa: S608 - the two above
            )
            assert [row["n"] for row in found] == [UNITS] * len(files)
        # the one question it waited for is asked again; both are paid for, the lost one by its reservation
        assert running.asked_twice() == [hung]
        assert running.one("SELECT count(*) FROM llm_usage") == running.one("SELECT count(*) FROM asked")
        assert running.one("SELECT count(*) FROM llm_usage WHERE estimated") == 1
        running.within(batch, cap)


def test_a_worker_ends_with_the_test_that_started_it(chain: Callable[..., Any]) -> None:
    with chain({}) as running:
        running.start("w1")
        process = running.workers["w1"]
        log_file = running.folder / "w1.log"
        process.stdin.close()

        assert process.wait(AT_MOST_S) == 1
        assert "the test is gone" in log_file.read_text("utf-8")


def test_a_failure_shows_where_it_broke_and_neither_a_secret_nor_a_wording() -> None:
    said = """2026-01-01 10:00:00,123 | WARNING  | app.jobs.worker | - | job 1 failed at postgresql://a:geheim@h/x
Traceback (most recent call last):
  File "C:/x/units.py", line 7, in mark_unit
    text = "Die Lernenden messen den Schall."
psycopg.errors.CheckViolation: DETAIL: Die Lernenden messen den Schall.
app.db.units.UnitError: Die Lernenden messen den Schall.
Die Lernenden messen den Schall."""

    shown = told(said, ["postgresql://a:geheim@h/x", "geheim"])

    assert shown.splitlines() == [
        "2026-01-01 10:00:00,123 | WARNING  | app.jobs.worker | - | job 1 failed at <secret>",
        '  File "C:/x/units.py", line 7, in mark_unit',
        "psycopg.errors.CheckViolation",
        "app.db.units.UnitError",
    ]
