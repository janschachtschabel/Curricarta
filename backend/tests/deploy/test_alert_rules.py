"""deploy/alerts/curricarta.rules.yaml: the alert rules for the operators' Prometheus, read off the file.

No Prometheus runs here: the rules are held to what the service exports - the series, the label values
the code sets - and to how its gauges are meant to be read.
"""

import re
from typing import Any, get_args

import pytest
import yaml  # type: ignore[import-untyped]
from prometheus_client import REGISTRY, CollectorRegistry, Info

from app.api.app import job_kinds
from app.api.internal import QUEUE_READ_EVERY_S
from app.batches.reckon_job import KIND as RECKON_KIND
from app.conversion.job import DOCLING_KIND
from app.core import metrics
from app.db.authority import Source
from app.domain.batches import ItemState
from app.pipeline.extraction import BATCH_KIND as BATCH_EXTRACT_KIND
from app.pipeline.interpretation import EMBED_KIND
from app.sources.fetch_job import LISTED_KIND
from tests.deploy.files import HELM, ROOT

RULES_FILE = "deploy/alerts/curricarta.rules.yaml"
TEXT = (ROOT / RULES_FILE).read_text(encoding="utf-8")
HEADER = TEXT.split("groups:", 1)[0]
RULES: list[dict[str, Any]] = [rule for group in yaml.safe_load(TEXT)["groups"] for rule in group["rules"]]

METRIC = re.compile(r"\bcurricarta_[a-z0-9_]+")
SELECTOR = re.compile(r"\b(curricarta_[a-z0-9_]+)\{([^}]*)\}")
MATCHER = re.compile(r'([a-z_]+)\s*(=~|!~|!=|=)\s*"([^"]*)"')
# The kinds of a batch's own: an older configuration of the workers does not name them
STEPS = {LISTED_KIND, RECKON_KIND, BATCH_EXTRACT_KIND}
SUFFIXES = {"counter": ("_total",), "histogram": ("_bucket", "_count", "_sum"), "gauge": ("",)}
# The values the code sets, per series and label (app/core/metrics.py)
SET_BY_THE_CODE = {
    ("curricarta_jobs_total", "outcome"): set(get_args(metrics.JobOutcome)),
    ("curricarta_llm_requests_total", "outcome"): set(get_args(metrics.LLMOutcome)),
    ("curricarta_http_requests_total", "status"): {str(code) for code in range(100, 600)},
    ("curricarta_queue_jobs", "status"): set(metrics.QUEUE_STATUSES),
    ("curricarta_authority_released_timestamp_seconds", "source"): set(get_args(Source)),
    ("curricarta_batch_items", "state"): set(get_args(ItemState)),
}


def exported(registry: CollectorRegistry = REGISTRY) -> dict[str, str]:
    """Each series the service exports, by its name in a query, with its metric's type."""
    series = {}
    for family in registry.collect():
        if family.name.startswith("curricarta_"):
            assert family.type in SUFFIXES, (
                f"{family.name} is of type {family.type!r}: say in SUFFIXES which series it exports"
            )
            for suffix in SUFFIXES[family.type]:
                series[family.name + suffix] = family.type
    return series


def test_a_metric_of_a_type_the_check_does_not_know_is_named_not_a_crash() -> None:
    registry = CollectorRegistry()
    Info("curricarta_made_up", "A metric of a type SUFFIXES does not list", registry=registry)

    with pytest.raises(AssertionError, match=r"curricarta_made_up.*'info'.*SUFFIXES"):
        exported(registry)


def test_every_rule_reads_only_series_the_service_exports() -> None:
    series = exported()

    for rule in RULES:
        named = METRIC.findall(rule["expr"])
        assert named, rule["alert"]
        assert set(named) <= set(series), (rule["alert"], set(named) - set(series))


def test_every_label_value_a_rule_selects_is_one_the_code_sets() -> None:
    selected = 0
    for rule in RULES:
        for name, matchers in SELECTOR.findall(rule["expr"]):
            for label, _, value in MATCHER.findall(matchers):
                known = SET_BY_THE_CODE[name, label]
                # each alternative of a regular expression matches a value, a plain value is one
                for alternative in value.split("|"):
                    assert any(re.fullmatch(alternative, one) for one in known), (rule["alert"], label, value)
                selected += 1

    assert selected >= 4  # the matchers were found: a pattern that read none would pass any file


def test_every_alert_waits_before_it_fires_names_its_severity_and_says_what_to_do() -> None:
    for rule in RULES:
        assert re.fullmatch(r"[1-9][0-9]*[smh]", rule.get("for", "")), rule["alert"]
        assert rule["labels"]["severity"] in {"warning", "critical"}, rule["alert"]
        assert rule["annotations"]["summary"].strip(), rule["alert"]
        assert rule["annotations"]["description"].strip(), rule["alert"]


# When a replica last read the queue: its own time, not one the replicas share
READ_AT = "curricarta_queue_read_timestamp_seconds"
# A replica's queue values count while its last good read, as of the scrape that took them, is at
# most two of its read intervals old; a replica whose reads fail keeps its last values and drops
# out. timestamp() is the scrape's time: time() would drop a healthy replica between two scrapes a
# minute apart, Prometheus' default
FRESH = f"and on (instance) (timestamp({READ_AT}) - {READ_AT} < {2 * QUEUE_READ_EVERY_S:g})"


def shared_gauges(*parts: str) -> set[str]:
    """The gauges every API replica reads alike from the database: the queue's, the authority data's, the
    batches'."""
    exported_gauges = {name for name, kind in exported().items() if kind == "gauge"}
    named = parts or ("queue", "authority", "batch")
    return {name for name in exported_gauges if any(f"_{part}_" in name for part in named)} - {READ_AT}


