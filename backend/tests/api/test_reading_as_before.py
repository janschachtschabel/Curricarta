"""What the owner of a document and the editors read of it is, to the letter, what they read before other
accounts were let in (plan M4v A2): their answers held against ``reading_as_before.json``, which the image
before gave of the same document (``CURRICARTA_WRITE_READING=1`` writes it anew: only where an answer to them
is meant to change)."""

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.api.interpreted import BASE, editor
from tests.api.test_documents import PUBLIC, url
from tests.api.whole_document import Whole, a_whole_document
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["editor", "url"]  # the fixtures, shared

HELD = Path(__file__).with_name("reading_as_before.json")
AT = "/api/v1/documents/{document}"
PATHS = [
    AT, "/api/v1/documents", f"{AT}/tree", f"{AT}/rules", f"{AT}/assessments", f"{AT}/specifications",
    f"{AT}/blocks?page=1", f"{AT}/kern.ttl", f"{AT}/concepts.ttl", f"{AT}/occupations", f"{AT}/runs",
    f"{AT}/units", f"{AT}/findings", f"{AT}/interpretation", f"{AT}/interpretation/next?kind=unreviewed",
    f"{AT}/interpretation/statements/{{statement}}", f"{AT}/interpretation/nodes/{{node}}",
    "/api/v1/concepts?q=Konzept&document_id={document}",
]  # fmt: skip
# what the answers tell besides since then
ADDED = frozenset(
    {
        "wording",
        "may_edit",
        "origin_url",
        "published_at",
        "may_withdraw",
        "checked_run",
        "at_odds",
        "superseded",
        "newer_revision",
        "current",
    }
)
# lists in the order of their rows' ids, which a new document has others of
BY_ID = frozenset({"anchors", "links"})
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[0-9.]*(Z|\+00:00)?")


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(
        database_url=url, storage_dir=tmp_path, interpretation_enabled=True, iri_base=BASE
    )
    with selector_client(create_app(settings), base_url=PUBLIC) as opened:
        yield opened


def told(client: TestClient, whole: Whole, header: dict[str, str]) -> dict[str, Any]:
    """Each answer with the rows' names in place of their ids, and no times."""
    named = whole.named()
    at = {"document": whole.document, "statement": whole.rows["statement"], "node": whole.rows["node"]}

    def plain(text: str) -> str:
        return _TIME.sub("<time>", _ID.sub(lambda found: f"<{named.get(found[0], 'another')}>", text))

    answers: dict[str, Any] = {}
    for path in PATHS:
        answer = client.get(path.format(**at), headers=header)
        text = plain(answer.text)
        turtle = answer.headers["content-type"].startswith("text/turtle")
        body = sorted(text.splitlines()) if turtle else _ordered(json.loads(text))
        answers[path] = [answer.status_code, body]
    return answers


def _ordered(value: Any, name: str = "") -> Any:
    if isinstance(value, dict):
        return {key: _ordered(each, key) for key, each in value.items() if key not in ADDED}
    if isinstance(value, list):
        rows = [_ordered(each) for each in value]
        return sorted(rows, key=json.dumps) if name in BY_ID else rows
    return value


def test_the_owner_and_the_editors_read_as_before(
    client: TestClient, url: str, editor: dict[str, str]
) -> None:
    whole = a_whole_document(url)

    owners = told(client, whole, whole.header)
    editors = told(client, whole, editor)

    # the editors' only where they are told more or less than the owner
    found = {
        "owner": owners,
        "editor": {path: told for path, told in editors.items() if told != owners[path]},
    }

    if os.environ.get("CURRICARTA_WRITE_READING"):
        HELD.write_text(
            json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
    before = json.loads(HELD.read_text(encoding="utf-8"))
    assert list(found["editor"]) == list(before["editor"])
    for reader, answers in before.items():
        for path, answer in answers.items():
            assert found[reader][path] == answer, (reader, path)
    assert {status for answers in (owners, editors) for status, _ in answers.values()} == {200}
