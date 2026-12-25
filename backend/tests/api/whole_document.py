"""A document with a row of every kind a reader may be told, each confirmed, proposed and rejected where that
tells them apart, frozen: what the tests of who reads what are asked of (plan M4v A2). Every word is invented,
and each wording says where it stands: ``Wortlaut <table>.<column>``."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED, REJECTED
from app.db.occupations import NewOccupationLink, add_occupation_link, occupation_of
from app.domain.l1 import WORDING_FIELDS
from app.domain.wording import text_hash
from app.pipeline.extraction import KIND, unique_key
from tests.api.test_document_units import a_run
from tests.api.test_documents import a_conversion, an_account, end_job
from tests.api.test_occupations import writing
from tests.db.concept_rows import OP, add_concept
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, add_document, add_entity, add_node, add_specification, add_statement, add_variant
from tests.db.l2 import LVL, ValueTable, add_value
from tests.db.occupation_rows import FALTER, KNICKER, directory

DOC = "https://example.org/doc/ganz"
ADDRESS = "https://example.org/plan.pdf?schluessel=erfunden"
SAID = "Wortlaut statement.verbatim"
FIELD = "Wortlaut specification.field_text, Glimmerfalter/in"
# the words of a rejected or an open row: told to nobody but who edits the document
TURNED_DOWN, OPEN = "Verworfen", "Vorgeschlagen"


@dataclass(frozen=True)
class Whole:
    owner: UUID
    header: dict[str, str]
    source: UUID
    document: UUID
    rows: Mapping[str, UUID]  # by the names the builder gives them

    def named(self) -> dict[str, str]:
        """The name of each id an answer may hold."""
        ids = {"owner": self.owner, "source": self.source, "document": self.document} | dict(self.rows)
        return {str(row): name for name, row in ids.items()}


def a_whole_document(url: str) -> Whole:
    owner, header = an_account(url, "Lehrkraft")
    conversion = a_conversion(url, owner)
    rows: dict[str, UUID] = {"conversion": conversion["conversion"]}
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE source SET url = %s WHERE id = %s", (ADDRESS, conversion["source"]))
        connection.execute(
            "UPDATE document_block SET text = 'Wortlaut document_block.text' WHERE conversion_id = %s",
            (conversion["conversion"],),
        )
        document = _document(connection, conversion, rows)
        with connection.transaction():  # a statement's anchors are looked for as it commits
            _nodes(connection, document, rows)
        _specification(connection, document, rows)
        _rules(connection, document, rows)
        _assessments(connection, document, rows)
        _placements(connection, document, rows)
        _values(connection, document, rows)
        _interpretation(connection, document, rows)
    writing(url, lambda opened: _occupations(opened, document, rows))
    for stage in ("X4", "X5"):
        rows[f"run {stage}"] = a_run(url, str(document), stage)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO validation_finding (id, document_id, run_id, rule, severity, focus_id, message)"
            " VALUES (%s, %s, %s, 'x5.wording_not_found', 'warning', %s, 'Arbeitsstand message')",
            (uuid4(), document, rows["run X5"], rows["node"]),
        )
        connection.execute("INSERT INTO job_lane (lane) VALUES (%s) ON CONFLICT DO NOTHING", (str(owner),))
        rows["job"] = uuid4()
        connection.execute(
            "INSERT INTO job (id, kind, lane, payload, unique_key) VALUES (%s, %s, %s, %s, %s)",
            (rows["job"], KIND, str(owner), Jsonb({"document_id": str(document)}), unique_key(document)),
        )
        for table in (
            "node",
            "statement",
            "specification",
            "variant",
            "frame_part",
            "assessment",
            "placement",
        ):
            for name, row in rows.items():
                connection.execute(
                    f"UPDATE {table} SET iri = %s WHERE id = %s",  # noqa: S608 - the tests' own names
                    (f"{DOC}/{name.replace(' ', '-')}", row),
                )
    end_job(url, str(rows["job"]), "done")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (DOC, document))
    return Whole(owner, header, conversion["source"], document, rows)


def _document(connection: psycopg.Connection, made: dict[str, UUID], rows: dict[str, UUID]) -> UUID:
    rows["work"] = add_entity(connection, "work")
    connection.execute(
        "INSERT INTO work (id, title, region, short_title, owner_id, iri)"
        " VALUES (%s, 'Werk', 'DE', 'werk', %s, 'https://example.org/work/ganz')",
        (rows["work"], made["owner"]),
    )
    rows["edition before"] = add_document(
        connection, made, work_id=rows["work"], edition="2019", title="Vorige Ausgabe"
    )
    connection.execute(
        "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s",
        ("https://example.org/doc/vorher", rows["edition before"]),
    )
    return add_document(
        connection, made, title="Lehrplan Ganz", issuer="Amt", edition="2024", work_id=rows["work"],
        supersedes_id=rows["edition before"], regions=["DE-NW"], sector_iri=CV + "sec_vocational",
    )  # fmt: skip


def _anchor(connection: psycopg.Connection, document: UUID, holder: str, row: UUID, quote: str) -> UUID:
    made = add_entity(connection, "anchor")
    connection.execute(
        f"INSERT INTO anchor (id, document_id, conversion_id, {holder}, page_start, printed_page, quote,"  # noqa: S608
        " match_kind_scheme, match_kind_iri, match_score, section_path)"
        " SELECT %s, id, conversion_id, %s, 1, '7', %s, %s, %s, 1, 'Arbeitsstand section_path'"
        " FROM document WHERE id = %s",
        (made, row, quote, CV + "MatchKinds", CV + "match_exact", document),
    )
    connection.execute(
        "INSERT INTO anchor_block (anchor_id, conversion_id, block_id)"
        " SELECT %s, conversion_id, 'p1-b1' FROM document WHERE id = %s",
        (made, document),
    )
    return made


def _nodes(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    confirmed: dict[str, Any] = {"review_status_iri": CONFIRMED}
    rejected: dict[str, Any] = {"review_status_iri": REJECTED}
    node = rows["node"] = add_node(
        connection, document, original_title="Arbeit planen", code="1", node_type_iri=None, **confirmed
    )
    rows["node open"] = add_node(connection, document, node, 1, original_title="Offener Bereich")
    turned = rows["node rejected"] = add_node(
        connection, document, node, 2, original_title=f"{TURNED_DOWN}er Bereich", **rejected
    )
    under = rows["node under it"] = add_node(
        connection, document, turned, 1, original_title=f"{TURNED_DOWN}: Kind", **confirmed
    )
    details = {name: f"Wortlaut statement.details.{name}" for name in WORDING_FIELDS}
    said: dict[str, Any] = {"anchors": 0, "layout_markers": [CV + "mark_bold"]}
    rows["statement"] = add_statement(
        connection, document, node, verbatim=SAID, lead_in="Wortlaut statement.lead_in",
        details=Jsonb(details), **said, **confirmed,
    )  # fmt: skip
    rows["statement open"] = add_statement(
        connection, document, node, position=2, verbatim=f"{SAID} zwei", **said
    )
    rows["statement rejected"] = add_statement(
        connection, document, node, position=3, verbatim=f"{TURNED_DOWN}e Aussage", **said, **rejected
    )
    rows["statement under it"] = add_statement(
        connection, document, under, verbatim=f"{TURNED_DOWN}: Aussage des Kindes", **said, **confirmed
    )
    quotes = {
        "node": "Wortlaut anchor.quote (Knoten)",
        "statement": "Wortlaut anchor.quote (Aussage)",
        "statement open": "Wortlaut anchor.quote (Aussage zwei)",
    } | {name: f"{TURNED_DOWN}: Fundstelle" for name in rows if name.endswith(("rejected", "under it"))}
    for name, quote in quotes.items():
        holder = "node_id" if name.startswith("node") else "statement_id"
        rows[f"anchor of {name}"] = _anchor(connection, document, holder, rows[name], quote)


def _specification(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    specification = rows["specification"] = add_specification(
        connection, document, field_text=FIELD, title="Ausbildungsplan",
        applicability=Jsonb({"institution": "Arbeitsstand applicability"}),
    )  # fmt: skip
    rows["variant"] = add_variant(connection, specification)
    for name, position, status, words in (
        ("context", 1, CONFIRMED, "Wortlaut applicability_context"),
        ("context rejected", 2, REJECTED, f"{TURNED_DOWN}e Geltung"),
    ):
        context = rows[name] = add_value(
            connection, "applicability_context", document, "specification_id", specification,
            position=position, review_status_iri=status, institution_text=f"{words}.institution_text",
            target_group_text=f"{words}.target_group_text",
        )  # fmt: skip
        tables: tuple[ValueTable, ...] = ("level_assignment", "time_span")
        for table in tables:
            rows[f"{table} of {name}"] = add_value(
                connection, table, document, "applicability_context_id", context,
                review_status_iri=CONFIRMED,
            )  # fmt: skip


def _rules(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    for name, position, status, words in (
        ("rule", 1, CONFIRMED, "Wortlaut frame_part.content"),
        ("rule rejected", 2, REJECTED, f"{TURNED_DOWN}e Regel"),
    ):
        rule = rows[name] = add_entity(connection, "frame_part")
        content = {
            "ruleKind": "selection", "verbatim": f"{words} verbatim", "minCount": 1, "maxCount": 2,
            "amountUnit": "lesson", "optionTexts": [f"{words} optionTexts"],
            "unbekannt": f"{words} unbekannt",
        }  # fmt: skip
        connection.execute(
            "INSERT INTO frame_part (id, document_id, part_kind, content, origin_scheme, origin_iri,"
            " review_status_scheme, review_status_iri, position)"
            " VALUES (%s, %s, 'rules', %s, %s, %s, %s, %s, %s)",
            (rule, document, Jsonb(content), CV + "Origins", CV + "orig_source", CV + "ReviewStatuses",
             status, position),
        )  # fmt: skip
        rows[f"anchor of {name}"] = _anchor(
            connection, document, "frame_part_id", rule, f"{words} Fundstelle"
        )
    targets = [
        ("applies_to", "specification_id", "specification"),
        ("option", "node_id", "node"), ("option", "node_id", "node rejected"),
        ("option", "node_id", "node under it"), ("option", "statement_id", "statement"),
        ("option", "statement_id", "statement rejected"), ("option", "statement_id", "statement under it"),
    ]  # fmt: skip
    for position, (role, column, target) in enumerate(targets, 1):
        connection.execute(
            f"INSERT INTO rule_link (frame_part_id, document_id, role, position, {column})"  # noqa: S608
            " VALUES (%s, %s, %s, %s, %s)",
            (rows["rule"], document, role, position, rows[target]),
        )


def _assessments(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    def assessment(name: str, holder: str, held_by: str, label: str, status: str, position: int = 1) -> UUID:
        made = rows[name] = add_value(
            connection, "assessment", document, holder, rows[held_by], label=label, position=position,
            review_status_iri=status, duration_minutes=90,
        )  # fmt: skip
        rows[f"level of {name}"] = add_value(connection, "level_assignment", document, "assessment_id", made)
        return made

    exam = assessment(
        "assessment", "specification_id", "specification", "Wortlaut assessment.label", CONFIRMED
    )
    part = "parent_assessment_id"
    assessment("assessment part", part, "assessment", "Wortlaut assessment.label (Teil)", PROPOSED)
    turned = f"{TURNED_DOWN}e Prüfung"
    assessment("assessment rejected", "specification_id", "specification", turned, REJECTED, 2)
    assessment("assessment under it", part, "assessment rejected", f"{turned}: Teil", CONFIRMED)
    assessment("assessment of node under it", "node_id", "node under it", turned, CONFIRMED)
    targets = ("node", "node rejected", "node under it", "statement", "statement rejected",
               "statement under it")  # fmt: skip
    for position, name in enumerate(targets, 1):
        column = "node_id" if name.startswith("node") else "statement_id"
        connection.execute(
            f"INSERT INTO assessment_target (document_id, assessment_id, {column}, position)"  # noqa: S608
            " VALUES (%s, %s, %s, %s)",
            (document, exam, rows[name], position),
        )


def _placements(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    for name, node, position, status, where in (
        ("placement", "node", 1, CONFIRMED, None),
        ("placement rejected", "node", 2, REJECTED, None),
        ("placement in what is rejected", "node", 3, CONFIRMED, "node rejected"),
        ("placement under it", "node under it", 1, CONFIRMED, None),
    ):
        made = rows[name] = add_value(
            connection, "placement", document, "node_id", rows[node], position=position,
            review_status_iri=status, specification_id=rows["specification"],
            in_node_id=None if where is None else rows[where],
        )  # fmt: skip
        rows[f"time of {name}"] = add_value(connection, "time_span", document, "placement_id", made)


def _values(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    for name, status, position in (("", CONFIRMED, 1), (" rejected", REJECTED, 2)):
        stated: dict[str, Any] = {"review_status_iri": status, "position": position}
        held: list[tuple[ValueTable, str, str]] = [
            ("time_span", "node_id", "node"), ("workload", "node_id", "node"),
            ("level_assignment", "node_id", "node"), ("level_assignment", "statement_id", "statement"),
            ("level_assignment", "specification_id", "specification"),
        ]  # fmt: skip
        for table, column, holder in held:
            rows[f"{table} of {holder}{name}"] = add_value(
                connection,
                table,
                document,
                column,
                rows[holder],
                **stated,
            )
        load = rows[f"workload of node{name}"]
        rows[f"period of workload{name}"] = add_value(
            connection, "time_span", document, "workload_id", load, review_status_iri=CONFIRMED
        )
    rows["level of statement under it"] = add_value(
        connection, "level_assignment", document, "statement_id", rows["statement under it"],
        level_iri=LVL + "EQF-5",
    )  # fmt: skip


def _interpretation(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    rows["concept"] = add_concept(connection, None, "Strom")
    rows["concept open"] = add_concept(connection, document, f"{OPEN}es Konzept")
    now, before = text_hash(SAID), text_hash("Ein früherer Wortlaut")
    confirmed = {"review_status_iri": CONFIRMED}

    def decomposed(name: str, position: int, words: str, **columns: Any) -> None:
        parts = {
            column: f"{words}.{column}"
            for column in ("action_text", "object_text", "condition_text", "quality_criterion",
                           "development_qualifier")
        }  # fmt: skip
        statement = columns.pop("statement_id", rows["statement"])
        rows[name] = add_decomposition(
            connection, document, statement, position=position, operator_iri=OP + "anwenden",
            **({"text_hash": now} | parts | columns),
        )  # fmt: skip

    def linked(name: str, holder: str, held_by: str, concept: str, words: str, **columns: Any) -> None:
        rows[name] = add_link(
            connection, document, holder, rows[held_by], rows[concept],
            **({"text_hash": now, "mention_text": words} | columns),
        )  # fmt: skip

    decomposed("decomposition", 1, "Wortlaut decomposition", confidence=0.9, **confirmed)
    decomposed("decomposition open", 2, f"{OPEN}e Zerlegung")
    decomposed("decomposition rejected", 3, f"{TURNED_DOWN}e Zerlegung", review_status_iri=REJECTED)
    decomposed("decomposition outdated", 4, "Veraltete Zerlegung", **confirmed | {"text_hash": before})
    decomposed(
        "decomposition under it", 1, f"{TURNED_DOWN}: Zerlegung",
        **confirmed | {"statement_id": rows["statement under it"],
                       "text_hash": text_hash(f"{TURNED_DOWN}: Aussage des Kindes")},
    )  # fmt: skip
    word = "Wortlaut concept_link.mention_text"
    of = "decomposition_id"
    linked("link", of, "decomposition", "concept", f"{word} (Zerlegung)", **confirmed)
    linked("link to a proposal", of, "decomposition", "concept open", f"{OPEN} im Konzept", **confirmed)
    linked("link of an open one", of, "decomposition open", "concept", f"{OPEN} darüber", **confirmed)
    linked("link of an outdated one", of, "decomposition outdated", "concept", "Veraltet: Wort", **confirmed)
    linked("link of the statement", "statement_id", "statement", "concept", f"{word} (Aussage)", **confirmed)
    linked("link open", "statement_id", "statement", "concept open", f"{OPEN}e Verknüpfung")
    title = {"text_hash": text_hash("Arbeit planen")}
    linked("link of the node", "node_id", "node", "concept", f"{word} (Knoten)", **confirmed | title)
    linked("link of the node, outdated", "node_id", "node", "concept open", "Veraltet: Titel", **confirmed)
    rows["concept of the title before"] = add_concept(connection, None, "Spannung")
    linked("link of the title before", "node_id", "node", "concept of the title before", "Veraltet: Titel",
           **confirmed | {"text_hash": before})  # fmt: skip


async def _occupations(connection: psycopg.AsyncConnection, document: UUID, rows: dict[str, UUID]) -> None:
    await directory(connection, FALTER, KNICKER)
    for name, occupation, words in (
        ("occupation link", FALTER, "Glimmerfalter/in"),
        ("occupation link open", KNICKER, f"{OPEN}er Beruf"),
    ):
        named = rows[f"occupation of {name}"] = await occupation_of(connection, occupation, "2020")
        rows[name] = await add_occupation_link(connection, document, NewOccupationLink(
            rows["specification"], named, words, origin=CV + "orig_rule", rule_id="n1.occupation",
            method=CV + "meth_lookup", confidence=None, run_id=None,
        ))  # fmt: skip
    await connection.execute(
        "UPDATE occupation SET iri = 'https://example.org/occupation/1' WHERE id = %s",
        (rows["occupation of occupation link"],),
    )
    await connection.execute(
        "UPDATE occupation_link SET review_status_iri = %s WHERE id = %s",
        (CONFIRMED, rows["occupation link"]),
    )
