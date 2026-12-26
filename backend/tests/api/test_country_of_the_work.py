"""A document that names no country is for its work's, and one that names its own for these alone: each place
that asks for a country finds it alike (plan M4; app/db/countries.py)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.held import listed, told
from tests.api.interpreted import editor, stranger
from tests.api.settling import Header, client, ids
from tests.api.settling import listed as to_settle
from tests.api.test_documents import url
from tests.db.l1 import add_specification, publish
from tests.db.searched_plans import LIGHT, a_draft, an_entry, freeze_rows

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url"]  # the fixtures, shared
PAGE, SEARCH = "/api/v1/documents/page", "/api/v1/search"
OWN, WORKS = "DE-NW", "DE-BE"


@pytest.mark.parametrize("own", [[], [OWN]], ids=["its work's", "its own"])
def test_each_place_finds_it_under_the_same_country(
    client: TestClient, url: str, editor: Header, stranger: Header, own: list[str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        entry = an_entry(connection)
        connection.execute("UPDATE source SET owner_id = NULL WHERE id = %s", (entry["source"],))
        made = a_draft(connection, entry, LIGHT, regions=own, title="Physik")
        add_specification(connection, made, title="Physik, Klassen 5\u20136")
        freeze_rows(connection, made, published=False)
        connection.execute("UPDATE work SET region = %s", (WORKS,))
    document = str(made)

    found: dict[str, list[str]] = {}
    for region in (OWN, WORKS):
        settled = to_settle(client, editor, region=region)
        assert settled["counts"]["frozen"] == settled["total"]
        found.setdefault("settling", []).extend([region] * (ids(settled) == ([document], 1)))
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, made)
    for region in (OWN, WORKS):
        searched = client.post(SEARCH, headers=stranger, json={"q": "Brechung", "region": region}).json()
        page = client.get(PAGE, headers=stranger, params={"region": region}).json()
        [line] = [each for each in told(client, stranger)["lines"] if each["cells"]]
        for place, here in {
            "search": searched["total_documents"] == 1,
            "page": [entry["id"] for entry in page["entries"]] == [document] and page["total"] == 1,
            "cell": region in {cell["region"] for cell in line["cells"]},
            "list of the cell": listed(client, stranger, region=region) == ([document], 1),
        }.items():
            found.setdefault(place, []).extend([region] * here)

    country = own or [WORKS]
    assert found == dict.fromkeys(("settling", "search", "page", "cell", "list of the cell"), country)
    # the rules count grades 5 and 6 to the primary stage in Berlin alone
    [facets] = client.get(f"/api/v1/documents/{document}/facets", headers=stranger).json()
    assert facets["stages"] == (["lower_secondary"] if own else ["primary"])
