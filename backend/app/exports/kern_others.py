"""A published document's Kern export for others, who read it but do not edit it (plan M4v A3): what the pages
show them, of the rows app/exports/kern_rows.py reads for any such reader (``KernRows.for_others``), built in
a child process of its own kind beside app/exports/kern_child.py's - that module's source is part of the kept
files of who edits the document (KERN_EXPORT); these are kept under a version of their own (KERN_OTHERS).

The graph is the one every Kern export is built by. Beside it stands one thing the pages tell of each row and
that graph does not: how far a level, a time span, a workload and an applicability context are reviewed
(``add_value_status``). It is added here, not in the graph X5 checks: the property has no restricted domain in
the core (cur:reviewStatus), so no shape asks of it, and a new version of that graph would owe every draft a
check for a triple that only this file has.

The file's comment lines say that it is not the whole of the document, by which rule rows are left out - not
whether there are any -, and the rights status its wordings are told by.
"""

import logging
import os
import pickle
import traceback
from pathlib import Path

from rdflib import Graph, URIRef

from app.core.child import ChildLog, log_peak, stand_alone, write
from app.domain.l2 import Context, HeldValues, Level, TimeSpan, Workload
from app.exports.kern_child import ANSWER, _FixedBlanks
from app.exports.kern_naming import Naming, RowKind, frozen_naming
from app.exports.kern_rdf import CUR, kern_graph
from app.exports.kern_rows import KernRows

# the version of what this module adds to the graph: another makes the files kept for others unused;
# tests/exports/test_kern_versions.py pins it to the source
KERN_OTHERS = "kern-others-ttl/1"


def turtle_for_others(rows: KernRows) -> bytes:
    """The Kern Turtle of a published document's ``rows`` as others are told them, its comment lines first."""
    if not rows.for_others:
        raise ValueError("the rows are those of who edits the document")
    naming = _FixedBlanks(frozen_naming())
    graph = kern_graph(rows, naming)
    add_value_status(graph, rows, naming)
    document = rows.document
    head = (
        "# Curriculum-Kern 1.0, for readers of the published document\n"
        f"# document: <{document['iri']}>\n"
        f"# revision: {document['revision']}\n"
        "# not the whole document: it holds what the service shows a reader. Rejected rows are left out,\n"
        "# with all that hangs on them; each row says how far it is reviewed.\n"
        f"# the wordings are in it by the rights status of their source: {document['rights_status']}\n"
    )
    return head.encode() + graph.serialize(format="turtle", encoding="utf-8")


def add_value_status(graph: Graph, rows: KernRows, naming: Naming) -> None:
    """How far each value of the rows is reviewed (cur:reviewStatus), at the value as ``naming`` - the one the
    graph was built under - names it."""

    def say(kind: RowKind, value: Level | TimeSpan | Workload | Context) -> None:
        subject = naming.of(kind, {"id": value.value.id})
        graph.add((subject, CUR.reviewStatus, URIRef(value.stated.review_status)))

    def say_all(held: HeldValues | Context) -> None:
        for level in held.levels:
            say("level_assignment", level)
        for span in held.time_spans:
            say("time_span", span)

    for held in rows.values.values():
        say_all(held)
        for workload in held.workloads:
            say("workload", workload)
            for period in workload.periods:
                say("time_span", period)
        for context in held.contexts:
            say("applicability_context", context)
            say_all(context)


def run_child(rows: str, told: ChildLog, out: str) -> None:
    """The child: the Turtle of the pickled rows in the file ``rows``, left in ``out``."""
    stand_alone(told, ("rdflib",))
    try:
        # the parent's own file, of its own rows
        data = turtle_for_others(pickle.loads(Path(rows).read_bytes()))  # noqa: S301
        part = Path(out) / (ANSWER + ".part")  # whole or not at all: the parent reads only the renamed file
        part.write_bytes(data)
        os.replace(part, Path(out) / ANSWER)
    except Exception as error:  # MemoryError too
        frames = "".join(traceback.format_tb(error.__traceback__))
        logging.getLogger(__name__).error(
            "the Kern export for others raised %s\n%s", type(error).__name__, frames
        )
        write(Path(out) / "crashed.txt", type(error).__name__)
        raise SystemExit(1) from None
    finally:
        log_peak()  # however it ends: the measure of CHILD_MEMORY_LIMIT_MB
