"""The occupations a vocational document trains for through the API (app/api/occupations.py; plan M3c F2):
read by who reads the document, decided on and chosen by the editors, and what of them nobody can tell yet.
Every entry is invented."""

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import occupations
from app.db.concept_standing import CONFIRMED
from app.domain.alignment import target_iri
from app.domain.occupation import OccupationName
from app.pipeline.occupation_said import ComparisonFailed
from tests.api.interpreted import Interpreted, admin, editor, interpreting, made, refusal, stranger
from tests.api.test_documents import client, hidden_from_its_owner, rows, url
from tests.db.alignment_rows import add_alignment
from tests.db.l1 import CV
from tests.db.occupation_rows import FALTER, KNICKER, a_link, directory, specification
from tests.db.test_authority_search import iri

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared
Header = dict[str, str]
AUDITED = "SELECT action, subject, details FROM audit_log WHERE action LIKE 'occupation%%' ORDER BY id"


def writing[T](url: str, doing: Callable[[psycopg.AsyncConnection], Awaitable[T]]) -> T:
    async def done() -> T:
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
            return await doing(connection)

    return asyncio.run(done(), loop_factory=asyncio.SelectorEventLoop)


@dataclass(frozen=True)
class Trained:
    """A vocational document whose specification names an occupation, proposed by the rule."""

    at: str
    document: UUID
    specification: UUID
    link: UUID


@pytest.fixture
def trained(url: str, made: Interpreted) -> Trained:
    async def written(connection: psycopg.AsyncConnection) -> tuple[UUID, UUID]:
        await connection.execute(
            "UPDATE document SET sector_iri = %s WHERE id = %s", (CV + "sec_vocational", made.document)
        )
        await directory(connection, FALTER, KNICKER)
        of = await specification(connection, made.document, "Glimmerfalter/in", "Lehrplan Lichttechnik")
        return of, await a_link(connection, made.document, of)

    of, link = writing(url, written)
    return Trained(f"/api/v1/documents/{made.document}/occupations", made.document, of, link)


def choice(of: UUID, name: OccupationName = KNICKER, *seen: tuple[UUID, int], **more: Any) -> dict[str, Any]:
    told = [{"id": str(row), "revision": revision} for row, revision in seen]
    return {"specification_id": str(of), "code": name.code, "name": name.name, "seen": told} | more


def review(client: TestClient, trained: Trained, header: Header, status: str, revision: int = 1) -> Any:
    body = {"status": status, "revision": revision}
    return client.post(f"{trained.at}/{trained.link}/review", headers=header, json=body)


def every_way(client: TestClient, trained: Trained, header: Header) -> list[Any]:
    chosen = choice(trained.specification, KNICKER, (trained.link, 1))
    return [
        client.get(f"{trained.at}/open", headers=header),
        review(client, trained, header, "confirmed"),
        client.put(trained.at, headers=header, json=chosen),
    ]


def test_who_reads_the_document_sees_its_occupation(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained, editor: Header
) -> None:
    told = interpreting.get(trained.at, headers=made.header)

    assert told.status_code == 200, told.text
    [link] = rows(url, "SELECT occupation_id FROM occupation_link")
    # not as the directory calls it: that is for the editors
    occupation = {"id": str(link[0]), "name": None, "code": FALTER.code, "version": "2020"}
    assert told.json() == {
        "wording": "full",
        "directory": "2020",
        "specifications": [{
            "id": str(trained.specification), "title": "Lehrplan Lichttechnik",
            "field_text": "Glimmerfalter/in",
            "links": [{
                "id": str(trained.link), "revision": 1, "occupation": occupation,
                "mention_text": "Glimmerfalter/in", "origin": CV + "orig_rule",
                "review_status": CV + "rev_proposed", "confidence": None, "alignments": [],
            }],
        }],
    }  # fmt: skip
    # rejected, it is told as that, as the interpretation beside it is
    review(interpreting, trained, editor, "rejected")
    [of] = interpreting.get(trained.at, headers=made.header).json()["specifications"]
    assert [each["review_status"] for each in of["links"]] == [CV + "rev_rejected"]


def test_the_directory_s_names_are_told_to_editors_alone(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained, editor: Header, admin: Header
) -> None:
    def told(header: Header) -> list[tuple[str | None, str, str]]:
        [of] = interpreting.get(trained.at, headers=header).json()["specifications"]
        named = [(link["occupation"], link["review_status"]) for link in of["links"]]
        return [(each["name"], each["code"], status.rpartition("_")[2]) for each, status in named]

    chosen = choice(trained.specification, KNICKER, (trained.link, 1))
    assert interpreting.put(trained.at, headers=editor, json=chosen).status_code == 200

    # of a proposal, and of one chosen, which the document does not name
    codes = [(FALTER.code, "proposed"), (KNICKER.code, "confirmed")]
    assert told(made.header) == [(None, *each) for each in codes]
    answer = interpreting.get(trained.at, headers=made.header).text
    assert KNICKER.name not in answer
    for header in (editor, admin):
        assert told(header) == [(FALTER.name, *codes[0]), (KNICKER.name, *codes[1])]


