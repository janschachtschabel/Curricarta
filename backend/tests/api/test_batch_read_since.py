"""Nobody is asked to pay for a source whose conversion somebody else has read since (plan M4v B7): the
estimate leaves out what the beat would skip, and says how many those are."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import (
    PRICE,
    Editor,
    act,
    an_editor,
    client_for,
    detail,
    extractions,
    refused,
    release,
    run_beat,
)

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_the_estimate_leaves_out_what_was_read_since(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 300, 500, room=50, state="ready")
    shown = detail(client, batch, who)
    assert (shown["estimate"]["sources_read_since"], shown["proposal"]["tokens"]) == (0, 1850)

    document = world.document(batch, 3)
    world.read_in_part(document, 10, 9)
    assert detail(client, batch, who)["proposal"] == shown["proposal"]  # begun is not read
    world.read(document)
    found = detail(client, batch, who, limit=1)

    assert found["estimate"] == {
        "expected_tokens": 400,
        "unfavourable_tokens": 800,
        "sources_without": 0,
        "sources_begun_before": 0,
        "sources_read_since": 1,
    }
    assert found["proposal"] == {"tokens": 850, "rest_tokens": 850, "price": PRICE}


def test_what_was_consented_to_holds_where_less_is_left(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 300, state="ready")
    shown = detail(client, batch, who)["proposal"]
    document = world.document(batch, 1, read=True)

    # up to a cap that holds what is left, and no more than it; the smaller source would be the least
    refusal = release(client, batch, who, 299, shown_rest_tokens=shown["rest_tokens"])
    assert refused(refusal) == (422, "cap_too_low")
    assert refusal.json()["details"] == {"least_tokens": 300}
    answer = release(client, batch, who, 300, shown_rest_tokens=shown["rest_tokens"])

    assert (answer.status_code, answer.json()["state"]) == (200, "running")
    run_beat(world)
    assert extractions(world) == 1
    run_beat(world)
    # one is read, the other skipped for the document there is, which it names
    [skipped, reading] = detail(client, batch, who)["items"]
    assert (skipped["state"], skipped["code"], skipped["document_id"]) == (
        "skipped",
        "has_document",
        str(document),
    )
    assert reading["state"] == "extracting"


def test_figures_of_another_price_do_not_count_once_the_source_is_read(
    client: TestClient, editor: Editor
) -> None:
    # a source without figures, or with older ones, holds nobody up any more
    world, who = editor
    batch = world.prepared(100, 100, 100, state="ready")
    world.set_item(batch, 1, reckoned_for="older", price="older")
    world.set_item(batch, 2, reckoned_for=None, expected_tokens=None)
    assert detail(client, batch, who)["proposal"] is None

    for position in (1, 2):
        world.document(batch, position, read=True)
    found = detail(client, batch, who)

    assert found["proposal"] == {"tokens": 200, "rest_tokens": 200, "price": PRICE}
    assert (found["estimate"]["sources_without"], found["estimate"]["sources_read_since"]) == (0, 2)


@pytest.mark.parametrize("state", ["ready", "held"])
def test_a_batch_with_nothing_left_to_pay_ends_by_itself(
    client: TestClient, editor: Editor, state: str
) -> None:
    world, who = editor
    held: dict[str, Any] = {"held_code": "cap_reached", "cap_tokens": 5} if state == "held" else {}
    batch = world.prepared(100, 100, state=state, **held)
    shown = detail(client, batch, who)["proposal"]
    documents = [world.document(batch, position, read=True) for position in (1, 2)]

    found = detail(client, batch, who)
    assert (found["proposal"], found["waits_for"]["code"]) == (None, "nothing_to_read")
    assert (found["estimate"]["expected_tokens"], found["estimate"]["sources_read_since"]) == (0, 2)
    # consented to all the same: nothing is spent, and the batch needs no consent
    answer = release(client, batch, who, 200, shown_rest_tokens=shown["rest_tokens"], price=shown["price"])
    assert refused(answer) == (409, "nothing_to_read")
    run_beat(world)

    ended = detail(client, batch, who)
    assert (ended["state"], ended["counts"]["skipped"], extractions(world)) == ("done", 2, 0)
    assert [item["document_id"] for item in ended["items"]] == [str(document) for document in documents]
    # what a retry takes up is what failed: none of them
    assert refused(act(client, batch, "retry", who)) == (409, "nothing_to_retry")


def test_a_batch_waits_for_its_consent_while_anything_is_to_be_paid(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="ready")
    world.document(batch, 1, read=True)

    run_beat(world)

    assert (world.state(batch), world.states(batch)) == ("ready", [("prepared", None)] * 2)
    assert detail(client, batch, who)["estimate"]["sources_read_since"] == 1


def test_a_document_gone_again_is_to_be_paid_for_again(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 300, state="ready")
    document = world.document(batch, 2, read=True)
    shown = detail(client, batch, who)["proposal"]
    world.rows("DELETE FROM extraction_run WHERE document_id = %s", document)

    answer = release(client, batch, who, 800, shown_rest_tokens=shown["rest_tokens"])

    assert refused(answer) == (409, "figures_changed")
