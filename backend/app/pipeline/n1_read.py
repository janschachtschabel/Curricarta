"""N1's decompositions read from an answer of the schema's form (plan M3b, E1; schema n1-zerlegung): each
under the statement its key names, its texts as the model gave them, checked back against the wording
(app/domain/interpretation.py), its confidence the pipeline's.

What is changed on the way: a text's edges are trimmed, and a blank one is none - an optional text the model
left empty, an object the statement does not name (which the check back tells). A lemma is looked up as
wordings are compared (``folded``: case, spacing), a key exactly but for its edges. Nothing else is
mended, and what is dropped is counted by its reason:

- an entry: ``unknown_statement`` (a key not asked), ``text_unstorable`` and ``text_too_long`` (no text the
  table keeps), ``action_blank`` (anything said, but no action), ``duplicate``, ``too_many``
  (past ``MOST_OF_A_STATEMENT``), ``empty_beside_others`` (nothing said, beside entries that say more);
- a value of a decomposition that is kept: ``unknown_lemma``, ``unknown_dimension``, ``unknown_autonomy``,
  ``unknown_knowledge_type`` (not in the caller's list, or a lemma's name that is two lemmas').

A statement whose entries say nothing at all has an empty list: that is an answer. One the answer leaves out,
or of which an entry was dropped as unreadable or without its action and no decomposition is left, is
unanswered: kept as empty, it would never be asked again.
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


def operator_names(
    preferred: Mapping[str, str],
    alternative: Mapping[str, Sequence[str]],
    hidden: Mapping[str, Sequence[str]],
) -> dict[str, str]:
    """The lemmas' IRIs by every name an answer may give them, folded as ``read_decompositions`` looks them
    up; each argument holds the lemmas' labels of its kind by IRI. A name of two lemmas names none of them,
    but where it is the one's preferred label and only a hidden one of the others: then the one."""
    kinds: list[dict[str, set[str]]] = []
    for labels in ({iri: [label] for iri, label in preferred.items()}, alternative, hidden):
        kinds.append({})
        for iri, names in labels.items():
            for name in filter(None, map(folded, names)):
                kinds[-1].setdefault(name, set()).add(iri)
    first, second, third = kinds
    found = {}
    for name in first | second | third:
        shown = first.get(name, set()) | second.get(name, set())
        named = shown if name in first and len(shown) == 1 else shown | third.get(name, set())
        if len(named) == 1:
            [found[name]] = named
    return found


def read_decompositions(
    answer: Mapping[str, Any],
    asked: Sequence[AskedStatement],
    operators: Mapping[str, str],
    *,
    dimensions: Mapping[str, str],
    codes: Mapping[str, Mapping[str, str]],
) -> ReadDecompositions:
    """The decompositions of ``answer`` to the question about ``asked``. The values to choose from, each by
    its IRI: ``operators`` as ``operator_names`` makes them, ``dimensions`` by the question's keys
    (prompts/n1.py, ``dimension_list``), ``codes`` the schemes Autonomies and KnowledgeTypes by notation -
    KeyError where one of the two is missing."""
    dropped: Counter[str] = Counter()
    lists = _Lists(operators, codes["Autonomies"], codes["KnowledgeTypes"], dimensions)
    entries: dict[str, list[Mapping[str, Any]]] = {statement.key: [] for statement in asked}
    for given in answer["decompositions"]:
        if (key := given["statementId"].strip()) in entries:
            entries[key].append(given)
        else:
            dropped["unknown_statement"] += 1
    made: dict[UUID, list[NewDecomposition]] = {}
    unanswered = []
    for statement in asked:
        if (read := _statement(statement, entries[statement.key], lists, dropped)) is None:
            unanswered.append(statement.statement_id)
        else:
            made[statement.statement_id] = read
    return ReadDecompositions(made, dropped, unanswered)


@dataclass(frozen=True)
class _Lists:
    """The values to choose from, their IRIs by the names an answer gives them."""

    operators: Mapping[str, str]
    autonomies: Mapping[str, str]
    knowledge_types: Mapping[str, str]
    dimensions: Mapping[str, str]

    def chosen(self, given: Mapping[str, Any]) -> tuple[tuple[str | None, ...], list[str]]:
        """The IRIs of the operator, autonomy, knowledge type and dimension an entry names, None where it
        names none or none of the list; and the reasons of the latter."""
        named = (
            ("unknown_lemma", folded(given["operatorLemma"] or ""), self.operators),
            ("unknown_autonomy", given["autonomy"], self.autonomies),
            ("unknown_knowledge_type", given["knowledgeType"], self.knowledge_types),
            ("unknown_dimension", _trimmed(given["competenceDimension"]), self.dimensions),
        )
        iris = tuple(values.get(name) if name else None for _, name, values in named)
        return iris, [reason for reason, name, values in named if name and name not in values]


def _statement(
    asked: AskedStatement, entries: Sequence[Mapping[str, Any]], lists: _Lists, dropped: Counter[str]
) -> list[NewDecomposition] | None:
    """The statement's decompositions, None where the entries hold no answer."""
    made: list[NewDecomposition] = []
    seen: set[tuple[str | None, ...]] = set()
    unread = False  # an entry that may name an action
    empty = 0
    for given in entries:
        if not any(_trimmed(value) for name, value in given.items() if name != "statementId"):
            empty += 1
            continue
        action, *parts = (_trimmed(given[name]) for name in _TEXTS)
        reason = _unkept(action, *parts)
        if reason is not None or action is None:
            dropped[reason or "action_blank"] += 1
            unread = True
            continue
        iris, unknown = lists.chosen(given)
        if (said := (action, *parts, *iris)) in seen:
            dropped["duplicate"] += 1
        elif len(made) == MOST_OF_A_STATEMENT:
            dropped["too_many"] += 1
        else:
            seen.add(said)
            dropped.update(unknown)
            made.append(_decomposition(asked, action, parts, iris))
    if made or unread:
        if empty:
            dropped["empty_beside_others"] += empty
        return made or None
    if empty > 1:
        dropped["duplicate"] += empty - 1
    return [] if empty else None


def _decomposition(
    asked: AskedStatement, action: str, parts: Sequence[str | None], iris: Sequence[str | None]
) -> NewDecomposition:
    object_text, condition, quality, development = parts
    operator, autonomy, knowledge_type, dimension = iris
    said = [part for part in (condition, quality, development) if part is not None]
    checks = backcheck(asked.verbatim, action, object_text or "", said, operator is not None)
    return NewDecomposition(
        action,
        object_text,
        operator_iri=operator,
        condition_text=condition,
        quality_criterion=quality,
        development_qualifier=development,
        autonomy=autonomy,
        knowledge_type=knowledge_type,
        competence_dimension=dimension,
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