def test_words_the_document_has_no_more_are_not_told_as_its_own(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained
) -> None:
    def told() -> str | None:
        [of] = interpreting.get(trained.at, headers=made.header).json()["specifications"]
        words: str | None = of["links"][0]["mention_text"]
        return words

    assert told() == "Glimmerfalter/in"
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE specification SET field_text = 'Lichttechnik'")
    assert told() is None


def test_a_hidden_document_hides_its_occupation(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained, stranger: Header, editor: Header
) -> None:
    unknown = f"/api/v1/documents/{uuid4()}/occupations"

    for at, header in ((trained.at, stranger), (unknown, made.header)):
        assert refusal(interpreting.get(at, headers=header)) == (404, "no_document", {})
    assert refusal(interpreting.get(f"{unknown}/open", headers=editor)) == (404, "no_document", {})
    assert interpreting.get(trained.at).status_code == 401
    hidden_from_its_owner(url, str(made.document))
    assert refusal(interpreting.get(trained.at, headers=made.header))[:2] == (403, "file_hidden")


def test_a_reader_decides_nothing(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained, stranger: Header
) -> None:
    # the document's owner no more than anybody else, before anything is read
    for header in (made.header, stranger):
        for answer in every_way(interpreting, trained, header):
            assert refusal(answer) == (403, "not_editor", {})
        names = interpreting.get("/api/v1/occupations", headers=header, params={"q": "Glimmer"})
        assert refusal(names) == (403, "not_editor", {})
    for answer in every_way(interpreting, trained, {}):
        assert answer.status_code == 401
    assert rows(url, "SELECT revision FROM occupation_link") == [(1,)]
    assert rows(url, AUDITED) == []


def test_the_editors_decide_on_a_link(
    interpreting: TestClient, url: str, trained: Trained, editor: Header, admin: Header
) -> None:
    confirmed = review(interpreting, trained, editor, "confirmed")

    assert (confirmed.status_code, confirmed.json()) == (200, {"id": str(trained.link), "revision": 2})
    again = review(interpreting, trained, editor, "confirmed", 2)
    assert again.json()["revision"] == 2
    stale = {"stale": [{"kind": "occupation_link", "id": str(trained.link), "current": 2}]}
    assert refusal(review(interpreting, trained, admin, "rejected")) == (409, "stale_revision", stale)
    assert review(interpreting, trained, admin, "rejected", 2).json()["revision"] == 3
    # one of another document is none of this one
    at = f"{trained.at}/{uuid4()}/review"
    refused = interpreting.post(at, headers=editor, json={"status": "confirmed", "revision": 1})
    assert refusal(refused)[:2] == (409, "stale_revision")
    assert refusal(refused)[2]["stale"][0]["current"] is None
    # what was decided, once each and without a word of the document or the directory
    subject = f"document:{trained.document}"
    link = str(trained.link)
    assert rows(url, AUDITED) == [
        ("occupation.review", subject, {"link": link, "status": "confirmed"}),
        ("occupation.review", subject, {"link": link, "status": "rejected"}),
    ]


def test_a_confirmed_occupation_tells_its_confirmed_entries(
    interpreting: TestClient, url: str, made: Interpreted, trained: Trained, editor: Header
) -> None:
    review(interpreting, trained, editor, "confirmed")
    [(occupation,)] = rows(url, "SELECT occupation_id FROM occupation_link")
    target = target_iri("esco", iri(1, "occupation"))
    with psycopg.connect(url, autocommit=True) as connection:
        add_alignment(connection, occupation, system="esco", target_iri=target, review_status_iri=CONFIRMED)
        add_alignment(connection, occupation, system="esco", target_iri=iri(2, "occupation"))

    [of] = interpreting.get(trained.at, headers=made.header).json()["specifications"]

    assert [each["target"]["iri"] for each in of["links"][0]["alignments"]] == [target]


def test_an_editor_chooses_an_occupation(
    interpreting: TestClient, url: str, trained: Trained, editor: Header
) -> None:
    body = choice(trained.specification, KNICKER, (trained.link, 1), replaces=str(trained.link))

    chosen = interpreting.put(trained.at, headers=editor, json=body)

    assert chosen.status_code == 200, chosen.text
    [of] = interpreting.get(trained.at, headers=editor).json()["specifications"]
    assert {each["occupation"]["code"]: each["review_status"] for each in of["links"]} == {
        FALTER.code: CV + "rev_rejected", KNICKER.code: CONFIRMED,
    }  # fmt: skip
    link = chosen.json()["id"]
    assert rows(url, AUDITED) == [
        ("occupation.set", f"document:{trained.document}",
         {"link": link, "specification": str(trained.specification), "code": KNICKER.code,
          "replaces": str(trained.link)}),
    ]  # fmt: skip
    # as it stands, asked again: nothing to note
    seen = [(UUID(each["id"]), each["revision"]) for each in of["links"]]
    again = interpreting.put(trained.at, headers=editor, json=choice(trained.specification, KNICKER, *seen))
    assert again.json() == chosen.json()
    assert len(rows(url, AUDITED)) == 1


