"""The rules that link a concept to authority data without a model (plan M3c C2, V4): pure functions over what
app/db/authority_search.py found. Linked is only what one entry alone can mean; anything else with a candidate
is ``open``, for the model or the editors to settle, and without one ``none``. A wrong link is worse than an
open case.

A concept's qualifier is compared as the parenthesis a title closes with: "Folge" of "Mathematik" is "Folge
(Mathematik)" and no other. Its alternatives bring candidates and link nothing - but for a competency, whose
label is put together of a content and an operator, stiffly. Entries are counted, not the names or keys they
were found by. A key finds more than is linked: what differs by an article or in its case (``same_name``) is a
candidate, and no more.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.db.alignment_lookup import DueSource, Outcome
from app.db.anchors import CV
from app.db.authority_search import Found
from app.db.occupation_search import EscoOccupations
from app.domain.alignment import alignment_confidence, base_key, same_name
from app.domain.concepts import label_key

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


def decide_title(source: DueSource, found: Mapping[str, Sequence[Found]]) -> Decision:
    """``n2.title``: the concept and Wikipedia's titles, ``found`` by its keys (``titled``, ``keys_of``). With
    a qualifier its very title is linked, without one the only title of its word, which has no qualifier
    either; never a disambiguation page, nor one of several titles. An entry the label's key found by a
    variant holds the link back, one that only an alternative found does not. The only title is the
    only one with an item: others, redirects mostly, are not in the data (app/authority/wikidata.py) and hold
    nothing back."""
    name = _qualified(source.label, source.qualifier)
    key, wanted = base_key(name), label_key(name)
    titles = _distinct(found[key])
    if source.qualifier:  # other qualifiers' titles are of other things
        titles = [each for each in titles if _base(each) != key or _key(each) == wanted]
    elif wanted != key:  # a parenthesis in the label: no word alone
        titles = []
    if len(titles) == 1 and same_name(titles[0].label, name) and not titles[0].ambiguous:
        return _linked(titles[0], "n2.title", RECONCILIATION)
    return _left(_distinct(each for entries in found.values() for each in entries))


def decide_record(
    source: DueSource, items: Mapping[str, bool], of_items: Sequence[Found], named: Sequence[Found],
    *, refused: Collection[str], has_title: bool,
) -> Decision:  # fmt: skip
    """The concept and the GND. ``items`` are the QIDs it is linked to, each with whether that is confirmed; a
    proposed one counts only where it was read from the present label (its ``source_hash``), which is for the
    caller to see to. ``refused`` are the QIDs rejected for it: a record of one of these is never linked.
    ``of_items`` are the records that name the items, ``named`` those found by the concept's keys.
    ``has_title`` says that Wikidata's active release has a title for it, linked, open or rejected; not where
    none is loaded.

    ``n2.item``: the only record of the only item. ``n2.name``, where there is neither item nor title
    (several titles are the proof of a homonym, and of one the item decides): the only record found by any of
    the concept's names, if that is its preferred name. A second one leaves the case open whichever name it
    was found by, as what was found does not say it: a variant of the label, or an alternative."""
    by_item, by_name = _distinct(of_items), _distinct(named)
    if items:
        if len(items) == 1 and len(by_item) == 1 and by_item[0].same_as not in refused:
            (confirmed,) = items.values()
            return _linked(by_item[0], "n2.item", LOOKUP, item_confirmed=confirmed)
    elif (
        not has_title and len(by_name) == 1 and by_name[0].same_as not in refused
        and same_name(by_name[0].label, _qualified(source.label, source.qualifier))
    ):  # fmt: skip
        return _linked(by_name[0], "n2.name", RECONCILIATION)
    return _left([*by_item, *by_name])


def decide_skill(source: DueSource, named: Sequence[Found], *, like: bool) -> Decision:
    """``n2.skill``: the competency and ESCO's skills, ``named`` those found by its keys, ``like`` whether
    any is alike (``any_skill_like``), which makes a candidate and no more. Linked is the only one found by a
    name, if the label or an alternative is its preferred name; one found by a variant leaves the case open.
    Entries of another kind, such as occupations, are none."""
    skills = [each for each in _distinct(named) if each.kind == "skill"]
    names = [_qualified(name, source.qualifier) for name in (source.label, *source.alternatives)]
    if len(skills) == 1 and any(same_name(skills[0].label, name) for name in names):
        return _linked(skills[0], "n2.skill", RECONCILIATION)
    return Decision("open" if skills or like else "none")


def decide_occupation(found: EscoOccupations) -> Decision:
    """``n2.occupation``: an occupation and ESCO's, ``found`` by the KldB's key and by words
    (app/db/occupation_search.py). Linked is the only candidate named as it is, by its own name or an
    alternative; the group alone says no more than what may be meant."""
    named = [each for each in found.candidates if each.id in found.named]
    if len(named) == 1:
        return _linked(named[0], "n2.occupation", LOOKUP)
    return _left(found.candidates)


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
