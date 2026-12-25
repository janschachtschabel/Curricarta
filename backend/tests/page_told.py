"""The facts the pages of a document tell, made of their answers (tests/page_facts.py): what the document's
exports are held against in tests/test_page_and_export.py (plan M4v A3)."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from app.domain.alignment import alignment_iri
from tests.page_facts import (
    CUR,
    CV,
    REGION,
    Facts,
    Page,
    Seen,
    anchor,
    level,
    plain,
    span,
    status,
    value_of,
    values,
)


class Told:
    """The facts the pages tell, gathered answer by answer. ``iris``: of each row the pages name by its id
    alone."""

    def __init__(self, iris: Mapping[str, str]) -> None:
        self.iris = dict(iris)
        self.kern: Facts = Counter()
        self.concepts: Facts = Counter()
        self.seen = Seen()
        self.document = ""

    def page(self, kind: str, answer: Any) -> Page:
        return Page(kind, answer, self.seen)

    def _say(self, holder: str, facts: Iterable[tuple[str, Any]]) -> None:
        for name, value in facts:
            if value is not None:
                self.kern[holder, name, value if isinstance(value, frozenset) else plain(value)] += 1

    def add_document(self, answer: Any) -> None:
        row = self.page("Document", answer)
        self.document = row["iri"]
        work, before = row.one("work", "Work"), row.one("supersedes", "Superseded")
        self._say(self.document, [
            ("type", CUR + "Document"), ("generatedAtTime", datetime.fromisoformat(row["frozen_at"])),
            ("versionInfo", str(row["revision"])), ("title", row["title"]),
            ("publisher", row["issuer"]), ("edition", row["edition"]), ("source", row["origin_url"]),
            ("documentType", row["document_type_iri"]), ("educationSector", f"{CV}sec_{row['sector']}"),
            *(("region", REGION + region) for region in row["regions"]),
            ("supersedes", before and before["iri"]), ("versionOf", work and work["iri"]),
        ])  # fmt: skip
        if work:
            self._say(work["iri"], [("type", CUR + "Work"), ("title", work["title"])])

    def add_specifications(self, answer: Any) -> None:
        for row in self.page("Specifications", answer).each("specifications", "Specification"):
            iri = self.iris[row["id"]]
            self._say(self.document, [("represents", iri)])
            self._say(iri, [("type", row["type"]), ("title", row["title"]), ("fieldText", row["field_text"])])
            held = row.one("values", "Values")
            assert held is not None
            self._say(iri, values(held))
            for context in row.each("contexts", "Context"):
                self._say(iri, [("applicability", value_of([
                    ("type", CUR + "ApplicabilityContext"), ("educationSector", context["sector"]),
                    ("formality", context["formality"]), status(context),
                    *(("levelAssignment", level(each))
                      for each in context.each("level_assignments", "Level")),
                    *(("timeSpan", span(each)) for each in context.each("time_spans", "TimeSpan")),
                ]))])  # fmt: skip
            for variant in row.each("variants", "Variant"):
                self._say(self.iris[variant["id"]], [
                    ("type", CUR + "Variant"), ("prefLabel", variant["label"]),
                    ("variantKind", variant["variant_kind"]), ("variantOf", iri),
                ])  # fmt: skip

    def add_tree(self, answer: Any, root_of: str) -> None:
        """``root_of``: what a node at the top is a part of - the one specification."""
        open_ = list(answer["nodes"])
        while open_:  # each by its id first: a placement may name a node further down
            node = open_.pop()
            self.iris[node["id"]] = node["iri"]
            open_ += node["children"]
        for node in self.page("Tree", answer).each("nodes", "Node"):
            self._node(node, root_of)

    def _node(self, row: Page, parent: str) -> None:
        iri = row["iri"]
        assert iri == self.iris[row["id"]]
        fields, held = row.one("fields", "Node.fields"), row.one("values", "Values")
        assert fields is not None and held is not None
        self._say(iri, [
            ("type", CUR + "CurriculumNode"), ("partOf", parent), ("position", row["position"]),
            ("nodeFunction", fields["function"]), ("nodeType", fields["node_type"]),
            ("obligation", fields["obligation"]), ("code", fields["code"]),
            ("codeAssigned", row["code_assigned"]), ("originalTitle", fields["original_title"]),
            ("origin", row["origin"]), status(row), *values(held),
            *(("anchor", anchor(each, self.document)) for each in row.each("anchors", "Anchor")),
        ])  # fmt: skip
        for statement in row.each("statements", "Statement"):
            self._statement(statement, iri)
        for placement in row.each("placements", "Placement"):
            self._placement(placement)
        for child in row.each("children", "Node"):
            self._node(child, iri)

    def _statement(self, row: Page, node: str) -> None:
        iri = self.iris[row["id"]] = row["iri"]
        fields, held = row.one("fields", "Statement.fields"), row.one("values", "Values")
        assert fields is not None and held is not None
        self._say(iri, [
            ("type", CUR + "Statement"), ("partOf", node), ("verbatim", fields["verbatim"]),
            ("leadIn", fields["lead_in"]), ("statementKind", fields["statement_kind"]),
            ("statementSubkind", fields["subkind"]), ("obligation", fields["obligation"]),
            *(("addressee", each) for each in fields["addressees"]), ("textHash", row["text_hash"]),
            ("code", fields["codeText"]), ("purpose", fields["purposeText"]),
            *((name, fields[name]) for name in (
                "levelText", "timeText", "contextText", "referenceMarker", "exampleText")),
            ("origin", row["origin"]), status(row), *values(held),
            *(("anchor", anchor(each, self.document)) for each in row.each("anchors", "Anchor")),
        ])  # fmt: skip

    def _placement(self, row: Page) -> None:
        def of(name: str) -> str | None:
            return None if row[name] is None else self.iris[row[name]]

        held = row.one("values", "Values")
        assert held is not None
        self._say(row["iri"], [
            ("type", CUR + "Placement"), ("placedUnit", of("node_id")),
            ("inSpecification", of("specification_id")), ("forVariant", of("variant_id")),
            ("inNode", of("in_node_id")), ("obligation", row["obligation"]),
            ("gradeWeight", row["grade_weight"]), ("origin", row["origin"]), status(row), *values(held),
        ])  # fmt: skip

    def add_rules(self, answer: Any) -> None:
        for row in self.page("Rules", answer).each("rules", "Rule"):
            options = row.each("options", "Target")
            whole = row["kind"] != "selection" or len(options) > 1
            self._say(row["iri"], [
                ("type", f"{CUR}{row['kind'].capitalize()}Rule" if whole else CUR + "Rule"),
                ("verbatim", row["verbatim"]), ("minCount", row["min_count"]), ("maxCount", row["max_count"]),
                ("minAmount", row["min_amount"]), ("maxAmount", row["max_amount"]),
                ("maxShare", row["max_share"]), ("amountUnit", row["amount_unit"]),
                ("requirementKind", row["requirement_kind"]),
                *(("parsedExpression", text) for text in row["option_texts"]),
                *(("ruleAppliesTo", self.iris[each["id"]]) for each in row.each("applies_to", "Target")),
                *(("option", self.iris[each["id"]]) for each in options),
                *(("requiresItem", self.iris[each["id"]]) for each in row.each("requires", "Target")),
                ("origin", row["origin"]), status(row),
                *(("anchor", anchor(each, self.document, of_a_rule=True))
                  for each in row.each("anchors", "Rule.Anchor")),
            ])  # fmt: skip

    def add_assessments(self, answer: Any) -> None:
        rows = self.page("Assessments", answer).each("assessments", "Assessment")
        self.iris |= {row["id"]: row["iri"] for row in rows}
        for row in rows:
            held = row.one("values", "Values")
            assert held is not None
            self._say(row["iri"], [
                ("type", CUR + "Assessment"), ("assessmentKind", row["assessment_kind"]),
                ("partOf", self.iris[row["parent_id"]]), ("prefLabel", row["label"]),
                ("durationMinutes", row["duration_minutes"]), ("weightPercent", row["weight_percent"]),
                ("graded", row["graded"]), ("origin", row["origin"]), status(row), *values(held),
                *(("assesses", self.iris[each["id"]]) for each in row.each("targets", "Target")),
            ])  # fmt: skip

    # --- the interpretation -------------------------------------------------------------------------

    def _said(self, holder: str, facts: Iterable[tuple[str, Any]]) -> None:
        for name, value in facts:
            if value not in (None, ""):
                self.concepts[holder, name, plain(value)] += 1

    def _links(self, row: Page, concept: Callable[[str], Any]) -> set[tuple[str, str]]:
        """One of each concept, where two passages lead to it."""
        found = set()
        for link in row.each("links", "Link"):
            named = link.one("concept", "ConceptBrief")
            assert named is not None
            found.add((link["relation"], self.add_concept(concept(named["id"]), concept)))
        return found

    def add_interpretation(self, holder: str, answer: Any, concept: Callable[[str], Any]) -> None:
        """What the page of a statement or a node says of it; ``concept`` asks a concept's own page."""
        page = self.page("Interpretation", answer)
        self._said(holder, self._links(page, concept))
        for row in page.each("decompositions", "Decomposition") if "decompositions" in answer else []:
            self.concepts[holder, "decomposition", value_of([
                ("type", CUR + "Decomposition"), ("decomposes", holder), ("actionText", row["action_text"]),
                ("action", row["operator_iri"]), ("objectText", row["object_text"]),
                ("conditionText", row["condition_text"]), ("qualityCriterion", row["quality_criterion"]),
                ("developmentQualifier", row["development_qualifier"]), ("autonomy", row["autonomy"]),
                ("knowledgeType", row["knowledge_type"]), ("origin", row["origin"]), status(row),
                ("competenceDimension", row["competence_dimension"]), *self._links(row, concept),
            ])] += 1  # fmt: skip

    def add_concept(self, answer: Any, concept: Callable[[str], Any]) -> str:
        row = self.page("Concept", answer)
        if (stands_for := row.one("merged_into", "ConceptBrief")) is not None:
            return self.add_concept(concept(stands_for["id"]), concept)
        iri = str(row["iri"])
        if (iri, "inScheme", _scheme(iri)) in self.concepts:
            return iri
        kinds = {"content": "ContentConcept", "competency": "CompetencyConcept"}
        self._said(iri, [
            ("type", CUR + kinds[row["concept_class"]]), ("prefLabel", row["label"]),
            ("inScheme", _scheme(iri)), ("scopeNote", row["qualifier"]), ("granularity", row["granularity"]),
            ("action", row["operator_iri"]),
            *(("altLabel", each["label"]) for each in row.each("names", "Name") if each["role"] == "alt"),
        ])  # fmt: skip
        self.concepts[_scheme(iri), "type", "http://www.w3.org/2004/02/skos/core#ConceptScheme"] = 1
        if (content := row.one("content", "ConceptBrief")) is not None:
            self._said(iri, [("content", self.add_concept(concept(content["id"]), concept))])
        for broader in row.each("broader", "ConceptBrief"):
            self._said(iri, [("broader", self.add_concept(concept(broader["id"]), concept))])
        self._alignments(iri, row)
        return iri

    def _alignments(self, source: str, row: Page) -> None:
        for each in row.each("alignments", "Alignment"):
            target = each.one("target", "Alignment.Target")
            assert target is not None
            self._said(alignment_iri(self.iris.get(each["id"], source), UUID(each["id"])), [
                ("type", CUR + "Alignment"), ("source", source), ("target", target["iri"]),
                ("targetVersion", target["version"]), ("relation", each["relation"]),
                ("origin", each["origin"]), status(each),
            ])  # fmt: skip
            self.seen.read.add("Alignment.system")  # as targetSystem says it, in words

    def add_occupations(self, answer: Any) -> None:
        for row in self.page("Occupations", answer).each("specifications", "Trained"):
            for link in row.each("links", "OccupationLink"):
                occupation = link.one("occupation", "Occupation")
                assert occupation is not None
                iri = self.iris[occupation["id"]]
                self._said(self.iris[row["id"]], [("occupation", iri)])
                self._said(iri, [
                    ("type", CUR + "Occupation"), ("kldbCode", occupation["code"]),
                    ("label", link["mention_text"]),
                ])  # fmt: skip
                self._alignments(iri, link)


def _scheme(iri: str) -> str:
    return iri.rpartition("/")[0] + "/"
