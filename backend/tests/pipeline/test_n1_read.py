"""N1's decompositions read from an answer (plan M3b, E1): by the keys asked, checked back against the
statement's wording; whatever a well-formed answer holds, it is read or dropped under a counted reason."""

from collections import Counter
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from app.core.settings import REPOSITORY_ONTOLOGY
from app.db.decompositions import TEXT_LIMIT, NewDecomposition
from app.llm.schema import SCHEMA_DIR, load_schema, schema_errors
from app.pipeline.n1_read import MOST_OF_A_STATEMENT, ReadDecompositions, read_decompositions
from app.pipeline.prompts.n1 import AskedStatement

OP = "https://example.org/operator/"
DIM = "https://example.org/dimension/"
CODE = "https://example.org/code/"
FIRST, SECOND = UUID(int=1), UUID(int=2)
ASKED = [
    AskedStatement(
        "a1", FIRST, "1" * 64,
        "wählen mithilfe einer Tabelle zunehmend selbstständig Messgeräte sachgerecht aus und begründen"
        " ihre Entscheidung.",
        "learningOutcome", "Messen",
    ),
    AskedStatement("a2", SECOND, "2" * 64, "Freude am Messen.", "developmentGoal", "Messen"),
]  # fmt: skip
OPERATORS = {
    "auswählen": OP + "auswaehlen",
    "wählen … aus": OP + "auswaehlen",
    "begründen": OP + "begruenden",
    "Stellung nehmen": OP + "stellung-nehmen",
}
SCHEMA = load_schema(REPOSITORY_ONTOLOGY / SCHEMA_DIR, "n1-zerlegung")


def entry(key: str = "a1", **changes: Any) -> dict[str, Any]:
    return {
        "statementId": key,
        "actionText": "begründen",
        "operatorLemma": "begründen",
        "objectText": "ihre Entscheidung",
        "conditionText": None,
        "qualityCriterion": None,
        "developmentQualifier": None,
        "autonomy": None,
        "knowledgeType": None,
        "competenceDimension": None,
    } | changes


def nothing(key: str) -> dict[str, Any]:
    return entry(key, actionText="", operatorLemma=None, objectText="")


def read(*entries: dict[str, Any]) -> ReadDecompositions:
    return read_decompositions(
        {"decompositions": list(entries)},
        ASKED,
        OPERATORS,
        dimensions={"D1": DIM + "fach"},
        codes={
            "Autonomies": {"independent": CODE + "independent"},
            "KnowledgeTypes": {"procedural": CODE + "procedural"},
        },
    )


REASONS = NewDecomposition("begründen", "ihre Entscheidung", OP + "begruenden", confidence=Decimal("0.9"))


def test_several_operators_make_several_decompositions() -> None:
    chosen = entry(
        actionText="wählen … aus",
        operatorLemma="auswählen",
        objectText="Messgeräte",
        conditionText="mithilfe einer Tabelle",
        qualityCriterion="sachgerecht",
        developmentQualifier="zunehmend selbstständig",
        autonomy="independent",
        knowledgeType="procedural",
        competenceDimension="D1",
    )

    found = read(chosen, entry())

    assert found.made == {
        FIRST: [
            NewDecomposition(
                "wählen … aus", "Messgeräte", OP + "auswaehlen",
                condition_text="mithilfe einer Tabelle", quality_criterion="sachgerecht",
                development_qualifier="zunehmend selbstständig", autonomy=CODE + "independent",
                knowledge_type=CODE + "procedural", competence_dimension=DIM + "fach",
                checks=(), confidence=Decimal("0.9"),
            ),
            REASONS,
        ]
    }  # fmt: skip
    assert found.dropped == Counter()


def test_an_id_not_asked_for_is_dropped() -> None:
    found = read(entry(), entry("a3"), entry(str(SECOND)), entry(""), entry("A1"))

    assert found.made == {FIRST: [REASONS]}
    assert found.dropped == Counter(unknown_statement=4)


def test_an_unknown_verb_keeps_its_wording_without_a_lemma() -> None:
    [none] = read(entry(operatorLemma=None)).made[FIRST]
    invented = read(entry(operatorLemma="rechtfertigen"))

    assert (none.action_text, none.operator_iri, none.checks) == ("begründen", None, ("lemma_unknown",))
    assert none.confidence == Decimal("0.7")
    assert invented.made == {FIRST: [none]}
    assert invented.dropped == Counter(unknown_lemma=1)  # named by the model, and in no list


@pytest.mark.parametrize(
    ("named", "lemma"),
    [
        ("auswählen", "auswaehlen"),
        (" Auswählen ", "auswaehlen"),
        ("wählen … aus", "auswaehlen"),
        ("stellung nehmen", "stellung-nehmen"),
    ],
)
def test_a_lemma_is_found_by_its_label_or_its_parted_form(named: str, lemma: str) -> None:
    found = read(entry(actionText="wählen … aus", operatorLemma=named, objectText="Messgeräte"))

    assert found.made[FIRST][0].operator_iri == OP + lemma
    assert not found.dropped


def test_a_statement_the_answer_leaves_out_is_unanswered() -> None:
    found = read(entry())

    assert SECOND not in found.made
    assert found.unanswered == [SECOND]
    assert read().unanswered == [FIRST, SECOND]