def test_a_gauge_every_replica_reports_is_read_as_one_value() -> None:
    # every API replica reads the same tables: a sum would count them once per replica
    assert shared_gauges() == {
        "curricarta_queue_jobs",
        "curricarta_queue_oldest_waiting_seconds",
        "curricarta_authority_released_timestamp_seconds",
        "curricarta_authority_last_load_failed",
        "curricarta_batch_items",
        "curricarta_batch_standing_seconds",
    }

    for rule in RULES:
        expr = rule["expr"]
        for found in METRIC.finditer(expr):
            if found.group(0) in shared_gauges():
                before = expr[: found.start()]
                assert re.search(r"\bmax(\s+by\s*\([^)]*\))?\s*\(\s*$", before), rule["alert"]


def test_a_replica_whose_values_are_stale_is_left_out() -> None:
    reading = [rule for rule in RULES if set(METRIC.findall(rule["expr"])) & shared_gauges()]
    assert reading

    for rule in reading:
        # inside the max: the gauge, then the condition on the same replica
        expr = " ".join(rule["expr"].split())
        inside = (
            r"\bmax(\s+by\s*\([^)]*\))?\s*\(\s*curricarta_(queue|authority|batch)_[a-z_]+(\{[^}]*\})? "
            + re.escape(FRESH)
            + r"\s*\)"
        )
        assert re.search(inside, expr), rule["alert"]


def test_a_batch_that_stands_still_is_alerted_with_its_commonest_cause() -> None:
    # after an update a worker keeps the WORKER_KINDS it was given: the jobs of a batch then wait for good
    [rule] = [rule for rule in RULES if rule["alert"] == "CurricartaBatchStuck"]
    said = rule["annotations"]["description"]

    assert set(METRIC.findall(rule["expr"])) == {"curricarta_batch_standing_seconds", READ_AT}
    assert re.search(r"> 3600$", rule["expr"].strip())
    # a batch released after a long wait counts from its last step until the beat starts the next
    assert rule["for"] == "10m"
    assert "WORKER_KINDS" in said
    assert {kind for kind in STEPS if kind in said} == STEPS
    # its other sign: 0 in a process without a beat, so an age of decades where no worker beats at all
    assert "curricarta_beat_timestamp_seconds" in said and re.search(r"\b0\b", said)


def test_a_job_waiting_for_an_embedder_is_alerted() -> None:
    # with EMBEDDING_MODELS set and no embedder there, embed.run waits for good and the document's
    # interpretation stays open: the rule on the waiting time takes every kind, the API names this one in its
    # gauges, and the alert says which deployment takes the kinds the ordinary worker does not
    [rule] = [rule for rule in RULES if rule["alert"] == "CurricartaQueueStalled"]
    [age] = re.findall(r"curricarta_queue_oldest_waiting_seconds(\{[^}]*\})?", rule["expr"])

    assert age == ""  # no matcher: every kind
    assert re.search(r"\bmax by \(kind\)", rule["expr"])
    assert {EMBED_KIND, DOCLING_KIND} <= job_kinds()
    assert EMBED_KIND in rule["annotations"]["description"]
    assert DOCLING_KIND in rule["annotations"]["description"]


def test_authority_data_is_stale_by_its_source_s_pace_and_a_failed_load_is_told_by_source() -> None:
    # by source, and by comparison alone: a source never loaded has no series, so neither finds one of it
    rules = {rule["alert"]: rule for rule in RULES}
    stale, failed = (
        " ".join(rules[name]["expr"].split())
        for name in ("CurricartaAuthorityStale", "CurricartaAuthorityLoadFailed")
    )

    def older_than(days: int, matcher: str) -> str:
        gauge = f"curricarta_authority_released_timestamp_seconds{{{matcher}}}"
        return f"time() - max by (source) ({gauge} {FRESH} ) > {days} * 86400"

    # Wikidata, GND and Wikipedia come every few months or weeks, ESCO's versions years apart, the KldB's a
    # decade: no age of it says that a newer one is there
    assert (
        stale
        == f"{older_than(400, 'source=~"wikidata|gnd|wikipedia"')} or {older_than(900, 'source="esco"')}"
    )
    assert re.fullmatch(r"max by \(source\) \(curricarta_authority_last_load_failed .*\) > 0", failed)


def test_a_queue_no_replica_reports_is_an_alert_of_its_own() -> None:
    # labelled gauges render nothing before their first read: with no replica reading the queue,
    # every rule on it would stay silent
    absent = [rule for rule in RULES if rule["expr"].lstrip().startswith("absent(")]
    assert len(absent) == 1
    assert set(METRIC.findall(absent[0]["expr"])) & shared_gauges("queue")
    assert absent[0]["for"] == "10m"
    # a replica that is down exports nothing at all: that is the operator's alert on up
    assert re.search(r"\bup\b", HEADER)


def test_the_rules_read_the_same_through_helm_s_tpl_and_in_prometheus() -> None:
    # a chart may render the file through tpl, where {{ $labels.kind }} would be Helm's; escaped for
    # Helm, Prometheus' rule_files would read the escape. The alert keeps kind as a label (max by)
    assert "{{" not in TEXT and "}}" not in TEXT


def test_the_helm_example_points_at_the_rules() -> None:
    assert HELM["monitoring"]["prometheusRule"] == {"enabled": True, "rulesFile": RULES_FILE}
    assert (ROOT / RULES_FILE).is_file()
