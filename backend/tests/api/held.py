"""What the tests of the map's page of holdings share (plan M4 A4): published curricula told by the facts a
test names, and entries of the register."""

from typing import Any
from uuid import UUID

import psycopg
from fastapi.testclient import TestClient

from app.domain.map_rules import MAP_RULES
from tests.api.test_documents import a_conversion, an_account
from tests.db.l1 import CV, add_document, add_entity, add_specification, publish

type Header = dict[str, str]
type Cell = dict[str, Any]
COVERAGE, REGISTER = "/api/v1/coverage", "/api/v1/coverage/register"
PAGE = "/api/v1/documents/page"
NOTHING = {"here": 0, "older": 0, "register": "none"}
SEED, RESEARCH = "vergleichsdatensatz-v62.493", "laenderrecherche"


class Holdings:
    """Curricula of one account's entry, as the editors freeze and publish them."""

    def __init__(self, url: str, name: str = "Bestand") -> None:
        self.url = url
        self.owner, self.header = an_account(url, name)
        self.made = a_conversion(url, self.owner, self.owner.bytes * 2)
        self.number = 0

    def add(
        self, subject: str | None = "physik", *, regions: tuple[str, ...] = ("DE-NW",),
        sector: str = "school",
        stages: tuple[str, ...] = ("lower_secondary",), forms: tuple[str, ...] = ("gymnasium",),
        beside: tuple[str | None, ...] = (), told: bool = True, rules: int = MAP_RULES, shown: bool = True,
        **columns: Any,
    ) -> str:  # fmt: skip
        """A curriculum of the subject, and of those ``beside`` in the same document; ``told`` False: nobody
        wrote what it is counted by; ``shown`` False: frozen, not published."""
        self.number += 1
        columns = {
            "title": f"Lehrplan {self.number}", "regions": list(regions), "sector_iri": f"{CV}sec_{sector}",
        } | columns  # fmt: skip
        with psycopg.connect(self.url, autocommit=True) as connection:
            if "work_id" not in columns:
                columns["work_id"] = add_entity(connection, "work")
                connection.execute(
                    "INSERT INTO work (id, title, region) VALUES (%s, 'Werk', 'DE')", (columns["work_id"],)
                )
            document = add_document(connection, self.made, **columns)
            for place, key in enumerate((subject, *beside)):
                specification = add_specification(connection, document, f"s{place}")
                if told:
                    connection.execute(
                        "INSERT INTO specification_facet (specification_id, document_id, subject_key, stages,"
                        " school_forms, subject_basis, grades_basis, stages_basis, forms_basis, rule_version)"
                        " VALUES (%s, %s, %s, %s, %s, 'none', 'none', 'none', 'none', %s)",
                        (specification, document, key, list(stages), list(forms), rules),
                    )
            if told:
                connection.execute(
                    "INSERT INTO document_measure (document_id, measure, key, value, rule_version)"
                    " VALUES (%s, 'nodes', '', 1, %s)",
                    (document, rules),
                )
            connection.execute(
                "UPDATE document SET iri = coalesce(iri, %s), frozen_at = now() WHERE id = %s",
                (f"https://example.org/doc/{document.hex}", document),
            )
            if shown:
                publish(connection, document)
        return str(document)

    def execute(self, query: str, *params: Any) -> None:
        with psycopg.connect(self.url, autocommit=True) as connection:
            connection.execute(query, params)


def an_entry(
    url: str, address: str = "a", *, country: str | None = "DE-NW", sector: str = "school",
    owner: UUID | None = None, dataset: str = SEED, title: str | None = None, **seed: Any,
) -> str:  # fmt: skip
    """An entry of the register at ``address``: of the seed, or by the Länder's research, which names a title
    alone; of nobody, or an account's own."""
    with psycopg.connect(url, autocommit=True) as connection:
        source = add_entity(connection, "source")
        connection.execute(
            "INSERT INTO source (id, owner_id, provenance, register_status, title, country, sector_scheme,"
            " sector_iri, url) VALUES (%s, %s, %s, 'unchecked', %s, %s, %s, %s, %s)",
            (source, owner, dataset if owner is None else "url", title or "", country,
             CV + "EducationSectors", f"{CV}sec_{sector}", f"https://example.org/plan/{address}"),
        )  # fmt: skip
        if owner is None:
            values = {"source_id": source, "dataset": dataset, "seed_key": str(source)} | seed
            connection.execute(
                f"INSERT INTO source_seed ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))})",  # noqa: S608
                tuple(values.values()),
            )
    return str(source)


def told(client: TestClient, header: Header, **params: Any) -> dict[str, Any]:
    answer = client.get(COVERAGE, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def cells(answer: dict[str, Any]) -> dict[tuple[str | None, str], Cell]:
    """Each cell the answer names, by its line and country: one it does not name holds nothing."""
    return {
        (line["subject"], cell.pop("region")): cell
        for line in answer["lines"]
        for cell in (dict(each) for each in line["cells"])
    }


def listed(client: TestClient, header: Header, **params: Any) -> tuple[list[str], int]:
    """What stands behind a cell."""
    answer = client.get(PAGE, headers=header, params={"mapped": True, "limit": 200} | params)
    assert answer.status_code == 200, answer.text
    return [entry["id"] for entry in answer.json()["entries"]], answer.json()["total"]


def registered(client: TestClient, header: Header, **params: Any) -> tuple[list[str], int]:
    answer = client.get(REGISTER, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    return [entry["id"] for entry in answer.json()["entries"]], answer.json()["total"]
