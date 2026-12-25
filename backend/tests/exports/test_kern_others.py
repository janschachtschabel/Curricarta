"""The Kern export of a published document for others (app/exports/kern_others.py, plan M4v A3): built of rows
read for others alone, kept under a key of its own, and stating of each value how far it is reviewed. A
synthetic document (app/exports/measure_kern.py), the real child. What the rows hold:
tests/test_page_and_export.py."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from rdflib import RDF, Graph, URIRef

from app.exports import concepts_child, kern_export, kern_others
from app.exports.kern_export import ExportUnnamed, KernExporter, key_of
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


async def test_the_file_for_others_is_kept_and_not_built_again(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started = counting(monkeypatch)
    rows = for_others(values=4)

    first, second = [await exporter.export(rows) for _ in range(2)]

    assert first == second and started == [1]
    [file] = stored(tmp_path / "store")
    assert file.read_bytes() == turtle_for_others(rows)
    assert len(Graph().parse(data=file.read_bytes(), format="turtle")) > 100


async def test_no_key_is_of_both_versions_and_what_may_change_makes_another() -> None:
    def key(**document: object) -> str:
        rows = for_others()
        rows.document.update({"id": UUID(int=1)} | document)
        return key_of(rows)

    ours = for_others()
    ours.document["id"] = UUID(int=1)
    # rows alike in all but whom they are for
    owners = key_of(replace(ours, for_others=False))
    changed = {
        key(rights_status="offen_lizenziert"), key(supersedes_iri="https://example.org/doc/vorher"),
        key(revision=2), key(source_url="https://example.org/plan.pdf"),
    }  # fmt: skip

    assert key() == key_of(ours) != owners
    assert len(changed | {key(), owners}) == 6
    assert "others" in key() and "others" not in owners


async def test_others_take_one_child_and_leave_the_other_to_who_edits(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy, ended = asyncio.Event(), asyncio.Event()
    started: list[str] = []

    async def run(target: Any, *_: Any, **__: Any) -> bytes:
        started.append(target.__module__)
        if target is kern_others.run_child:
            busy.set()
            await ended.wait()
        return b"made"

    monkeypatch.setattr(kern_export, "run_in_child", run)
    async with asyncio.timeout(20):  # a hang's end alone
        others = [asyncio.create_task(exporter.export(for_others())) for _ in range(3)]  # three documents
        try:
            await busy.wait()
            waiting = asyncio.create_task(_built(exporter, uuid4()))  # another account's concepts
            await exporter.export(synthetic_rows(nodes=1, statements=1))
            await _built(exporter, None)  # an editor's concepts
            beside = list(started)
        finally:
            ended.set()
        await asyncio.gather(*others, waiting)

    assert beside == ["app.exports.kern_others", "app.exports.kern_child", "app.exports.concepts_child"]


async def _built(exporter: KernExporter, account: UUID | None) -> bytes:
    async with exporter.slot(account) as deadline:
        return await exporter.build(concepts_child.run_child, (), uuid4(), deadline)


async def test_an_account_waits_for_one_file_at_a_time(exporter: KernExporter) -> None:
    """However many it asks for, another account's turn is the next."""
    one, other = uuid4(), uuid4()
    order: list[str] = []

    async def ask(name: str, account: UUID) -> None:
        async with exporter.slot(account):
            order.append(name)

    async with asyncio.timeout(20):
        async with exporter.slot(one):
            asked = []
            for name, account in (("second", one), ("third", one), ("the other's", other)):
                asked.append(asyncio.create_task(ask(name, account)))
                await asyncio.sleep(0)  # each in its place
        await asyncio.gather(*asked)

    assert order == ["the other's", "second", "third"]


async def test_a_place_not_had_in_time_is_no_export_and_is_given_back(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kern_export, "REQUEST_S", 0.0)
    monkeypatch.setattr(kern_export, "MIN_WAIT_S", 0.05)
    one = uuid4()
    async with asyncio.timeout(20):
        async with exporter.slot(one):
            for account in (one, uuid4()):
                with pytest.raises(ExportUnavailable):
                    async with exporter.slot(account):
                        pytest.fail("two at once")
        async with exporter.slot(one):
            pass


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
        await exporter.export(rows)


async def test_a_build_broken_in_its_child_is_none(
    exporter: KernExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kern_export, "build_child_for_others", kern_children.breaking)

    with pytest.raises(ExportUnavailable):
        await exporter.export(for_others())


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
