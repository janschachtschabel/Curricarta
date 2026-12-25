"""A frozen document published to every account and taken back (app/api/publication.py; plan M4v A4): by the
editors alone, never an import from MEM-Schule, and one of an account's own entry by that account alone."""

import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.db.publications import _PUBLISH, _WITHDRAW
from app.db.source_queries import Reader
from tests.api.interpreted import BASE, editor, stranger
from tests.api.test_documents import PUBLIC, a_conversion, an_account, hidden_from_its_owner, rows, url
from tests.api.test_sources_edit import until_waiting
from tests.db.l1 import add_document, frozen_document, publish
from tests.support import lock_held, make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["editor", "stranger", "url"]  # the fixtures, shared

type Header = dict[str, str]
ACCOUNTS = {"audience": "accounts"}
AUDITED = "SELECT action, subject, details FROM audit_log WHERE action LIKE 'document.%%' ORDER BY at, id"


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(database_url=url, storage_dir=tmp_path, iri_base=BASE)
    with selector_client(create_app(settings), base_url=PUBLIC) as opened:
        yield opened


def at(document: UUID | str) -> str:
    return f"/api/v1/documents/{document}/publication"


def a_frozen(
    url: str, owner: UUID, *, ownerless: bool = True, digest: bytes = b"\x01" * 32, **columns: Any
) -> UUID:
    """A frozen document of ``owner``'s, of an entry of no account or of theirs."""
    made = a_conversion(url, owner, digest)
    with psycopg.connect(url, autocommit=True) as connection:
        document = frozen_document(connection, made, title="Lehrplan", **columns)
    if ownerless:
        hidden_from_its_owner(url, str(document))
    return document


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]


def published(url: str) -> list[UUID]:
    return [row[0] for row in rows(url, "SELECT document_id FROM publication")]


