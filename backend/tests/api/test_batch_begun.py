"""What a batch says of a source another document of whose conversion is read in part or just being read
(plan M4v B4): the first is paid for again, the second is not."""

from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.api.batch_client import Editor, act, an_editor, client_for, detail, run_beat
from tests.batches.made import World
from tests.support import seed_account

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def beside(world: World, first: UUID, *expected: int) -> UUID:
    """A batch ready for its release whose last source is the first of ``first``, by its conversion too."""
    again = world.prepared(*expected, state="ready")
    source, conversion = (world.item(first)[name] for name in ("source_id", "conversion_id"))
    world.set_item(again, len(expected), source_id=source, conversion_id=conversion)
    return again


def test_a_source_begun_before_says_so_before_it_is_paid_for_again(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    first = world.prepared(100, state="held", held_code="cap_reached", cap_tokens=50)
    document = world.document(first)
    world.set_item(first, document_id=document)
    world.read_in_part(document, 10, 9)
    assert act(client, first, "cancel", who).status_code == 200
    run_beat(world)
    source, conversion = (world.item(first)[name] for name in ("source_id", "conversion_id"))
    again = world.prepared(100, 100, state="ready")
    world.set_item(again, 1, source_id=source, conversion_id=conversion)

    [begun, fresh] = detail(client, again, who)["items"]

    assert (begun["note"], begun["begun_document_id"]) == ("begun_before", str(document))
    assert (begun["document_id"], begun["code"]) == (None, None)
    assert (fresh["note"], fresh["begun_document_id"]) == (None, None)
    # its own batch's source goes on with that document, and is told as before
    [own] = detail(client, first, who)["items"]
    assert (own["document_id"], own["note"]) == (str(document), None)
    # nothing was paid for of one no unit was cut of, and one at its end is not paid for
    world.rows("DELETE FROM extraction_unit")
    world.rows("DELETE FROM extraction_run")
    assert detail(client, again, who)["items"][0]["note"] is None


def test_the_estimate_counts_the_sources_begun_before_whatever_page_is_shown(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    first = world.prepared(100, state="cancelled")
    world.read_in_part(world.document(first), 10, 9)
    again = beside(world, first, 100, 100, 100)

    page = detail(client, again, who, limit=1)

    assert [one["note"] for one in page["items"]] == [None]
    assert page["estimate"]["sources_begun_before"] == 1
    assert detail(client, again, who, state="failed")["estimate"]["sources_begun_before"] == 1
    # one that ended is not paid for any more
    world.set_item(again, 3, state="failed", code="extraction_failed")
    assert detail(client, again, who)["estimate"]["sources_begun_before"] == 0


def test_a_document_another_batch_is_reading_is_not_paid_for_again(
    client: TestClient, editor: Editor
) -> None:
    world, _ = editor
    world.quota(None)
    first = world.prepared(100, state="running", cap_tokens=1_000)
    run_beat(world)
    assert world.states(first) == [("extracting", None)]
    document = world.item(first)["document_id"]
    again = beside(world, first, 100)
    other, theirs = seed_account(world.url, "Zweite", ["redaktion"])  # whosever batch it is
    world.quota(None, who=other)
    world.rows("UPDATE batch SET account_id = %s WHERE id = %s", other, again)

    def told() -> tuple[str | None, str | None, int]:
        found = detail(client, again, theirs)
        [item] = found["items"]
        return item["note"], item["begun_document_id"], found["estimate"]["sources_begun_before"]

    assert told() == ("being_read", str(document), 0)
    world.read_in_part(document, 10, 9)
    assert told() == ("being_read", str(document), 0)
    # and what the note says comes true: once it is read, the source is skipped
    world.read(document)
    assert told() == (None, None, 0)
    world.rows("UPDATE job SET status = 'done', finished_at = now() WHERE kind = 'batch.extract'")
    world.rows("UPDATE batch SET state = 'running', cap_tokens = 1000, released_for ="
               " (SELECT released_for FROM batch WHERE id = %s) WHERE id = %s", first, again)  # fmt: skip
    run_beat(world)  # the first batch's source is done
    run_beat(world)
    assert world.states(again) == [("skipped", "has_document")]


def test_a_document_its_payer_has_read_by_hand_is_not_paid_for_again(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    first = world.prepared(100, state="cancelled")
    document = world.document(first)
    world.read_in_part(document, 10, 9)
    again = beside(world, first, 100)
    lane = f"account:{world.who}"
    world.rows("INSERT INTO job_lane (lane) VALUES (%s) ON CONFLICT DO NOTHING", lane)
    world.rows(
        "INSERT INTO job (id, kind, lane, payload, unique_key)"
        " VALUES (gen_random_uuid(), 'extract.run', %s, %s, %s)",
        lane,
        Jsonb({"document_id": str(document)}),
        f"extract.run:{document}",
    )

    assert detail(client, again, who)["items"][0]["note"] == "being_read"
    # what another account has read by hand holds no batch up: it makes a document of its own
    other, theirs = seed_account(world.url, "Zweite", ["redaktion"])
    world.rows("UPDATE batch SET account_id = %s WHERE id = %s", other, again)
    assert detail(client, again, theirs)["items"][0]["note"] == "begun_before"
