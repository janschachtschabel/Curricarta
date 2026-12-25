"""What the pages tell of a document and what its exports state, as the same facts: what
tests/test_page_and_export.py holds against each other (plan M4v A3).

A fact is a holder's IRI, a property by its short name, and a value; a value that has no IRI of its own - a
level, a time, a passage - is the set of its facts, so it is held by its content at its holder. ``Page`` reads
an answer and remembers each field it read, so that a field nobody turned into a fact is found
as well.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF

CV = "https://w3id.org/wlo/curriculum/vocab#"
CUR = "https://w3id.org/wlo/curriculum/core#"
REGION = "https://w3id.org/wlo/curriculum/region/"
Fact = tuple[str, str, Any]
Facts = Counter[Fact]


@dataclass
class Seen:
    """The fields of the answers, by the kind of the row they are in: those met, those that held something,
    and those read."""

    met: set[str] = field(default_factory=set)
    there: set[str] = field(default_factory=set)
    read: set[str] = field(default_factory=set)


class Page:
    """An answer read field by field: each read is remembered by the kind of the row it is in."""

    def __init__(self, kind: str, held: Mapping[str, Any], seen: "Seen") -> None:
        self.kind, self._held, self._seen = kind, held, seen
        seen.met |= {f"{kind}.{name}" for name in held}
        seen.there |= {f"{kind}.{name}" for name, value in held.items() if value not in (None, [], {}, "")}

    def __getitem__(self, name: str) -> Any:
        self._seen.read.add(f"{self.kind}.{name}")
        return self._held[name]

    def one(self, name: str, kind: str) -> "Page | None":
        held = self[name]
        return None if held is None else Page(kind, held, self._seen)

    def each(self, name: str, kind: str) -> list["Page"]:
        return [Page(kind, held, self._seen) for held in self[name]]


def plain(value: Any) -> Any:
    """A value as both sides say it: a number by its worth, all else by its text."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float | Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def stated(graph: Graph) -> Facts:
    """The facts of an export."""

    def said(value: Any) -> Any:
        if isinstance(value, BNode):
            return frozenset(Counter(_of(value)).items())
        return plain(value.toPython() if isinstance(value, Literal) else value)

    def _of(subject: Any) -> list[tuple[str, Any]]:
        return [(_short(name), said(value)) for name, value in graph.predicate_objects(subject)]

    found: Facts = Counter()
    held = {value for value in graph.objects() if isinstance(value, BNode)}
    for subject in set(graph.subjects()) - held:
        if isinstance(subject, BNode):  # a decomposition: held at its statement
            [statement] = graph.objects(subject, URIRef(CUR + "decomposes"))
            found[str(statement), "decomposition", said(subject)] += 1
            continue
        for name, value in _of(subject):
            found[str(subject), name, value] += 1
    return found


def _short(name: Any) -> str:
    text = str(name)
    return "type" if name == RDF.type else text[max(text.rfind("#"), text.rfind("/")) + 1 :]


def value_of(facts: Iterable[tuple[str, Any]]) -> frozenset[Any]:
    """The facts of a value without a name, those said of it alone."""
    return frozenset(Counter((name, plain(value)) if not isinstance(value, frozenset) else (name, value)
                             for name, value in facts if value is not None).items())  # fmt: skip


def status(row: Page) -> tuple[str, Any]:
    return "reviewStatus", row["review_status"]


def level(row: Page) -> frozenset[Any]:
    return value_of([
        ("type", CUR + "LevelAssignment"), ("level", row["level"]), ("levelTo", row["level_to"]),
        ("levelRelation", row["relation"]), ("levelDimension", row["dimension"]),
        ("competenceDimension", row["competence_dimension"]), ("origin", row["origin"]), status(row),
    ])  # fmt: skip


def span(row: Page) -> frozenset[Any]:
    return value_of([
        ("type", CUR + "TimeSpan"), ("timeKind", row["time_kind"]), ("from", row["span_from"]),
        ("to", row["span_to"]), ("timeRelation", row["time_relation"]), status(row),
    ])  # fmt: skip


def workload(row: Page) -> tuple[str, frozenset[Any]]:
    periods = [("inPeriod", span(each)) for each in row.each("periods", "TimeSpan")]
    return "totalWorkload" if row["total"] else "workload", value_of([
        ("type", CUR + "Workload"), ("amount", row["amount"]), ("amountTo", row["amount_to"]),
        ("unit", row["unit"]), ("workloadKind", row["workload_kind"]),
        ("isRecommendation", row["is_recommendation"]), ("minutesPerUnit", row["minutes_per_unit"]),
        status(row), *periods,
    ])  # fmt: skip


def values(held: Page) -> list[tuple[str, Any]]:
    """What stands under ``values`` at a row."""
    return [
        *(("levelAssignment", level(row)) for row in held.each("level_assignments", "Level")),
        *(("timeSpan", span(row)) for row in held.each("time_spans", "TimeSpan")),
        *(workload(row) for row in held.each("workloads", "Workload")),
    ]


def anchor(row: Page, document: str, *, of_a_rule: bool = False) -> frozenset[Any]:
    facts: list[tuple[str, Any]] = [
        ("type", CUR + "SourceAnchor"), ("inDocument", document), ("pageStart", row["page_start"]),
        ("pageEnd", row["page_end"]), *(("blockId", block) for block in row["blocks"]),
    ]  # fmt: skip
    if not of_a_rule:
        facts += [("printedPage", row["printed_page"]), ("quote", row["quote"]),
                  ("matchKind", row["match_kind"]), ("matchScore", row["match_score"])]  # fmt: skip
    return value_of(facts)
