"""The fingerprint of a kept Kern export (app/exports/kern_export.py): what a frozen revision's output may
still change by, and nothing else."""

from dataclasses import replace

import pytest

from app.exports import kern_export
from app.exports.kern_export import fingerprint
from app.exports.kern_rdf import KERN_GRAPH_VERSION
from app.exports.measure_kern import synthetic_rows


def test_the_fingerprint_is_of_what_may_change_after_the_freeze_not_of_the_iris(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = synthetic_rows(nodes=1, statements=1)
    renamed = synthetic_rows(nodes=1, statements=1, base="https://example.org/other/doc/1")
    before = fingerprint(rows)

    assert fingerprint(renamed) == before  # the key names the document and its revision
    rows.document["violations"] = 2
    assert fingerprint(rows) != before
    rows.document["violations"] = 0
    monkeypatch.setattr(kern_export, "_RDFLIB", "0.0.0")
    assert fingerprint(rows) != before
    monkeypatch.undo()
    monkeypatch.setattr(kern_export, "KERN_GRAPH_VERSION", KERN_GRAPH_VERSION + 1)
    assert fingerprint(rows) != before  # the graph's builder


def test_the_fingerprint_is_of_what_the_rules_read_off_the_vocabulary() -> None:
    # a unit's and a requirement's concept is found by its notation as the rows are read: a release of the
    # vocabulary may name another, the frozen row unchanged
    rows = synthetic_rows(nodes=20, statements=1, values=1)
    first, second = rows.rules
    units = [replace(rule, amount_unit=unit) for rule, unit in ((first, "urn:a"), (second, "urn:b"))]
    before = fingerprint(replace(rows, rules=units))

    assert fingerprint(replace(rows, rules=units[::-1])) == before  # in no order
    other_unit = [units[0], replace(units[1], amount_unit="urn:c")]
    required = [units[0], replace(units[1], requirement_kind="urn:d")]
    moved = [replace(units[0], amount_unit="urn:b"), replace(units[1], amount_unit="urn:a")]
    assert before not in {fingerprint(replace(rows, rules=each)) for each in (other_unit, required, moved)}