def test_an_editor_publishes_a_frozen_document_for_the_accounts(
    client: TestClient, url: str, editor: Header, stranger: Header
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    path = f"/api/v1/documents/{document}"
    assert client.get(path, headers=editor).json()["published_at"] is None
    assert refused(client.get(path, headers=stranger)) == (404, "no_document")

    first = client.put(at(document), headers=editor, json=ACCOUNTS)
    again = client.put(at(document), headers=editor, json=ACCOUNTS)

    assert (first.status_code, first.json()["id"], again.status_code) == (200, str(document), 200), first.text
    assert first.json()["published_at"] is not None
    assert again.json() == first.json()  # asked again it is the same publication, of the same moment
    read = client.get(path, headers=stranger)
    assert (read.status_code, read.json()["published_at"]) == (200, first.json()["published_at"])
    # the rights its wording stood under then, once: nothing was done the second time
    said = {"audience": "accounts", "rights_status": "unklar"}
    assert rows(url, AUDITED) == [("document.publish", f"document:{document}", said)]
    by = rows(url, "SELECT a.name FROM publication p JOIN account a ON a.id = p.published_by")
    assert by == [("Redaktion",)]


def test_an_owner_alone_publishes_nothing(client: TestClient, url: str, stranger: Header) -> None:
    owner, header = an_account(url)
    mine = a_frozen(url, owner, ownerless=False)
    shown = a_frozen(url, owner, digest=b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, shown)

    assert refused(client.put(at(mine), headers=header, json=ACCOUNTS)) == (403, "not_editor")
    asked: list[tuple[str, dict[str, Any]]] = [("PUT", {"json": ACCOUNTS}), ("DELETE", {})]
    for method, body in asked:
        # to who does not read it, it is none; who reads it alone is told so
        assert refused(client.request(method, at(mine), headers=stranger, **body)) == (404, "no_document")
        assert refused(client.request(method, at(uuid4()), headers=stranger, **body)) == (404, "no_document")
        read_only = client.request(method, at(shown), headers=stranger, **body)
        assert refused(read_only) == (403, "not_yours_to_edit")

    assert published(url) == [shown]
    assert rows(url, AUDITED) == []


def test_a_draft_is_not_published(client: TestClient, url: str, editor: Header) -> None:
    owner, _ = an_account(url)
    made = a_conversion(url, owner)
    with psycopg.connect(url, autocommit=True) as connection:
        draft = add_document(connection, made)
    hidden_from_its_owner(url, str(draft))

    assert refused(client.put(at(draft), headers=editor, json=ACCOUNTS)) == (409, "not_frozen")
    assert refused(client.put(at(uuid4()), headers=editor, json=ACCOUNTS)) == (404, "no_document")
    assert (published(url), rows(url, AUDITED)) == ([], [])


def test_an_import_is_not_published(client: TestClient, url: str, editor: Header) -> None:
    owner, _ = an_account(url)
    imported = a_frozen(url, owner, mem_iri="https://example.org/mem/plan-1")

    assert refused(client.put(at(imported), headers=editor, json=ACCOUNTS)) == (409, "mem_not_published")
    assert (published(url), rows(url, AUDITED)) == ([], [])


@pytest.mark.parametrize("role", ["redaktion", "admin"])
def test_another_account_s_upload_is_not_published(client: TestClient, url: str, role: str) -> None:
    owner, _ = an_account(url)
    other, header = an_account(url, "Andere", (role,))
    upload = a_frozen(url, owner, ownerless=False)
    # nor by whom a document was made of it: whose the entry is counts, not whose the document
    [(source, conversion)] = rows(url, "SELECT source_id, conversion_id FROM document")
    with psycopg.connect(url, autocommit=True) as connection:
        made = frozen_document(connection, {"source": source, "conversion": conversion, "owner": other})

    for document in (upload, made):
        assert refused(client.put(at(document), headers=header, json=ACCOUNTS)) == (409, "private_entry")

    assert (published(url), rows(url, AUDITED)) == ([], [])


def test_the_statement_itself_leaves_another_account_s_entry(url: str) -> None:
    # the condition stands in the INSERT: nothing is written that only a rollback would take away
    owner, _ = an_account(url)
    upload = a_frozen(url, owner, ownerless=False)
    editor, _ = an_account(url, "Andere", ("redaktion",))

    with psycopg.connect(url) as connection:
        found = connection.execute(
            _PUBLISH, Reader(editor, sees_all=True).binds() | {"document": upload, "seen": None}
        )
        assert found.fetchall() == [(False, True, "unklar", False)]
        assert connection.execute("SELECT count(*) FROM publication").fetchone() == (0,)
        connection.execute("UPDATE source SET owner_id = NULL")
        found = connection.execute(
            _PUBLISH, Reader(editor, sees_all=True).binds() | {"document": upload, "seen": "amtlich"}
        )
        assert found.fetchall() == [(True, False, "unklar", False)]
        assert connection.execute("SELECT count(*) FROM publication").fetchone() == (0,)


def test_an_editor_publishes_their_own_upload(
    client: TestClient, url: str, editor: Header, stranger: Header
) -> None:
    owner, header = an_account(url, "Eigene", ("nutzer", "redaktion"))
    mine = a_frozen(url, owner, ownerless=False)

    assert client.put(at(mine), headers=header, json=ACCOUNTS).status_code == 200

    assert client.get(f"/api/v1/documents/{mine}", headers=stranger).status_code == 200
    # published already, it is still the owner's to publish; to take it back is every editor's
    assert refused(client.put(at(mine), headers=editor, json=ACCOUNTS)) == (409, "private_entry")
    assert client.delete(at(mine), headers=editor).status_code == 204
    assert published(url) == []


def test_a_withdrawal_takes_it_from_the_next_answer(
    client: TestClient, url: str, editor: Header, stranger: Header
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    client.put(at(document), headers=editor, json=ACCOUNTS)
    with psycopg.connect(url, autocommit=True) as connection:  # cleared since: the audit says when
        connection.execute("UPDATE source SET rights_status = 'amtlich', rights_evidence = 'Amtsblatt'")
    paths = [f"/api/v1/documents/{document}{part}" for part in ("", "/tree", "/rules", "/kern.ttl")]
    assert [client.get(path, headers=stranger).status_code for path in paths] == [200] * 4

    first = client.delete(at(document), headers=editor)
    again = client.delete(at(document), headers=editor)

    assert (first.status_code, first.content, again.status_code) == (204, b"", 204)
    assert [refused(client.get(path, headers=stranger)) for path in paths] == [(404, "no_document")] * 4
    assert client.get("/api/v1/documents", headers=stranger).json() == []
    assert client.get(paths[0], headers=editor).json()["published_at"] is None
    assert [(action, details["rights_status"]) for action, _, details in rows(url, AUDITED)] == [
        ("document.publish", "unklar"), ("document.withdraw", "amtlich"),
    ]  # fmt: skip
    assert client.put(at(document), headers=editor, json=ACCOUNTS).status_code == 200  # and anew


def test_an_owner_takes_their_own_back_without_the_editor_s_role(
    client: TestClient, url: str, stranger: Header
) -> None:
    # published while they were an editor: to take it back shows less, and needs the role no more
    owner, header = an_account(url)
    mine = a_frozen(url, owner, ownerless=False)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, mine)
    assert client.get(f"/api/v1/documents/{mine}", headers=stranger).status_code == 200

    answers = [client.delete(at(mine), headers=header) for _ in range(2)]

    assert [answer.status_code for answer in answers] == [204, 204], answers[0].text
    assert refused(client.get(f"/api/v1/documents/{mine}", headers=stranger)) == (404, "no_document")
    said = {"audience": "accounts", "rights_status": "unklar"}
    assert rows(url, AUDITED) == [("document.withdraw", f"document:{mine}", said)]
    assert rows(url, "SELECT actor_id FROM audit_log WHERE action = 'document.withdraw'") == [(owner,)]


@pytest.mark.parametrize("entry_of", ["nobody", "another"])
def test_an_owner_takes_none_back_whose_entry_is_not_theirs(
    client: TestClient, url: str, entry_of: str
) -> None:
    owner, header = an_account(url)
    document = a_frozen(url, owner)
    other, _ = an_account(url, "Andere")
    with psycopg.connect(url, autocommit=True) as connection:
        if entry_of == "another":
            connection.execute("UPDATE source SET owner_id = %s", (other,))
        publish(connection, document)

    assert refused(client.delete(at(document), headers=header)) == (403, "not_editor")

    assert (published(url), rows(url, AUDITED)) == ([document], [])


def test_the_entry_s_owner_takes_back_another_s_document_of_it(client: TestClient, url: str) -> None:
    # it is their file that is shown; more than to take that back is not theirs
    owner, header = an_account(url)
    a_frozen(url, owner, ownerless=False)
    other, _ = an_account(url, "Andere", ("redaktion",))
    [(source, conversion)] = rows(url, "SELECT source_id, conversion_id FROM document")
    with psycopg.connect(url, autocommit=True) as connection:
        made = frozen_document(connection, {"source": source, "conversion": conversion, "owner": other})
        publish(connection, made)
    path = f"/api/v1/documents/{made}"
    told = client.get(path, headers=header).json()
    [listed] = client.get("/api/v1/documents/page", headers=header, params={"published": True}).json()[
        "entries"
    ]
    assert told["may_withdraw"] is listed["may_withdraw"] is True
    assert (told["own"], told["may_edit"]) == (False, False)
    for answer in (
        client.put(at(made), headers=header, json=ACCOUNTS),
        client.patch(path, headers=header, json={"title": "Neu"}),
        client.delete(path, headers=header),
    ):
        assert refused(answer) == (403, "not_yours_to_edit")
    assert published(url) == [made]

    assert client.delete(at(made), headers=header).status_code == 204

    assert published(url) == []
    assert rows(url, "SELECT actor_id FROM audit_log WHERE action = 'document.withdraw'") == [(owner,)]
    # and it is none to them any more, as to every other account
    assert refused(client.delete(at(made), headers=header)) == (404, "no_document")


def test_the_statement_itself_leaves_what_is_not_theirs_to_take_back(url: str) -> None:
    # as above: who owns the document alone, and who owns neither, takes no row for a rollback to bring back
    owner, _ = an_account(url)
    document = a_frozen(url, owner, ownerless=False)
    other, _ = an_account(url, "Andere")
    neither, _ = an_account(url, "Fremd")
    with psycopg.connect(url) as connection:
        publish(connection, document)
        connection.execute("UPDATE source SET owner_id = %s", (other,))

        for account in (owner, neither):
            found = connection.execute(
                _WITHDRAW, Reader(account, sees_all=False).binds() | {"document": document}
            )
            assert found.fetchall() == [(False, "unklar", False)]
        assert connection.execute("SELECT count(*) FROM publication").fetchone() == (1,)


def test_an_entry_taken_from_its_owner_meanwhile_is_no_more_theirs(url: str, tmp_path: Path) -> None:
    owner, header = an_account(url)
    document = a_frozen(url, owner, ownerless=False)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, document)
    answers: list[Any] = []

    def send() -> None:
        app = create_app(make_settings(database_url=url, storage_dir=tmp_path))
        with selector_client(app, base_url=PUBLIC) as client:
            answers.append(client.delete(at(document), headers=header))

    sending = threading.Thread(target=send)
    with psycopg.connect(url) as connection:
        connection.execute("UPDATE source SET owner_id = NULL")
        sending.start()
        until_waiting(url, 1)
    sending.join(30)

    assert refused(answers[0]) == (403, "not_editor"), answers[0].text
    assert (published(url), rows(url, AUDITED)) == ([document], [])


