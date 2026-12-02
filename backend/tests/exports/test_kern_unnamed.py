"""A frozen document whose rows lack an IRI the frozen naming asks for is unnamed (app/exports/kern_export.py,
``unnamed``): of every kind the naming names by its IRI (app/exports/kern_naming.py), and of the rows the
graph states alone - what the builder leaves out needs no name. A synthetic document with the second layer
(app/exports/measure_kern.py)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.core.storage import FileSystemStorage
from app.core.storage_async import AsyncStorage
from app.exports import kern_export
from app.exports.kern_export import ExportUnnamed, KernExporter, unnamed
from app.exports.kern_naming import frozen_naming
from app.exports.kern_rdf import kern_graph
from app.exports.kern_rows import KernRows
from app.exports.measure_kern import synthetic_rows
from tests.support import make_settings

REJECTED = "https://w3id.org/wlo/curriculum/vocab#rev_rejected"
WORK: dict[str, Any] = {"id": "w", "iri": "https://example.org/kk/work/1", "title": "Synthese"}
NO_IRI: dict[str, Any] = {"iri": None}


def named_rows() -> KernRows:
    """A document with a row of each kind the frozen naming names, each with its IRI."""
    rows = synthetic_rows(20, 40, values=20)
    [specification] = rows.specifications
    variant = {"id": "v", "iri": f"{specification['iri']}/variant/a", "specification_id": specification["id"],
               "label": "A", "variant_kind_iri": REJECTED}  # fmt: skip
    return replace(rows, work=WORK, variants=[variant])


def without_iri(kind: str) -> KernRows:
    """The rows with one of ``kind`` unnamed."""
    rows = named_rows()
    match kind:
        case "work":
            return replace(rows, work=WORK | NO_IRI)
        case "document":
            return replace(rows, document=rows.document | NO_IRI)
    held = getattr(rows, f"{kind}s")
    last = held[-1] | NO_IRI if isinstance(held[-1], dict) else replace(held[-1], iri=None)
    changed: dict[str, Any] = {f"{kind}s": [*held[:-1], last]}
    return replace(rows, **changed)


@pytest.mark.parametrize(
    "kind",
    ["work", "document", "specification", "variant", "node", "statement", "rule", "assessment", "placement"],
)
def test_a_row_of_no_iri_the_frozen_naming_refuses_makes_the_document_unnamed(kind: str) -> None:
    rows = without_iri(kind)

    with pytest.raises(ValueError, match="has no IRI"):
        kern_graph(rows, frozen_naming())
    assert unnamed(rows)


def test_a_document_whose_rows_are_named_is_not_unnamed() -> None:
    rows = named_rows()

    assert not unnamed(rows)
    kern_graph(rows, frozen_naming())


def test_a_rejected_assessment_its_part_and_a_rejected_placement_need_no_name() -> None:
    # the graph leaves them out (app/exports/kern_assessments.py, kern_placements.py)
    rows = named_rows()
    whole, part, placement = rows.assessments[0], rows.assessments[1], rows.placements[0]
    left_out = replace(whole, iri=None, stated=replace(whole.stated, review_status=REJECTED))
    below = replace(part, iri=None, parent_kind="assessment", parent_id=whole.id)
    rejected = replace(placement, iri=None, stated=replace(placement.stated, review_status=REJECTED))
    rows = replace(rows, assessments=[left_out, below], placements=[rejected, *rows.placements[1:]])

    kern_graph(rows, frozen_naming())
    assert not unnamed(rows)


@pytest.mark.anyio
async def test_a_document_whose_rule_has_no_iri_is_unnamed_and_nothing_is_built(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started: list[int] = []
    monkeypatch.setattr(kern_export, "run_in_child", lambda *_, **__: started.append(1))
    exporter = KernExporter(AsyncStorage(FileSystemStorage(tmp_path)), make_settings(storage_dir=tmp_path))

    with pytest.raises(ExportUnnamed):
        await exporter.export(without_iri("rule"))
    assert started == []
