"""A frozen document's Kern export made and kept (plan M3a C1, E6: a synchronous GET, no job).

The rows (app/exports/kern_rows.py) are read by the caller, who lets its database connection go before the
build: the graph under the document's stored IRIs, written as Turtle in a child process
(app/exports/kern_child.py) within KERN_EXPORT_TIMEOUT_S, its rows handed over as a file - a pickle of a long
document as an argument of the spawn would fill the pipe the child drains only once it has started
(app/pipeline/shacl.py). The Turtle is kept in the store under a key of the document, its revision and a
fingerprint of what may change its output once the document is frozen: the builder's version and the graph's
(KERN_EXPORT, KERN_GRAPH_VERSION), rdflib's, the rights status, the violations the editors accepted, where it
came from, its regions (``_MAY_CHANGE``) and its rules' units and requirements. Asked again, the kept bytes go
out: a frozen revision's rows change no more. No SHACL check runs here: X5 checked the same graph under its
draft names, and freezing asks for that check (plan M3a E6; test_kern_naming.py holds the two graphs alike) -
under the graph's version it recorded, which the file and the answer name where it is not the builder's now
(app/exports/kern_child.py, ``checked_under``).

What others read of a published document (app/exports/kern_others.py, plan M4v A3) is built anew each time and
kept nowhere, as the concepts export is: the store holds the files of who edits it alone, so that none is ever
answered with the other's.

A document frozen before its specifications, variants or rules were named is ``ExportUnnamed`` until ``python
-m app.db.name_frozen`` named them - one whose assessments or placements a replica of an earlier image left
unnamed for good: a draft copy of it, frozen, is exported; a build past its time or broken in its child is
``ExportUnavailable``. One build of a key at a time in a process, two children at most beside each other, a
request's waits and the build within REQUEST_S, as the MEM export's (app/exports/mem_export.py) - which counts
its own two apart, so a process may run four export children at once. Two replicas building the same key write
the same bytes. The concepts export (app/exports/concepts_child.py) is built by one of the same two children,
one such build at a time, so that a Kern export finds the other, and kept nowhere (``KernExporter.build``).
"""

import asyncio
import hashlib
import logging
import pickle
import shutil
import tempfile
import weakref
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from uuid import UUID

from app.core.child import ChildLog, said_out_of_memory
from app.core.child import run_in_child as run_in_child  # the start a test counts here
from app.core.settings import Settings
from app.core.storage_async import AsyncStorage
from app.exports import mem_export
from app.exports.kern_child import ANSWER, KERN_EXPORT, run_child
from app.exports.kern_naming import named_by_iri
from app.exports.kern_others import run_child as run_child_for_others
from app.exports.kern_rdf import KERN_GRAPH_VERSION
from app.exports.kern_rows import KernRows
from app.exports.mem_export import Exported, ExportUnavailable

log = logging.getLogger(__name__)
CHILDREN_AT_ONCE = 2
REQUEST_S = mem_export.REQUEST_S  # the same edge in front of both exports
MIN_WAIT_S = mem_export.MIN_WAIT_S
_RDFLIB = version("rdflib")  # the serializer's: another may write other bytes
build_child = run_child  # the child's target (a test starts another)
build_child_for_others = run_child_for_others
# what a frozen revision's rows may still say otherwise: its rights status and an import's licence (migration
# 0031), its register entry's address, the violations counted - and its regions, read off the vocabulary, as
# its rules' units and requirements are (``fingerprint``)
_MAY_CHANGE = ("rights_status", "violations", "source_url", "mem_attribution", "mem_licence", "region_iris")


class ExportUnnamed(Exception):
    """A row of the frozen document the graph states has no IRI, as the module says."""


class _Crashed(Exception):
    """The build raised in its child, or the child ended without its file."""


def unnamed(rows: KernRows) -> bool:
    """Whether a row the frozen naming names by its IRI has none (app/exports/kern_naming.py)."""
    return any(row["iri"] is None for row in named_by_iri(rows))


def _to_be_exported(rows: KernRows) -> None:
    document = rows.document
    if document["frozen_at"] is None:
        raise ValueError(f"the document {document['id']} is not frozen: a draft is not exported")
    if unnamed(rows):
        raise ExportUnnamed(f"a row of the document {document['id']} has no IRI")


def fingerprint(rows: KernRows) -> str:
    """What the export's output depends on beside the rows a frozen revision keeps, as a digest."""
    document = rows.document
    read_off = sorted(f"{rule.id} {rule.amount_unit} {rule.requirement_kind}" for rule in rows.rules)
    may_change = (*(str(document[name]) for name in _MAY_CHANGE), *read_off)
    parts = (KERN_EXPORT, str(KERN_GRAPH_VERSION), _RDFLIB, *may_change)
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