def test_a_statement_with_nothing_to_decompose_is_answered_by_an_empty_list() -> None:
    found = read(entry(), nothing("a2"))

    assert schema_errors(SCHEMA, {"decompositions": [nothing("a2")]}) == []  # the schema has room for it
    assert found.made == {FIRST: [REASONS], SECOND: []}
    assert (found.dropped, found.unanswered) == (Counter(), [])


def test_an_empty_entry_beside_a_decomposition_says_nothing() -> None:
    found = read(nothing("a1"), entry(), nothing("a1"))

    assert found.made == {FIRST: [REASONS]}
    assert found.dropped == Counter(empty_beside_others=2)


def test_an_empty_entry_beside_an_unreadable_one_answers_nothing() -> None:
    # it said there is an action: remembered as empty, the statement would never be asked again
    found = read(nothing("a1"), entry(actionText="\0"))

    assert found.made == {}
    assert found.unanswered == [FIRST, SECOND]
    assert found.dropped == Counter(empty_beside_others=1, text_unstorable=1)


def test_an_entry_without_an_action_says_there_is_none() -> None:
    # left unanswered, the statement would be asked, and paid for, with every run
    found = read(entry(actionText=" "), nothing("a2"), nothing("a2"))

    assert found.made == {FIRST: [], SECOND: []}
    assert found.dropped == Counter(action_blank=1, duplicate=1)


def test_a_dimension_not_in_the_list_is_dropped_not_the_row() -> None:
    found = read(entry(competenceDimension="D9"))

    assert found.made == {FIRST: [REASONS]}
    assert found.dropped == Counter(unknown_dimension=1)


def test_a_code_no_active_value_has_is_dropped_not_the_row() -> None:
    found = read(entry(autonomy="guided", knowledgeType="factual"))

    assert found.made == {FIRST: [REASONS]}
    assert found.dropped == Counter(unknown_autonomy=1, unknown_knowledge_type=1)


def test_a_decomposition_said_twice_is_kept_once() -> None:
    found = read(entry(), entry(conditionText="mithilfe einer Tabelle"), entry())

    assert len(found.made[FIRST]) == 2
    assert found.dropped == Counter(duplicate=1)


def test_a_statement_keeps_a_sane_number_of_decompositions() -> None:
    many = [entry(actionText=f"begründen {number}") for number in range(MOST_OF_A_STATEMENT + 7)]

    found = read(*many)

    assert len(found.made[FIRST]) == MOST_OF_A_STATEMENT
    assert found.dropped == Counter(too_many=7)


def test_an_answer_with_nothing_at_an_optional_text_leaves_it_out() -> None:
    blank = entry(
        conditionText="", qualityCriterion=" \n", developmentQualifier="\N{ZERO WIDTH SPACE}",
        competenceDimension=" ",
    )  # fmt: skip

    found = read(blank)

    assert found.made == {FIRST: [REASONS]}  # none of them is a part the check back misses
    assert found.dropped == Counter()


def test_an_action_without_an_object_is_kept_and_doubted() -> None:
    [made] = read(entry(objectText=" ")).made[FIRST]

    assert (made.object_text, made.checks) == (None, ("object_not_verbatim",))
    assert made.confidence == Decimal("0.4")


def test_texts_the_statement_does_not_hold_are_kept_as_said_and_doubted() -> None:
    [made] = read(
        entry(actionText="bewerten", objectText="die Geräte", conditionText="im Labor", operatorLemma=None)
    ).made[FIRST]

    assert (made.action_text, made.object_text, made.condition_text) == ("bewerten", "die Geräte", "im Labor")
    assert made.checks == (
        "object_not_verbatim", "action_not_verbatim", "part_not_verbatim", "lemma_unknown",
    )  # fmt: skip


TEXTS = ["actionText", "objectText", "conditionText", "qualityCriterion", "developmentQualifier"]


@pytest.mark.parametrize("field", TEXTS)
@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Mess\0gerät", "text_unstorable"),
        ("Mess\ud800gerät", "text_unstorable"),
        ("x" * (TEXT_LIMIT + 1), "text_too_long"),
    ],
    ids=["nul", "surrogate", "long"],
)
def test_a_text_the_table_does_not_keep_drops_its_decomposition(field: str, text: str, reason: str) -> None:
    found = read(entry(**{field: text}), entry())

    assert found.made == {FIRST: [REASONS]}
    assert found.dropped == Counter({reason: 1})


def test_a_statement_none_of_whose_entries_can_be_read_is_unanswered() -> None:
    found = read(entry(actionText="\0"), nothing("a2"))

    assert found.made == {SECOND: []}
    assert found.unanswered == [FIRST]


def test_nonsense_in_the_values_named_raises_nothing() -> None:
    found = read(entry(operatorLemma="\0", competenceDimension="x" * 100_000, statementId="a1\0"))
    kept = read(entry(operatorLemma="\ud800", competenceDimension="\0"))

    assert found.dropped == Counter(unknown_statement=1)
    assert kept.dropped == Counter(unknown_lemma=1, unknown_dimension=1)
    assert len(kept.made[FIRST]) == 1
