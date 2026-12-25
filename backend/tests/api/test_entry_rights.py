"""The content of an entry of no account is open to whom THIRD_PARTY_MARKDOWN names only where the rights of
the entry let its wording be told whole (plan M4v A2): its file, its conversion, and the document an account
would make of it and read as its own."""

from pathlib import Path
from uuid import UUID

import psycopg
import pytest

from app.api.app import create_app
from tests.api.test_conversions import client_for, migrated, ownerless, run_the_job
from tests.api.test_documents import PUBLIC, a_conversion, an_account, asked, opened_to_all, url
from tests.support import make_settings, seed_account, selector_client

pytestmark = pytest.mark.pg
__all__ = ["migrated", "url"]  # the fixtures, shared
CLOSED = ["unklar", "geschuetzt"]


@pytest.mark.parametrize("rights", [*CLOSED, "amtlich"])
def test_an_unclear_entry_opens_no_file_whatever_the_setting(
    migrated: str, tmp_path: Path, rights: str
) -> None:
    source = f"/api/v1/sources/{ownerless(migrated, tmp_path, rights=rights)}"
    _, editor = seed_account(migrated, "Redaktion", ["redaktion"])
    _, account = seed_account(migrated, "Konto", ["nutzer"])
    for client in client_for(migrated, tmp_path):
        assert client.post(f"{source}/conversions", headers=editor).status_code == 202
    run_the_job(migrated, tmp_path)
    paths = [f"{source}/file", f"{source}/conversion", f"{source}/conversion/blocks?page=1"]

    for client in client_for(migrated, tmp_path, third_party_markdown="public", public_access="lookup"):
        by_account = [client.get(path, headers=account) for path in paths]
        by_visitor = [client.get(path) for path in paths]
        by_editor = [client.get(path, headers=editor).status_code for path in paths]
        converted = client.post(f"{source}/conversions", headers=account)

    assert by_editor == [200] * 3
    if rights == "amtlich":
        assert [answer.status_code for answer in by_account + by_visitor] == [200] * 6
        return
    refused = [(answer.status_code, answer.json()["code"]) for answer in [*by_account, converted]]
    assert refused == [(403, "file_hidden")] * 4
    assert [answer.status_code for answer in by_visitor] == [401] * 3


@pytest.mark.parametrize("rights", CLOSED)
def test_an_unclear_entry_makes_no_document_of_an_account_s(url: str, tmp_path: Path, rights: str) -> None:
    owner, header = an_account(url)
    made = a_conversion(url, owner)
    with psycopg.connect(url, autocommit=True) as connection:
        opened_to_all(connection, made["source"])
        connection.execute("UPDATE source SET rights_status = %s WHERE id = %s", (rights, made["source"]))
    opened = make_settings(database_url=url, storage_dir=tmp_path, third_party_markdown="accounts")

    with selector_client(create_app(opened), base_url=PUBLIC) as client:
        refused = client.post("/api/v1/documents", headers=header, json=asked(made))
        nowhere = client.post(
            "/api/v1/documents", headers=header, json=asked(made, source_id=str(UUID(int=7)))
        )

    # as of an entry that is not there
    assert (refused.status_code, refused.json()["code"]) == (nowhere.status_code, nowhere.json()["code"])
    with psycopg.connect(url) as connection:
        assert connection.execute("SELECT count(*) FROM document").fetchone() == (0,)