def test_what_cannot_be_chosen_is_refused(
    interpreting: TestClient, client: TestClient, url: str, trained: Trained, editor: Header
) -> None:
    def put(asked: TestClient, body: dict[str, Any], at: str = trained.at) -> tuple[int, str, dict[str, Any]]:
        return refusal(asked.put(at, headers=editor, json=body))

    of, seen = trained.specification, (trained.link, 1)
    unknown = OccupationName("99998", "Glimmerknicker/in")  # the name of another code
    assert put(interpreting, choice(of, unknown, seen)) == (409, "no_such_target", {})
    assert put(interpreting, choice(uuid4(), KNICKER)) == (404, "no_specification", {})
    assert put(interpreting, choice(of, KNICKER, seen), f"/api/v1/documents/{uuid4()}/occupations") == (
        404, "no_document", {},
    )  # fmt: skip
    stale = {"stale": [{"kind": "occupation_link", "id": str(trained.link), "current": 1}]}
    assert put(interpreting, choice(of, KNICKER)) == (409, "stale_revision", stale)
    # a service without IRI_BASE
    assert put(client, choice(of, KNICKER, seen)) == (409, "no_iri_base", {})
    assert refusal(review(client, trained, editor, "confirmed")) == (409, "no_iri_base", {})
    for body in (
        choice(of, KNICKER, seen, code="9999"), choice(of, OccupationName("99999", ""), seen),
        choice(of, OccupationName("99999", "Glimmer\x00"), seen), choice(of, KNICKER, seen=None),
        choice(of, KNICKER, seen, (trained.link, 2)),
    ):  # fmt: skip
        assert interpreting.put(trained.at, headers=editor, json=body).status_code == 422
    assert rows(url, "SELECT revision, review_status_iri FROM occupation_link") == [(1, CV + "rev_proposed")]
    assert rows(url, AUDITED) == []


def test_the_editors_look_the_directory_s_names_up(
    interpreting: TestClient, trained: Trained, editor: Header
) -> None:
    found = interpreting.get("/api/v1/occupations", headers=editor, params={"q": "glimmerfalterin"})

    assert found.json() == [{"code": FALTER.code, "name": FALTER.name, "version": "2020"}]
    for words in ("", "\x00", "x" * 5_000):
        refused = interpreting.get("/api/v1/occupations", headers=editor, params={"q": words})
        assert refused.status_code == 422


def test_what_is_left_open_is_told_with_the_names_in_question(
    interpreting: TestClient, url: str, trained: Trained, editor: Header
) -> None:
    async def another(connection: psycopg.AsyncConnection) -> UUID:
        return await specification(connection, trained.document, "Glimmerfalter und Glimmerknicker", key="b")

    of = writing(url, another)

    told = interpreting.get(f"{trained.at}/open", headers=editor)

    names = [{"code": each.code, "name": each.name} for each in (FALTER, KNICKER)]
    assert told.json() == [{"specification_id": str(of), "names": names}]


@pytest.mark.parametrize("fails", ["compared", "waited"])
def test_a_comparison_that_did_not_end_says_when_to_try_again(
    interpreting: TestClient, trained: Trained, editor: Header, monkeypatch: pytest.MonkeyPatch, fails: str
) -> None:
    async def failing(*_: Any) -> Any:
        if fails == "compared":
            raise ComparisonFailed("the child broke")
        await asyncio.sleep(30)

    monkeypatch.setattr(occupations, "open_occupations", failing)
    monkeypatch.setattr(occupations, "WAIT_S", 0.1)

    refused = interpreting.get(f"{trained.at}/open", headers=editor)

    assert refusal(refused) == (503, "occupations_unavailable", {})
    assert int(refused.headers["Retry-After"]) > 0
    # the cheap one asks for no comparison
    assert interpreting.get(trained.at, headers=editor).status_code == 200


def test_few_comparisons_go_on_at_a_time(
    interpreting: TestClient, trained: Trained, editor: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    going: list[int] = []
    most: list[int] = []

    async def compared(*_: Any) -> Any:
        going.append(1)
        most.append(len(going))
        await asyncio.sleep(0.2)
        going.pop()
        return []

    monkeypatch.setattr(occupations, "open_occupations", compared)

    with ThreadPoolExecutor(6) as threads:
        answers = list(
            threads.map(
                lambda _: interpreting.get(f"{trained.at}/open", headers=editor).status_code, range(6)
            )
        )

    assert answers == [200] * 6
    assert max(most) == occupations.COMPARISONS_AT_ONCE


def test_no_connection_is_held_while_names_are_compared(
    interpreting: TestClient, trained: Trained, editor: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = interpreting.app.state.pool  # type: ignore[attr-defined]
    held: list[int] = []

    async def compared(*_: Any) -> Any:
        stats = pool.get_stats()
        held.append(stats["pool_size"] - stats["pool_available"])
        return []

    monkeypatch.setattr(occupations, "open_occupations", compared)

    assert interpreting.get(f"{trained.at}/open", headers=editor).json() == []
    assert held == [0]