def export_key(document_id: UUID, revision: int, fingerprint: str) -> str:
    """``exports/<document>/kern-<version>-r<revision>-<16 hex>.ttl``."""
    return f"exports/{document_id}/kern-{KERN_EXPORT.rsplit('/', 1)[1]}-r{revision}-{fingerprint[:16]}.ttl"


class KernExporter:
    """The Kern exports of one process, as the module says."""

    def __init__(self, storage: AsyncStorage, settings: Settings) -> None:
        self._storage, self._settings = storage, settings
        self._timeout_s = settings.kern_export_timeout_s
        self._children = asyncio.Semaphore(CHILDREN_AT_ONCE)
        self._beside = asyncio.Semaphore(CHILDREN_AT_ONCE - 1)  # the other exports' builds (``build``)
        self._making: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()

    async def export(self, rows: KernRows) -> Exported:
        """The kept export of ``rows`` - a frozen document's, read in one snapshot -, made where none is.
        ValueError for the rows others are told (``build_for_others``): the store keeps no file of them."""
        document = rows.document
        if rows.for_others:
            raise ValueError(
                f"the rows of the document {document['id']} are others': no file is kept of them"
            )
        _to_be_exported(rows)
        key = export_key(document["id"], document["revision"], fingerprint(rows))
        lock = self._making.get(key) or self._making.setdefault(key, asyncio.Lock())
        deadline = self._deadline()  # one for both waits, for the key and for a child
        try:
            async with asyncio.timeout_at(deadline):
                await lock.acquire()
        except TimeoutError:
            raise ExportUnavailable("another export of the document took too long") from None
        try:
            if not await self._storage.exists(key):
                await self._storage.put(key, await self._built(build_child, rows, document["id"], deadline))
            return Exported(key)
        finally:
            lock.release()

    async def build_for_others(self, rows: KernRows) -> bytes:
        """The export of a published document's ``rows`` as others are told them, kept nowhere: ``build``."""
        _to_be_exported(rows)
        return await self.build(build_child_for_others, rows, rows.document["id"])

    async def build(self, target: Callable[..., None], rows: object, document_id: UUID) -> bytes:
        """What ``target`` - as ``run_child`` (app/exports/kern_child.py) - makes of ``rows`` in one of the
        process's children, in the time a Kern export has; kept nowhere. ExportUnavailable as there. One at a
        time: the other child is the Kern exports'."""
        deadline = self._deadline()  # one for both waits
        await _turn(self._beside, deadline)
        try:
            return await self._built(target, rows, document_id, deadline)
        finally:
            self._beside.release()

    def _deadline(self) -> float:
        """Until when a request waits: the build's own time comes on top."""
        return asyncio.get_running_loop().time() + max(MIN_WAIT_S, REQUEST_S - self._timeout_s)

    async def _built(
        self, target: Callable[..., None], rows: object, document_id: UUID, deadline: float
    ) -> bytes:
        await _turn(self._children, deadline)
        told = ChildLog.of(self._settings)
        # one mkdir, made here: in a thread, a cancel meanwhile would leave the folder behind
        folder = Path(tempfile.mkdtemp(prefix="kern-rows-"))
        try:
            handed = folder / "rows.pickle"
            await asyncio.to_thread(_hand_over, rows, handed)
            async with asyncio.timeout(self._timeout_s):
                return await run_in_child(
                    target,
                    (str(handed), told),
                    prefix="kern-",
                    read=lambda code, out: _read(told, code, out),
                )
        except TimeoutError:
            log.warning("the export of document %s took longer than %s s", document_id, self._timeout_s)
            raise ExportUnavailable(f"the build took longer than {self._timeout_s} s") from None
        except _Crashed as crashed:
            log.warning("the export of document %s was not built: %s", document_id, crashed)
            raise ExportUnavailable(str(crashed)) from crashed
        finally:
            self._children.release()
            shutil.rmtree(folder, ignore_errors=True)


async def _turn(children: asyncio.Semaphore, deadline: float) -> None:
    try:
        async with asyncio.timeout_at(deadline):
            await children.acquire()
    except TimeoutError:
        raise ExportUnavailable("the children of the process are busy") from None


def _hand_over(rows: object, to: Path) -> None:
    """The pickle written as it is made: each write lets the loop's thread run, ``dumps`` of it all none."""
    with to.open("wb") as file:
        pickle.dump(rows, file, pickle.HIGHEST_PROTOCOL)


def _read(told: ChildLog, exit_code: int | None, out: Path) -> bytes:
    if (out / ANSWER).exists():
        return (out / ANSWER).read_bytes()
    if (out / "crashed.txt").exists():
        error = (out / "crashed.txt").read_text(encoding="utf-8")
        if error == "MemoryError":
            said_out_of_memory(told)
        raise _Crashed(f"the build raised {error} in its process")
    raise _Crashed(f"the build's process ended without an answer (exit code {exit_code})")
