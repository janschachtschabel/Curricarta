"""A statement's interpretation through the API (app/api/interpretation_rows.py; plan M3b F2): read with its
links, reviewed and linked otherwise by who may edit the document, each on the revision it was read at."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.interpretation_rows import MOST_REVIEWED
from app.domain.wording import text_hash
from tests.api.interpreted import (
    Interpreted,
    a_document,
    admin,
    editor,
    interpreting,
    made,
    refusal,
    stranger,
)
from tests.api.test_documents import client, hidden_from_its_owner, rows, url
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.interpretation_rows import add_link
from tests.db.l1 import CV, add_statement

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared


def at(made: Interpreted) -> str:
    return f"/api/v1/documents/{made.document}/interpretation"


def read(client: TestClient, made: Interpreted) -> dict[str, Any]:
    answer = client.get(f"{at(made)}/statements/{made.statement}", headers=made.header)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def linked(
    client: TestClient, made: Interpreted, concept: UUID, kind: str = "decomposition", **beside: Any
) -> Any:
    holder = {"kind": kind, "id": str(getattr(made, kind))}
    body = {"holder": holder, "concept_id": str(concept)} | beside
    return client.put(f"{at(made)}/links", headers=made.header, json=body)


def proposed(
    client: TestClient, made: Interpreted, label: str, header: dict[str, str] | None = None, **beside: Any
) -> Any:
    holder = {"kind": "decomposition", "id": str(made.decomposition)}
    body = {"holder": holder, "label": label} | beside
    return client.post(f"{at(made)}/concepts", headers=header or made.header, json=body)


def review(client: TestClient, made: Interpreted, *items: tuple[str, UUID, int], status: str) -> Any:
    body = {
        "status": status,
        "items": [{"kind": kind, "id": str(row), "revision": revision} for kind, row, revision in items],
    }
    return client.post(f"{at(made)}/review", headers=made.header, json=body)


def test_a_statement_is_read_with_its_decompositions_and_links(
    client: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        former = add_concept(connection, made.document, "Plan")
        concept = add_concept(connection, None, "current", language="en")
        merge(connection, former, concept)
        connection.execute(
            "UPDATE decomposition SET operator_iri = %s, checks = '{part_not_verbatim}'", (OP + "planen",)
        )
        link = add_link(
            connection, made.document, "decomposition_id", made.decomposition, former, confidence=0.7,
            candidate_rank=2, mention_text="Arbeit",
        )  # fmt: skip
        beside = add_link(connection, made.document, "statement_id", made.statement, concept)

    told = read(client, made)

    (decomposition,), (of_statement,) = told["decompositions"], told["links"]
    assert told["statement_id"] == str(made.statement)
    assert {name: decomposition[name] for name in (
        "id", "revision", "action_text", "object_text", "checks", "confidence", "stale", "applies",
        "review_status", "origin",
    )} == {
        "id": str(made.decomposition), "revision": 1, "action_text": "planen", "object_text": "ihre Arbeit",
        "checks": ["part_not_verbatim"], "confidence": "high", "stale": False, "applies": True,
        "review_status": CV + "rev_proposed", "origin": CV + "orig_model",
    }  # fmt: skip
    assert told["labels"][decomposition["operator_iri"]] == "planen"
    (of_decomposition,) = decomposition["links"]
    # what the concept chosen was merged into since is what the link names
    assert of_decomposition["concept"] == {
        "id": str(concept), "concept_class": "content", "label": "current", "qualifier": "",
        "language": "en", "state": "confirmed",
    }  # fmt: skip
    assert (of_decomposition["id"], of_decomposition["confidence"], of_decomposition["mention_text"]) == (
        str(link), "middle", "Arbeit",
    )  # fmt: skip
    assert (of_statement["id"], of_statement["confidence"]) == (str(beside), None)

    # its wording changed since
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE statement SET text_hash = %s", ("0" * 64,))
    assert read(client, made)["decompositions"][0]["stale"] is True


def test_a_statement_of_another_document_is_none_here(
    client: TestClient, url: str, made: Interpreted
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)

    answer = client.get(f"{at(made)}/statements/{other.statement}", headers=made.header)

    assert (answer.status_code, answer.json()["code"]) == (404, "no_statement")
    # nor are its rows this one's to review
    refused = review(client, made, ("decomposition", other.decomposition, 1), status="confirmed")
    assert (refused.status_code, refused.json()["code"]) == (409, "stale_revision")


def test_rows_are_reviewed_all_or_none(client: TestClient, url: str, made: Interpreted) -> None:
    # by the owner as by the editors, with the service's switch off
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        link = add_link(connection, made.document, "decomposition_id", made.decomposition, concept)

    done = review(client, made, ("decomposition", made.decomposition, 1), ("concept_link", link, 1),
                  status="confirmed")  # fmt: skip

    assert done.status_code == 200, done.text
    assert done.json() == {
        "revisions": [{"id": str(made.decomposition), "revision": 2}, {"id": str(link), "revision": 2}]
    }
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.review'"
    assert rows(url, audited) == [(f"document:{made.document}", {"status": "confirmed", "items": 2})]

    gone = uuid4()
    stale = review(client, made, ("decomposition", made.decomposition, 2), ("concept_link", link, 1),
                   ("concept_link", gone, 1), status="rejected")  # fmt: skip
    assert (stale.status_code, stale.json()["code"]) == (409, "stale_revision")
    told = {row["id"]: (row["kind"], row["current"]) for row in stale.json()["details"]["stale"]}
    assert told == {str(link): ("concept_link", 2), str(gone): ("concept_link", None)}
    assert rows(url, "SELECT revision FROM decomposition") == [(2,)]


def test_a_person_links_another_concept(client: TestClient, url: str, made: Interpreted) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        wrong, right = add_concept(connection, None), add_concept(connection, None, "Arbeit")
        link = add_link(connection, made.document, "decomposition_id", made.decomposition, wrong)

    replaced = linked(client, made, right, replaces={"id": str(link), "revision": 1})

    assert replaced.status_code == 200, replaced.text
    ((decomposition,), new) = read(client, made)["decompositions"], replaced.json()["id"]
    states = {row["id"]: (row["review_status"], row["origin"]) for row in decomposition["links"]}
    assert states == {
        str(link): (CV + "rev_rejected", CV + "orig_model"),
        new: (CV + "rev_confirmed", CV + "orig_human"),
    }
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.link'"
    assert rows(url, audited) == [
        (f"document:{made.document}", {"link": new, "concept": str(right), "replaces": str(link)})
    ]
    again = linked(client, made, right, replaces={"id": str(link), "revision": 1})
    assert (again.status_code, again.json()["code"]) == (409, "stale_revision")
    assert again.json()["details"] == {"stale": [{"kind": "concept_link", "id": str(link), "current": 2}]}


def test_the_editors_review_and_link_as_the_owner_does(
    client: TestClient, url: str, made: Interpreted, editor: dict[str, str], admin: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concepts = [add_concept(connection, None, label) for label in ("Arbeit", "Plan")]

    for revision, (header, concept) in enumerate(zip((editor, admin), concepts, strict=True), 1):
        item = {"kind": "decomposition", "id": str(made.decomposition), "revision": revision}
        body = {"status": ("confirmed", "proposed")[revision - 1], "items": [item]}
        reviewed = client.post(f"{at(made)}/review", headers=header, json=body)
        assert reviewed.json() == {"revisions": [{"id": str(made.decomposition), "revision": revision + 1}]}
        holder = {"kind": "decomposition", "id": str(made.decomposition)}
        choice = {"holder": holder, "concept_id": str(concept)}
        put = client.put(f"{at(made)}/links", headers=header, json=choice)
        assert put.status_code == 200, put.text


def test_a_node_s_links_are_read(client: TestClient, url: str, made: Interpreted) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        link = add_link(connection, made.document, "node_id", made.node, concept, mention_text="Arbeit",
                        text_hash=text_hash("Arbeit planen"))  # fmt: skip
        add_link(connection, made.document, "decomposition_id", made.decomposition, concept)

    def node(node_id: UUID) -> Any:
        return client.get(f"{at(made)}/nodes/{node_id}", headers=made.header)

    told = node(made.node)
    assert told.status_code == 200, told.text
    (row,) = told.json()["links"]
    assert told.json()["node_id"] == str(made.node)
    assert (row["id"], row["concept"]["id"], row["mention_text"], row["stale"], row["applies"]) == (
        str(link), str(concept), "Arbeit", False, True,
    )  # fmt: skip
    # reviewed as any other, and out of date with its title
    done = review(client, made, ("concept_link", link, 1), status="rejected")
    assert done.status_code == 200, done.text
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE node SET original_title = 'Anderes' WHERE id = %s", (made.node,))
    (row,) = node(made.node).json()["links"]
    assert (row["stale"], row["review_status"]) == (True, CV + "rev_rejected")
    for none in (other.node, uuid4()):
        assert (node(none).status_code, node(none).json()["code"]) == (404, "no_node")


def test_a_link_decided_on_is_set_only_by_who_saw_it(client: TestClient, url: str, made: Interpreted) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        link = add_link(connection, made.document, "decomposition_id", made.decomposition, concept)
    assert review(client, made, ("concept_link", link, 1), status="rejected").status_code == 200

    unseen = linked(client, made, concept)

    assert (unseen.status_code, unseen.json()["code"]) == (409, "stale_revision")
    assert unseen.json()["details"] == {"stale": [{"kind": "concept_link", "id": str(link), "current": 2}]}
    seen = linked(client, made, concept, replaces={"id": str(link), "revision": 2})
    assert (seen.status_code, seen.json()) == (200, {"id": str(link)})


def test_a_link_set_again_is_answered_and_audited_once(
    client: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)

    first, again = linked(client, made, concept), linked(client, made, concept)

    assert (first.status_code, again.status_code, again.json()) == (200, 200, first.json())
    audited = "SELECT count(*) FROM audit_log WHERE action = 'interpretation.link'"
    assert rows(url, audited) == [(1,)]


def test_a_row_named_twice_is_named_at_one_revision(client: TestClient, url: str, made: Interpreted) -> None:
    row = ("decomposition", made.decomposition)

    refused = review(client, made, (*row, 1), (*row, 2), status="confirmed")

    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    assert review(client, made, (*row, 1), (*row, 1), status="confirmed").status_code == 200


def test_what_cannot_be_linked_is_refused_by_name(client: TestClient, url: str, made: Interpreted) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        private = add_concept(connection, other.document, "Geheimes")
        down = add_concept(connection, made.document, "Falsches", review_status_iri=CV + "rev_rejected")
        area = add_concept(connection, None, "Physik", concept_class="area")
        teacher = add_statement(
            connection, made.document, made.node, position=2, addressees=("addr_educator",)
        )
        competency = add_competency(connection, None, concept)

    def code(answer: Any) -> tuple[int, str, Any]:
        return answer.status_code, answer.json()["code"], answer.json()["details"]

    # another document's proposal is none, as one that is not there
    assert code(linked(client, made, private)) == code(linked(client, made, uuid4())) == (
        404, "no_concept", {},
    )  # fmt: skip
    assert code(linked(client, made, down)) == (
        409, "concept_decided", {"concept_id": str(down), "state": "rejected"},
    )  # fmt: skip
    assert code(linked(client, made, area)) == (409, "link_unfit", {"reason": "class"})
    of_statement = linked(client, made, competency, kind="statement")
    assert code(of_statement) == (409, "link_unfit", {"reason": "class"})
    assert code(linked(client, made, concept, replaces={"id": str(uuid4()), "revision": 1})) == (
        404, "no_link", {},
    )  # fmt: skip
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE decomposition SET statement_id = %s WHERE id = %s", (teacher, made.decomposition)
        )
    assert code(linked(client, made, competency)) == (409, "link_unfit", {"reason": "addressee"})
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE decomposition SET review_status_iri = %s", (CV + "rev_rejected",))
    assert code(linked(client, made, concept)) == (409, "holder_unfit", {})
    assert rows(url, "SELECT count(*) FROM concept_link") == [(0,)]


@pytest.mark.parametrize("many", [0, MOST_REVIEWED + 1])
def test_a_review_names_a_bounded_number_of_rows(client: TestClient, made: Interpreted, many: int) -> None:
    refused = review(client, made, *[("decomposition", made.decomposition, 1)] * many, status="confirmed")

    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")


def test_a_concept_no_run_found_is_proposed_and_linked_once(
    client: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    # by who may edit the document, with the service's switch off
    first = proposed(client, made, "Arbeitsplan")

    assert first.status_code == 200, first.text
    ((decomposition,), link) = read(client, made)["decompositions"], first.json()["id"]
    (told,) = decomposition["links"]
    assert (told["id"], told["origin"], told["review_status"]) == (
        link, CV + "orig_human", CV + "rev_confirmed",
    )  # fmt: skip
    concept = told["concept"]
    assert (concept["label"], concept["state"]) == ("Arbeitsplan", "proposed")
    # the answer lost and asked for again, and by an editor: the same, and no second entry
    for again in (proposed(client, made, "Arbeitsplan"), proposed(client, made, "arbeitsplan", editor)):
        assert (again.status_code, again.json()) == (200, {"id": link})
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.concept'"
    entries = [(f"document:{made.document}", {"link": link, "concept": concept["id"]})]
    assert rows(url, audited) == entries

    instead = proposed(client, made, "Zeitplan", replaces={"id": link, "revision": 1})
    assert instead.status_code == 200, instead.text
    details = rows(url, audited)[1][1]
    assert (details["link"], details["replaces"]) == (instead.json()["id"], link)
    assert rows(url, "SELECT count(*) FROM concept") == [(2,)]


def test_a_label_that_names_no_one_concept_is_refused_by_name(
    client: TestClient, url: str, made: Interpreted
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        both = [add_concept(connection, None, "Plan"), add_concept(connection, None, "Plan", qualifier="Bau")]
        down = add_concept(connection, made.document, "Falsches", review_status_iri=CV + "rev_rejected")
        private = add_concept(connection, other.document, "Geheimes")
        add_concept(connection, other.document, "Plan")

    taken = refusal(proposed(client, made, "Plan"))
    assert taken[:2] == (409, "label_taken")
    assert (set(taken[2]), sorted(taken[2]["concepts"])) == ({"concepts"}, sorted(map(str, both)))
    assert refusal(proposed(client, made, "falsches")) == (
        409, "concept_decided", {"concept_id": str(down), "state": "rejected"},
    )  # fmt: skip
    for label, problem in (("?!", "required"), ("x" * 501, "too_long")):
        assert refusal(proposed(client, made, label)) == (
            422, "invalid_field", {"field": "label", "problem": problem},
        )  # fmt: skip
    assert rows(url, "SELECT count(*) FROM concept_link") == [(0,)]
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action = 'interpretation.concept'") == [(0,)]
    # another document's proposal is none here: it is proposed as if there were none
    assert proposed(client, made, "Geheimes").status_code == 200
    ((concept,),) = rows(url, "SELECT concept_id FROM concept_link")
    assert concept != private


def test_who_may_not_read_the_document_proposes_nothing(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str]
) -> None:
    none = Interpreted(made.owner, made.header, uuid4(), made.node, made.statement, made.decomposition)

    refused, unknown = proposed(client, made, "Plan", stranger), proposed(client, none, "Plan", stranger)

    assert (refused.status_code, refused.json()["code"]) == (404, "no_document")
    assert {**refused.json(), "request_id": None} == {**unknown.json(), "request_id": None}
    assert rows(url, "SELECT count(*) FROM concept") == [(0,)]


def test_a_label_of_two_concepts_elsewhere_is_proposed_not_linked_to_one(
    client: TestClient, url: str, made: Interpreted
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        merge(connection, add_concept(connection, other.document, "Strom"), add_concept(connection, None))
        river = add_concept(connection, None, "Fluss")
        connection.execute(
            "INSERT INTO concept_label (concept_id, label, language, label_key, role)"
            " VALUES (%s, 'Strom', 'de', 'strom', 'ambiguous')", (river,),
        )  # fmt: skip

    assert proposed(client, made, "Strom").status_code == 200

    (told,) = read(client, made)["decompositions"][0]["links"]
    assert (told["concept"]["label"], told["concept"]["state"]) == ("Strom", "proposed")


def test_a_label_with_a_qualifier_is_the_way_past_the_one_taken(
    client: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        river = add_concept(connection, None, "Strom", qualifier="Gewässer")

    assert refusal(proposed(client, made, "Strom")) == (409, "label_taken", {"concepts": [str(river)]})
    first = proposed(client, made, "Strom (Gewässer)")
    second = proposed(client, made, "Strom (Physik)", replaces={"id": first.json()["id"], "revision": 1})

    assert (first.status_code, second.status_code) == (200, 200)
    links = {link["id"]: link["concept"] for link in read(client, made)["decompositions"][0]["links"]}
    assert links[first.json()["id"]]["id"] == str(river)
    new = links[second.json()["id"]]
    assert (new["label"], new["qualifier"], new["state"]) == ("Strom", "Physik", "proposed")


def test_nothing_is_proposed_for_a_hidden_entry(client: TestClient, url: str, made: Interpreted) -> None:
    hidden_from_its_owner(url, str(made.document))

    assert refusal(proposed(client, made, "Plan"))[:2] == (403, "file_hidden")

    assert rows(url, "SELECT count(*) FROM concept") == [(0,)]


def test_another_document_s_passage_or_link_is_none_here(
    client: TestClient, url: str, made: Interpreted
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None, "Arbeit")
        link = add_link(connection, other.document, "decomposition_id", other.decomposition, concept)

    def of(holder: UUID, **beside: Any) -> Any:
        body = {"holder": {"kind": "decomposition", "id": str(holder)}, "label": "Plan"} | beside
        return refusal(client.post(f"{at(made)}/concepts", headers=made.header, json=body))

    assert of(other.decomposition) == of(uuid4()) == (409, "holder_unfit", {})
    for each in (link, uuid4()):
        replaces = {"id": str(each), "revision": 1}
        assert of(made.decomposition, replaces=replaces) == (404, "no_link", {})
    assert rows(url, "SELECT count(*) FROM concept") == [(1,)]
    assert rows(url, "SELECT revision, review_status_iri FROM concept_link") == [(1, CV + "rev_proposed")]


@pytest.mark.parametrize("label", ["die - (X)", "der .. (Bau)"])
def test_an_article_and_signs_before_a_parenthesis_are_no_label_of_their_own(
    client: TestClient, url: str, made: Interpreted, label: str
) -> None:
    first, again = proposed(client, made, label), proposed(client, made, label)

    assert (first.status_code, again.status_code, again.json()) == (200, 200, first.json())
    assert rows(url, "SELECT pref_label, qualifier FROM concept") == [(label, "")]
