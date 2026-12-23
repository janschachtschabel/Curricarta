"""N1's decompositions read from an answer of the schema's form (plan M3b, E1; schema n1-zerlegung): each
under the statement its key names, its texts as the model gave them, checked back against the wording
(app/domain/interpretation.py), its confidence the pipeline's.

What is changed on the way: a text's edges are trimmed, and a blank one is none - an optional text the model
left empty, an object the statement does not name (which the check back tells). A lemma is looked up as
wordings are compared (``folded``: case, spacing), a key exactly but for its edges. Nothing else is
mended, and what is dropped is counted by its reason:

- an entry: ``unknown_statement`` (a key not asked), ``text_unstorable`` and ``text_too_long`` (no text the
  table keeps), ``action_blank`` (an object or another part, but no action), ``duplicate``, ``too_many``
  (past ``MOST_OF_A_STATEMENT``), ``empty_beside_others`` (nothing said, beside entries that say more);
- a value, its decomposition kept: ``unknown_lemma``, ``unknown_dimension``, ``unknown_autonomy``,
  ``unknown_knowledge_type`` (in no list the caller gave).

A statement whose entries all name no action has an empty list: that is an answer. One the answer leaves
out, or of which an entry could not be read and no decomposition is left, is unanswered: kept as empty, it
would never be asked again.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from app.db.decompositions import TEXT_LIMIT, NewDecomposition
from app.domain.interpretation import backcheck, decomposition_confidence
from app.domain.text import UNSTORABLE
from app.domain.wording import folded
from app.pipeline.prompts.n1 import AskedStatement

MOST_OF_A_STATEMENT: Final = 30  # far past the actions a sentence names: an answer that repeats itself
_TEXTS: Final = ("actionText", "objectText", "conditionText", "qualityCriterion", "developmentQualifier")


@dataclass(frozen=True)
class ReadDecompositions:
    made: dict[UUID, list[NewDecomposition]]  # in the answer's order; [] where it names no action
    dropped: Counter[str]  # by the reasons the module names
    unanswered: list[UUID]  # in the order asked


def read_decompositions(
    answer: Mapping[str, Any],
    asked: Sequence[AskedStatement],
    operators: Mapping[str, str],
    *,
    dimensions: Mapping[str, str],
    codes: Mapping[str, Mapping[str, str]],
) -> ReadDecompositions:
    """The decompositions of ``answer`` to the question about ``asked``. The values to choose from, each by
    its IRI: ``operators`` by the lemmas' labels and hidden labels, ``dimensions`` by the question's keys
    (prompts/n1.py, ``dimension_list``), ``codes`` the schemes Autonomies and KnowledgeTypes by notation."""
    dropped: Counter[str] = Counter()
    values = _Values({folded(name): iri for name, iri in operators.items()}, dimensions, codes, dropped)
    entries: dict[str, list[Mapping[str, Any]]] = {statement.key: [] for statement in asked}
    for given in answer["decompositions"]:
        if (key := given["statementId"].strip()) in entries:
            entries[key].append(given)
        else:
            dropped["unknown_statement"] += 1
    made: dict[UUID, list[NewDecomposition]] = {}
    unanswered = []
    for statement in asked:
        if (read := _statement(statement, entries[statement.key], values)) is None:
            unanswered.append(statement.statement_id)
        else:
            made[statement.statement_id] = read
    return ReadDecompositions(made, dropped, unanswered)


@dataclass(frozen=True)
class _Values:
    """The lists to choose from, and the count of what is dropped."""

    operators: Mapping[str, str]  # by the folded name
    dimensions: Mapping[str, str]
    codes: Mapping[str, Mapping[str, str]]
    dropped: Counter[str]

    def chosen(self, name: str | None, values: Mapping[str, str], reason: str) -> str | None:
        """The IRI of the value named; None where none is named or, counted, where the list has no such."""
        if not name:
            return None
        if (iri := values.get(name)) is None:
            self.dropped[reason] += 1
        return iri


def _statement(
    asked: AskedStatement, entries: Sequence[Mapping[str, Any]], values: _Values
) -> list[NewDecomposition] | None:
    """The statement's decompositions, None where the entries hold no answer."""
    made: list[NewDecomposition] = []
    unread = False  # an entry that may name an action
    without_action = empty = 0  # the entries that name none, and those of them that say nothing else
    for given in entries:
        action, *parts = (_trimmed(given[name]) for name in _TEXTS)
        if (reason := _unkept(action, *parts)) is not None:
            values.dropped[reason] += 1
            unread = True
        elif action is None:
            without_action += 1
            if any(parts):
                values.dropped["action_blank"] += 1
            else:
                empty += 1
        elif (new := _decomposition(asked, given, action, parts, values)) in made:
            values.dropped["duplicate"] += 1
        elif len(made) == MOST_OF_A_STATEMENT:
            values.dropped["too_many"] += 1
        else:
            made.append(new)
    if made or unread or not without_action:
        if empty:
            values.dropped["empty_beside_others"] += empty
        return made or None
    if empty > 1:
        values.dropped["duplicate"] += empty - 1
    return []


def _decomposition(
    asked: AskedStatement, given: Mapping[str, Any], action: str, parts: Sequence[str | None], values: _Values
) -> NewDecomposition:
    object_text, condition, quality, development = parts
    lemma, dimension = given["operatorLemma"], _trimmed(given["competenceDimension"])
    operator = values.chosen(None if lemma is None else folded(lemma), values.operators, "unknown_lemma")
    autonomies, knowledge_types = (values.codes.get(name, {}) for name in ("Autonomies", "KnowledgeTypes"))
    said = [part for part in (condition, quality, development) if part is not None]
    checks = backcheck(asked.verbatim, action, object_text or "", said, operator is not None)
    return NewDecomposition(
        action,
        object_text,
        operator_iri=operator,
        condition_text=condition,
        quality_criterion=quality,
        development_qualifier=development,
        autonomy=values.chosen(given["autonomy"], autonomies, "unknown_autonomy"),
        knowledge_type=values.chosen(given["knowledgeType"], knowledge_types, "unknown_knowledge_type"),
        competence_dimension=values.chosen(dimension, values.dimensions, "unknown_dimension"),
        checks=checks,
        confidence=decomposition_confidence(checks),
    )


def _trimmed(text: str | None) -> str | None:
    """The text without its edges, None where nothing is left of it but signs that say nothing."""
    text = None if text is None else text.strip()
    return text if text and folded(text) else None


def _unkept(*texts: str | None) -> str | None:
    """Why the table does not keep one of the texts, None where it keeps them all."""
    said = [text for text in texts if text is not None]
    if any(UNSTORABLE.search(text) for text in said):
        return "text_unstorable"
    return "text_too_long" if any(len(text) > TEXT_LIMIT for text in said) else None