def test_a_closed_account_takes_nothing_back(client: TestClient, url: str) -> None:
    owner, header = an_account(url)
    mine = a_frozen(url, owner, ownerless=False)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, mine)
        connection.execute("UPDATE account SET disabled_at = now() WHERE id = %s", (owner,))

    assert client.delete(at(mine), headers=header).status_code == 401

    assert (published(url), rows(url, AUDITED)) == ([mine], [])


def test_a_draft_deleted_while_it_is_being_published_is_none(
    url: str, tmp_path: Path, editor: Header
) -> None:
    owner, _ = an_account(url)
    with psycopg.connect(url, autocommit=True) as connection:
        draft = add_document(connection, a_conversion(url, owner))
    hidden_from_its_owner(url, str(draft))
    answers: list[Any] = []

    def send() -> None:
        app = create_app(make_settings(database_url=url, storage_dir=tmp_path))
        with selector_client(app, base_url=PUBLIC) as client:
            answers.append(client.put(at(draft), headers=editor, json=ACCOUNTS))

    sending = threading.Thread(target=send)
    with psycopg.connect(url) as connection:  # the entry held: the request read the draft, and waits for it
        connection.execute("SELECT FROM source FOR UPDATE")
        sending.start()
        until_waiting(url, 1)
        connection.execute("DELETE FROM document WHERE id = %s", (draft,))
    sending.join(30)

    assert refused(answers[0]) == (404, "no_document"), answers[0].text
    assert (published(url), rows(url, AUDITED)) == ([], [])


