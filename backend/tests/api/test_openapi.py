"""The OpenAPI spec names and describes the service, and every tag in it is declared and used; the
editor's routes name the refusals they give."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.api.app import create_app
from tests.support import make_settings


@pytest.fixture(scope="module")
def spec() -> dict[str, Any]:
    client = TestClient(create_app(make_settings()), base_url="http://testserver:8000")
    response = client.get("/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


def test_the_introductions_are_said_to_be_changed(spec: dict[str, Any]) -> None:
    # CC BY-SA asks for it wherever the text is passed on, and nothing in the text itself shows it
    told = " ".join(spec["components"]["schemas"]["IntroductionOut"]["description"].split())

    assert "shortened, and remains of templates and empty brackets are taken out" in told


@pytest.mark.parametrize("field", ["title", "summary", "description"])
def test_the_spec_names_and_describes_the_service(spec: dict[str, Any], field: str) -> None:
    assert spec["info"][field].strip()


def test_the_spec_carries_the_package_version(spec: dict[str, Any]) -> None:
    assert spec["info"]["version"] == __version__


def test_every_declared_tag_is_described_and_used(spec: dict[str, Any]) -> None:
    operations = [operation for path in spec["paths"].values() for operation in path.values()]
    used = {tag for operation in operations for tag in operation["tags"]}
    declared = {tag["name"]: tag.get("description", "") for tag in spec["tags"]}

    assert declared, "no tags declared"
    assert set(declared) == used
    assert all(description.strip() for description in declared.values())


def test_every_operation_has_a_tag_and_a_summary(spec: dict[str, Any]) -> None:
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            assert operation.get("tags"), f"{method.upper()} {path} has no tag"
            assert operation.get("summary", "").strip(), f"{method.upper()} {path} has no summary"


def test_the_editor_s_routes_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    paths = spec["paths"]
    edited = paths["/api/v1/nodes/{node_id}"]["patch"]["responses"]
    reviewed = paths["/api/v1/documents/{document_id}/review"]["post"]["responses"]
    taken = [
        paths[path]["delete"]["responses"]
        for path in ("/api/v1/nodes/{node_id}", "/api/v1/statements/{statement_id}")
    ]

    assert "details.current" in edited["409"]["description"] and "no_form" in edited["409"]["description"]
    assert "invalid_field" in edited["422"]["description"]
    stated = paths["/api/v1/statements/{statement_id}"]["patch"]["responses"]
    # a statement stands somewhere: an anchor missing is its refusal alone
    assert "anchor_missing" in stated["422"]["description"]
    assert "anchor_missing" not in edited["422"]["description"]
    assert "details.stale" in reviewed["409"]["description"]
    for answers in (reviewed, *taken):
        assert "no_form" not in answers["409"]["description"]
        assert "invalid_field" not in answers.get("422", {}).get("description", "")
    # a rule's (plan M3a I): no form of the sector's, a rule added on its anchors as a statement is
    ruled = paths["/api/v1/rules/{rule_id}"]
    added = paths["/api/v1/documents/{document_id}/rules"]["post"]["responses"]
    assert "details.current" in ruled["patch"]["responses"]["409"]["description"]
    assert "invalid_field" in ruled["patch"]["responses"]["422"]["description"]
    assert "anchor_missing" in added["422"]["description"]
    assert "details.current" in ruled["delete"]["responses"]["409"]["description"]
    for answers in (ruled["patch"]["responses"], added, ruled["delete"]["responses"]):
        assert "no_form" not in answers["409"]["description"]
        assert "file_hidden" in answers["403"]["description"]
    assert "invalid_field" not in ruled["delete"]["responses"].get("422", {}).get("description", "")


def test_the_routes_of_values_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    for path, gone in (("/api/v1/nodes/{node_id}/values", "no_node"),
                       ("/api/v1/statements/{statement_id}/values", "no_statement"),
                       ("/api/v1/specifications/{specification_id}/values", "no_specification")):  # fmt: skip
        answers = spec["paths"][path]["put"]["responses"]
        assert gone in answers["404"]["description"] and "file_hidden" in answers["403"]["description"]
        for refusal in ("details.current", "job_open", "frozen", "not_extracted"):
            assert refusal in answers["409"]["description"], (path, refusal)
        assert "no_form" not in answers["409"]["description"]  # the values' form is every sector's
        assert "invalid_field" in answers["422"]["description"]


def test_a_specification_s_edit_names_the_refusals_it_gives(spec: dict[str, Any]) -> None:
    answers = spec["paths"]["/api/v1/specifications/{specification_id}"]["patch"]["responses"]

    assert "no_specification" in answers["404"]["description"]
    assert "file_hidden" in answers["403"]["description"]
    for refusal in ("details.current", "job_open", "frozen", "not_extracted"):
        assert refusal in answers["409"]["description"], refusal
    assert "invalid_field" in answers["422"]["description"]


def test_the_routes_of_freezing_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    paths = spec["paths"]
    started = [paths[f"/api/v1/documents/{{document_id}}/{route}"]["post"]["responses"] for route in (
        "extraction", "repair",
    )]  # fmt: skip
    copied = paths["/api/v1/documents/{document_id}/draft-copy"]["post"]["responses"]
    set_ = [paths[path]["patch"]["responses"] for path in (
        "/api/v1/documents/{document_id}", "/api/v1/documents/{document_id}/work",
    )]  # fmt: skip

    for answers in started:
        assert (
            "frozen" in answers["409"]["description"] and "not_extractable" in answers["409"]["description"]
        )
    assert "vocabulary_changed" in copied["409"]["description"]
    for answers in set_:
        assert "invalid_field" in answers["422"]["description"]


def test_the_routes_name_their_404(spec: dict[str, Any]) -> None:
    paths = spec["paths"]
    read = [paths[path]["get"]["responses"] for path in (
        "/api/v1/accounts/{account_id}", "/api/v1/accounts/{account_id}/keys",
    )]  # fmt: skip

    for answers in read:
        assert "no_account" in answers["404"]["description"]


def test_info_names_the_service_its_version_and_what_visitors_may_do() -> None:
    # the start page asks it before anyone signs in: PUBLIC_ACCESS decides what it offers a visitor
    client = TestClient(create_app(make_settings()), base_url="http://testserver:8000")

    response = client.get("/api/v1/info")

    assert response.status_code == 200
    assert response.json() == {
        "name": "Curricarta",
        "version": __version__,
        "public_access": "off",
        "max_upload_mb": 50,
    }


def test_info_names_the_upload_limit_so_the_page_checks_a_file_before_sending_it() -> None:
    client = TestClient(create_app(make_settings(max_upload_mb=12)), base_url="http://testserver:8000")

    assert client.get("/api/v1/info").json()["max_upload_mb"] == 12


def test_info_says_when_visitors_may_look_things_up() -> None:
    client = TestClient(create_app(make_settings(public_access="lookup")), base_url="http://testserver:8000")

    assert client.get("/api/v1/info").json()["public_access"] == "lookup"


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/docs/oauth2-redirect"])
def test_no_documentation_page_loads_assets_from_third_parties(path: str) -> None:
    # FastAPI's pages pull scripts, styles and fonts from CDNs into the visitor's browser
    client = TestClient(create_app(make_settings()), base_url="http://testserver:8000")

    assert client.get(path).status_code == 404


def test_the_routes_of_assessments_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    # plan M3a J: an edit's and a set's refusals as a node's, a taking away's without a field
    paths = spec["paths"]
    edits = [paths["/api/v1/assessments/{assessment_id}"]["patch"]["responses"],
             paths["/api/v1/documents/{document_id}/assessments"]["post"]["responses"],
             paths["/api/v1/assessments/{assessment_id}/values"]["put"]["responses"]]  # fmt: skip
    taken = paths["/api/v1/assessments/{assessment_id}"]["delete"]["responses"]
    for answers in (*edits, taken):
        assert "file_hidden" in answers["403"]["description"]
        for refusal in ("details.current", "job_open", "frozen", "not_extracted"):
            assert refusal in answers["409"]["description"], refusal
        assert "no_form" not in answers["409"]["description"]  # an assessment's fields are no profile's
    assert all("invalid_field" in answers["422"]["description"] for answers in edits)
    assert "422" not in taken or "invalid_field" not in taken["422"]["description"]
    assert "no_assessment" in taken["404"]["description"]


def test_the_routes_of_placements_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    # plan M3a K: a set of a node's placements and of a placement's values refused as a node's values are
    paths = spec["paths"]
    node = paths["/api/v1/nodes/{node_id}/placements"]["put"]["responses"]
    values = paths["/api/v1/placements/{placement_id}/values"]["put"]["responses"]
    for answers in (node, values):
        assert "file_hidden" in answers["403"]["description"]
        for refusal in ("stale_revision", "details.current", "job_open", "frozen", "not_extracted"):
            assert refusal in answers["409"]["description"], refusal
        assert "invalid_field" in answers["422"]["description"]
    assert "no_node" in node["404"]["description"]
    assert "no_placement" in values["404"]["description"]


def test_the_route_of_a_concept_proposed_by_hand_names_the_refusals_it_gives(spec: dict[str, Any]) -> None:
    path = "/api/v1/documents/{document_id}/interpretation/concepts"
    named = {
        "403": ("file_hidden",), "404": ("no_document", "no_link"), "422": ("invalid_field",),
        "409": ("label_taken (details.concepts", "concept_decided", "stale_revision", "holder_unfit"),
    }  # fmt: skip
    for status, codes in named.items():
        for code in codes:
            assert code in spec["paths"][path]["post"]["responses"][status]["description"], (status, code)


def test_the_routes_of_alignments_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    paths = spec["paths"]
    at = "/api/v1/concepts/{concept_id}/alignments"
    named: dict[str, dict[str, tuple[str, ...]]] = {
        "/api/v1/alignments/run": {
            "403": ("not_editor", "no_budget"),
            "409": ("interpretation_locked", "authority_not_loaded", "nothing_to_ask"),
            "429": ("too_many_jobs", "too_many_starts"),
        },
        "/api/v1/alignments/{alignment_id}/review": {
            "403": ("not_editor",), "404": ("no_alignment",), "422": ("invalid_field",),
            "409": ("stale_revision", "exact_match_exists (details.alignment_id"),
        },
        at: {
            "403": ("not_editor",), "404": ("no_concept",), "422": ("invalid_field",),
            "409": ("stale_revision", "concept_not_confirmed", "no_such_target", "exact_match_exists"),
        },
        f"{at}/close": {
            "403": ("not_editor",), "404": ("no_concept",),
            "409": ("stale_revision", "concept_not_confirmed", "no_open_case", "proposal_waiting"),
        },
    }  # fmt: skip
    for path, answers in named.items():
        for status, codes in answers.items():
            for code in codes:
                assert code in paths[path]["post"]["responses"][status]["description"], (path, code)
    for path in (
        "/api/v1/alignments/run",
        "/api/v1/alignments/counts",
        "/api/v1/alignments/review",
        "/api/v1/authority/{system}",
    ):
        assert "not_editor" in paths[path]["get"]["responses"]["403"]["description"]


def test_the_routes_of_batches_name_the_refusals_they_give(spec: dict[str, Any]) -> None:
    named: dict[str, dict[str, tuple[str, ...]]] = {
        "": {
            "403": ("not_editor",),
            "200": ("request_key",),
            "409": ("too_many_batches", "key_taken"),
            "422": (
                "sector_missing",
                "no_way_to_fetch",
                "unknown_source",
                "unknown_sector",
                "unknown_region",
            ),
        },
        "/{batch_id}/release": {
            "403": ("not_editor", "not_payer"),
            "404": ("no_batch",),
            "409": (
                "not_ready",
                "figures_changed",
                "figures_pending",
                "figures_missing",
                "host_rests",
                "details.rests_until",
                "nothing_to_read",
            ),
            "422": ("cap_too_low",),
        },
        "/{batch_id}/retry": {
            "403": ("not_editor", "not_payer"),
            "404": ("no_batch",),
            "409": ("not_ready", "still_reading", "nothing_to_retry", "too_many_batches"),
        },
        "/{batch_id}/cancel": {"403": ("not_editor",), "404": ("no_batch",), "409": ("batch_done",)},
    }
    for tail, answers in named.items():
        responses = spec["paths"][f"/api/v1/batches{tail}"]["post"]["responses"]
        for status, codes in answers.items():
            for code in codes:
                assert code in responses[status]["description"], (tail, code)
    # that the cap can be passed, and by what alone
    spending = spec["components"]["schemas"]["SpendingOut"]
    assert "bills beyond its" in spending["description"]
    assert set(spending["properties"]) == {"cap_tokens", "spent_tokens", "reserved_tokens", "left_tokens"}
