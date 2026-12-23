"""N1's decompositions read from an answer (plan M3b, E1): by the keys asked, checked back against the
statement's wording; whatever a well-formed answer holds, it is read or dropped under a counted reason."""

from collections import Counter
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from app.core.settings import REPOSITORY_ONTOLOGY
from app.db.decompositions import TEXT_LIMIT, NewDecomposition
from app.domain.interpretation import backcheck
from app.llm.schema import SCHEMA_DIR, load_schema, schema_errors
from app.pipeline import n1_read
from app.pipeline.n1_read import (
    MOST_OF_A_STATEMENT,
    ReadDecompositions,
    operator_names,
    read_decompositions,
)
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
OPERATORS = operator_names(
    {
        OP + "auswaehlen": "auswählen",
        OP + "begruenden": "begründen",
        OP + "stellung-nehmen": "Stellung nehmen",
    },
    {},
    {OP + "auswaehlen": ["wählen … aus"]},
)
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


@pytest.mark.parametrize(
    "said",
    [
        {"operatorLemma": "begründen"},
        {"objectText": "ihre Entscheidung"},
        {"conditionText": "mithilfe einer Tabelle"},
        {"qualityCriterion": "sachgerecht"},
        {"developmentQualifier": "zunehmend selbstständig"},
        {"autonomy": "independent"},
        {"knowledgeType": "procedural"},
        {"competenceDimension": "D1"},
    ],
    ids=lambda said: next(iter(said)),
)
def test_an_entry_that_lacks_its_action_alone_is_no_empty_answer(said: dict[str, str]) -> None:
    found = read(nothing("a1") | said, nothing("a2"))

    assert found.made == {SECOND: []}
    assert found.unanswered == [FIRST]
    assert found.dropped == Counter(action_blank=1)


def test_a_statement_said_twice_to_name_no_action_is_answered_once() -> None:
    found = read(nothing("a2"), nothing("a2"))

    assert found.made == {SECOND: []}
    assert found.dropped == Counter(duplicate=1)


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


def test_an_entry_dropped_is_counted_once_and_not_checked_back(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[str] = []

    def counted(verbatim: str, action: str, *others: Any) -> Any:
        checked.append(action)
        return backcheck(verbatim, action, *others)

    monkeypatch.setattr(n1_read, "backcheck", counted)
    unknown = {"operatorLemma": "rechtfertigen", "autonomy": "guided", "competenceDimension": "D9"}
    rows = [entry(actionText=f"begründen {number}") for number in range(MOST_OF_A_STATEMENT - 1)]

    found = read(entry(**unknown), entry(**unknown), *rows, entry(actionText="bewerten", **unknown))

    assert len(checked) == len(found.made[FIRST]) == MOST_OF_A_STATEMENT
    assert found.dropped == Counter(
        unknown_lemma=1, unknown_autonomy=1, unknown_dimension=1, duplicate=1, too_many=1
    )


def test_a_name_of_two_lemmas_names_none_but_a_preferred_label_goes_before_a_hidden_one() -> None:
    names = operator_names(
        {"a": "Ordnen", "b": "maße", "c": "masse", "d": "prüfen", "e": "deuten"},
        {"d": ["überprüfen", "ordnen"], "e": ["erwägen"]},
        {"b": ["Prüfen", "legen … aus"], "c": ["legen … aus", "erwägen"], "e": ["deuten", ""]},
    )

    assert names == {
        "prüfen": "d",  # b's hidden label gives way
        "überprüfen": "d",
        "deuten": "e",  # twice the same lemma's
    }  # not "ordnen", "masse" (one with "maße"), "legen … aus", "erwägen"


def test_a_scheme_the_caller_misspells_is_no_empty_list() -> None:
    with pytest.raises(KeyError, match="KnowledgeTypes"):
        read_decompositions(
            {"decompositions": []}, ASKED, OPERATORS, dimensions={}, codes={"Autonomies": {}, "Knowledge": {}}
        )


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