def test_it_is_published_under_the_rights_the_editor_was_shown_or_not_at_all(
    client: TestClient, url: str, editor: Header
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    with psycopg.connect(url, autocommit=True) as connection:  # the entry's since, not the document's copy
        connection.execute("UPDATE source SET rights_status = 'amtlich', rights_evidence = 'Amtsblatt'")

    stale = client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": "unklar"})
    assert refused(stale) == (409, "rights_changed")
    assert (published(url), rows(url, AUDITED)) == ([], [])

    answer = client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": "amtlich"})
    assert answer.status_code == 200, answer.text
    said = {"audience": "accounts", "rights_status": "amtlich"}
    assert rows(url, AUDITED) == [("document.publish", f"document:{document}", said)]
    # published already, what the editor was shown is as wrong as before; without it nothing is asked
    stale = client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": "unklar"})
    assert refused(stale) == (409, "rights_changed")
    unasked = client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": None})
    assert unasked.status_code == 200
    unknown = client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": "frei"})
    assert refused(unknown) == (422, "validation_failed")


def test_rights_changed_while_it_is_being_published_are_seen(
    url: str, tmp_path: Path, editor: Header
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    answers: list[Any] = []

    def send() -> None:
        app = create_app(make_settings(database_url=url, storage_dir=tmp_path))
        with selector_client(app, base_url=PUBLIC) as client:
            answers.append(
                client.put(at(document), headers=editor, json=ACCOUNTS | {"rights_status": "unklar"})
            )

    sending = threading.Thread(target=send)
    with psycopg.connect(url) as connection:
        connection.execute("UPDATE source SET rights_status = 'geschuetzt', rights_evidence = 'Impressum'")
        sending.start()
        until_waiting(url, 1)
    sending.join(30)

    assert refused(answers[0]) == (409, "rights_changed"), answers[0].text
    assert (published(url), rows(url, AUDITED)) == ([], [])


@pytest.mark.parametrize("entry_of", ["theirs", "nobody", "another"])
@pytest.mark.parametrize("who", ["owner", "editor", "stranger", "entry's owner"])
def test_a_document_says_whether_its_reader_may_take_it_back(
    client: TestClient, url: str, editor: Header, stranger: Header, who: str, entry_of: str
) -> None:
    owner, header = an_account(url)
    document = a_frozen(url, owner, ownerless=entry_of == "nobody")
    other, others = an_account(url, "Andere")
    if entry_of == "another":
        with psycopg.connect(url, autocommit=True) as connection:
            connection.execute("UPDATE source SET owner_id = %s", (other,))
    elsewhere = a_frozen(url, other, digest=b"\x02" * 32)  # another's publication makes this one none
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, elsewhere)
    asking = {"owner": header, "editor": editor, "stranger": stranger, "entry's owner": others}[who]
    path = f"/api/v1/documents/{document}"
    unpublished = client.get(path, headers=asking)
    assert unpublished.json().get("may_withdraw", False) is False  # nothing to take back
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, document)

    told = client.get(path, headers=asking).json()["may_withdraw"]
    entries = client.get("/api/v1/documents/page", headers=asking).json()["entries"]
    [listed] = [entry for entry in entries if entry["id"] == str(document)]
    answer = client.delete(at(document), headers=asking)

    # as the route does: no second rule
    assert told is listed["may_withdraw"] is (answer.status_code == 204) is (document not in published(url))
    assert told is (who == "editor" or (who, entry_of) in {("owner", "theirs"), ("entry's owner", "another")})


