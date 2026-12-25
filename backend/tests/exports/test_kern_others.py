"""The Kern export of a published document for others (app/exports/kern_others.py, plan M4v A3): built of rows
read for others alone, kept nowhere, and stating of each value how far it is reviewed. A synthetic document
(app/exports/measure_kern.py), the real child. What the rows hold: tests/test_page_and_export.py."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from rdflib import RDF, Graph, URIRef

from app.exports import kern_export
from app.exports.kern_export import ExportUnnamed, KernExporter
from app.exports.kern_others import turtle_for_others
from app.exports.kern_rdf import CUR
from app.exports.kern_rows import KernRows
from app.exports.measure_kern import synthetic_rows
from app.exports.mem_export import ExportUnavailable
from tests.exports import kern_children
from tests.exports.test_kern_export import counting, exporter, stored

pytestmark = pytest.mark.anyio
__all__ = ["exporter"]  # the fixture, shared
VALUES = (CUR.LevelAssignment, CUR.TimeSpan, CUR.Workload)


def for_others(values: int = 0) -> KernRows:
    rows = synthetic_rows(nodes=3, statements=6, rights_status="amtlich", values=values)
    rows.document.update({"violations": None, "checked_graph": None})
    return replace(rows, file=None, for_others=True)


async def test_the_file_for_others_is_built_anew_and_kept_nowhere(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started = counting(monkeypatch)

    first, second = [await exporter.build_for_others(for_others(values=4)) for _ in range(2)]

    assert first == second and started == [1, 1]
    assert stored(tmp_path / "store") == []
    assert len(Graph().parse(data=first, format="turtle")) > 100


async def test_the_store_takes_no_file_made_for_others(exporter: KernExporter, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no file is kept"):
        await exporter.export(for_others())

    assert stored(tmp_path / "store") == []


async def test_the_owner_s_rows_make_no_file_for_others() -> None:
    with pytest.raises(ValueError, match="who edits the document"):
        turtle_for_others(synthetic_rows(nodes=1, statements=1))


def _draft(rows: KernRows) -> None:
    rows.document["frozen_at"] = None


def _unnamed(rows: KernRows) -> None:
    rows.specifications[0]["iri"] = None


@pytest.mark.parametrize(("change", "error"), [(_draft, ValueError), (_unnamed, ExportUnnamed)])
async def test_a_draft_or_a_row_of_no_iri_makes_none(
    exporter: KernExporter, change: Callable[[KernRows], None], error: type[Exception]
) -> None:
    rows = for_others()
    change(rows)

    with pytest.raises(error):
        await exporter.build_for_others(rows)


async def test_a_build_broken_in_its_child_is_none(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kern_export, "build_child_for_others", kern_children.breaking)

    with pytest.raises(ExportUnavailable):
        await exporter.build_for_others(for_others())


def test_each_value_says_how_far_it_is_reviewed() -> None:
    rows = for_others(values=6)

    graph = Graph().parse(data=turtle_for_others(rows), format="turtle")

    held = [value for kind in VALUES for value in graph.subjects(RDF.type, kind)]
    assert len(held) > 15
    status = URIRef("https://w3id.org/wlo/curriculum/vocab#rev_confirmed")
    assert {tuple(graph.objects(value, CUR.reviewStatus)) for value in held} == {(status,)}


def test_its_head_says_what_it_is_not_and_nothing_of_the_check() -> None:
    head = [line for line in turtle_for_others(for_others()).decode().splitlines() if line.startswith("#")]

    assert head[0].endswith("for readers of the published document")
    assert head[-1] == "# the wordings are in it by the rights status of their source: amtlich"
    assert "# not the whole document" in "\n".join(head)
    assert "violation" not in "".join(head) and "graph" not in "".join(head)
