"""The rules that link a concept to authority data without a model (plan M3c C2, V4): pure functions over what
app/db/authority_search.py found. Linked is only what one entry alone can mean; anything else with a candidate
is ``open``, for the model or the editors to settle, and without one ``none``. A wrong link is worse than an
open case.

A concept's qualifier is compared as the parenthesis a title closes with: "Folge" of "Mathematik" is "Folge
(Mathematik)" and no other. Its alternatives bring candidates and link nothing - but for a competency, whose
label is put together of a content and an operator, stiffly. Entries are counted, not the names or keys they
were found by.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal

from app.db.alignment_lookup import DueSource
from app.db.anchors import CV
from app.db.authority_search import Found
from app.domain.alignment import alignment_confidence, base_key
from app.domain.concepts import label_key

Outcome = Literal["linked", "open", "none"]  # as alignment_lookup has them
RECONCILIATION: Final = CV + "meth_reconciliation"
LOOKUP: Final = CV + "meth_lookup"


@dataclass(frozen=True)
class Decision:
    """What the rules say of a concept in a system: where it is ``linked``, to which ``target``, by which rule
    and method (cv:Methods), and how sure that is."""

    outcome: Outcome
    target: Found | None = None
    rule_id: str | None = None
    method: str | None = None
    confidence: Decimal | None = None


def keys_of(source: DueSource) -> tuple[str, ...]:
    """The keys to look the concept up by (``titled``): of its label and alternatives, bare and with its
    qualifier, whose key is another where the label has a parenthesis of its own."""
    names = (source.label, *source.alternatives)
    return tuple(dict.fromkeys(
        base_key(each) for name in names for each in (name, _qualified(name, source.qualifier))
    ))  # fmt: skip


def decide_title(source: DueSource, found: Sequence[Found]) -> Decision:
    """``n2.title``: the concept and the Wikipedia titles ``found`` by its keys. With a qualifier its very
    title is linked, without one the only title of its word, which has no qualifier either; never a
    disambiguation page, nor one of several titles."""
    entries = _distinct(found)
    wanted = label_key(_qualified(source.label, source.qualifier))
    key_of = _key if source.qualifier else _base
    titles = [each for each in entries if key_of(each) == wanted]
    if len(titles) == 1 and _key(titles[0]) == wanted and not titles[0].ambiguous:
        return _linked(titles[0], "n2.title", RECONCILIATION)
    return _left(entries)


def decide_record(
    source: DueSource, items: Mapping[str, bool], of_items: Sequence[Found], named: Sequence[Found]
) -> Decision:
    """The concept and the GND. ``items`` are the QIDs it is linked to, proposed or confirmed, each with
    whether it is confirmed, ``of_items`` the records that name them, ``named`` those found by its keys.

    ``n2.item``: the only record of the only item. ``n2.name``, where there is no item: the only record found
    by any of the concept's names, if that is its preferred name. A second one leaves the case open whichever
    name it was found by, as what was found does not say it: a variant of the label, or an alternative."""
    by_item, by_name = _distinct(of_items), _distinct(named)
    if items:
        if len(items) == 1 and len(by_item) == 1:
            (confirmed,) = items.values()
            return _linked(by_item[0], "n2.item", LOOKUP, item_confirmed=confirmed)
    elif len(by_name) == 1 and _key(by_name[0]) == label_key(_qualified(source.label, source.qualifier)):
        return _linked(by_name[0], "n2.name", RECONCILIATION)
    return _left([*by_item, *by_name])


def decide_skill(source: DueSource, named: Sequence[Found], like: Sequence[Found]) -> Decision:
    """``n2.skill``: the competency and ESCO's skills, ``named`` those found by its keys, ``like`` those alike
    (``skills_like``), which are candidates alone. Linked is the only one found by a name, if the label or an
    alternative is its preferred name; one found by a variant leaves the case open. Entries of another kind,
    such as occupations, are none."""
    skills = [each for each in _distinct(named) if each.kind == "skill"]
    wanted = {label_key(_qualified(name, source.qualifier)) for name in (source.label, *source.alternatives)}
    if len(skills) == 1 and _key(skills[0]) in wanted:
        return _linked(skills[0], "n2.skill", RECONCILIATION)
    return _left([*skills, *like])


def _linked(target: Found, rule_id: str, method: str, *, item_confirmed: bool = False) -> Decision:
    return Decision(
        "linked", target, rule_id, method, alignment_confidence(rule_id, item_confirmed=item_confirmed)
    )


def _left(candidates: Collection[Found]) -> Decision:
    return Decision("open" if candidates else "none")


def _distinct(found: Iterable[Found]) -> list[Found]:
    return list({each.id: each for each in found}.values())


def _qualified(name: str, qualifier: str) -> str:
    return f"{name} ({qualifier})" if qualifier else name


def _key(entry: Found) -> str | None:
    """The key of the entry's own name; None where that is of signs alone, and it was found by another."""
    try:
        return label_key(entry.label)
    except ValueError:
        return None


def _base(entry: Found) -> str | None:
    try:
        return base_key(entry.label)
    except ValueError:
        return None