def test_a_later_revision_is_not_published_with_the_one_before(
    client: TestClient, url: str, editor: Header, stranger: Header
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    client.put(at(document), headers=editor, json=ACCOUNTS)

    copied = client.post(f"/api/v1/documents/{document}/draft-copy", headers=editor)

    assert (copied.status_code, copied.json()["published_at"]) == (201, None), copied.text
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET frozen_at = now() WHERE id = %s", (copied.json()["id"],))
    assert refused(client.get(f"/api/v1/documents/{copied.json()['id']}", headers=stranger)) == (
        404, "no_document",
    )  # fmt: skip
    assert client.get(f"/api/v1/documents/{document}", headers=stranger).status_code == 200


@pytest.mark.parametrize(
    "body", [None, {}, {"audience": "public"}, ACCOUNTS | {"wording": "full"}],
    ids=["none", "empty", "public", "more"],
)  # fmt: skip
def test_the_accounts_are_the_only_audience(
    client: TestClient, url: str, editor: Header, body: dict[str, str] | None
) -> None:
    owner, _ = an_account(url)
    document = a_frozen(url, owner)

    assert refused(client.put(at(document), headers=editor, json=body)) == (422, "validation_failed")
    assert published(url) == []


def test_two_publications_at_once_are_one(url: str, tmp_path: Path, editor: Header) -> None:
    # two replicas: the second waits for the first's row and finds it there
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    answers: list[Any] = []

    def send(client: TestClient) -> None:
        answers.append(client.put(at(document), headers=editor, json=ACCOUNTS))

    first, second = (create_app(make_settings(database_url=url, storage_dir=tmp_path)) for _ in range(2))
    with selector_client(first, base_url=PUBLIC) as one, selector_client(second, base_url=PUBLIC) as other:
        # an app builds its routes at its first request, and two at once in one process fail in pydantic
        for client in (one, other):
            assert client.get(f"/api/v1/documents/{document}", headers=editor).status_code == 200
        sending = [threading.Thread(target=send, args=(client,)) for client in (one, other)]
        with lock_held(url, "LOCK audit_log IN EXCLUSIVE MODE", at_most_s=30):
            for each in sending:
                each.start()
            until_waiting(url, 2)
        for each in sending:
            each.join(30)

    assert [answer.status_code for answer in answers] == [200, 200], [answer.text for answer in answers]
    assert answers[0].json()["published_at"] == answers[1].json()["published_at"]
    assert (published(url), len(rows(url, AUDITED))) == ([document], 1)


def test_the_rights_stay_as_they_are_audited_until_the_publication_stands(
    url: str, tmp_path: Path, editor: Header
) -> None:
    # the entry is held while it is published: a change of its rights meanwhile comes after
    owner, _ = an_account(url)
    document = a_frozen(url, owner)
    answers: list[Any] = []

    def send() -> None:
        app = create_app(make_settings(database_url=url, storage_dir=tmp_path))
        with selector_client(app, base_url=PUBLIC) as client:
            answers.append(client.put(at(document), headers=editor, json=ACCOUNTS))

    sending = threading.Thread(target=send)
    with lock_held(url, "LOCK audit_log IN EXCLUSIVE MODE", at_most_s=30):
        sending.start()
        until_waiting(url, 1)
        with (
            psycopg.connect(url, autocommit=True, options="-c lock_timeout=200") as connection,
            pytest.raises(psycopg.errors.LockNotAvailable),
        ):
            connection.execute(
                "UPDATE source SET rights_status = 'geschuetzt', rights_evidence = 'Impressum'"
            )
    sending.join(30)

    assert answers[0].status_code == 200, answers[0].text
