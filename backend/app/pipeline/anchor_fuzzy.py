"""The fuzzy stage of checking a wording against the text of its anchor's blocks (plan M1 8.1), after
the old app's ce_api/services/extraction/anchors.py: the passage most like the wording, among the places
its rare words lead to, tightened to what the two share (app/pipeline/anchor_passage.py). Normalized
where the document's words there are the wording's - case, marks, spacing, composed or decomposed
letters and words parted at a line's end, by a soft hyphen or by a hyphen and a space inside a block
aside - else fuzzy with its likeness: no proof of the wording (konzept §5.1). A passage's likeness can
be less than ``MIN_RATIO``, the window's never: a passage that holds all of the wording and runs on past
a parenthesis it left out scores less than the window it was tightened from (``_passage``).

difflib is pure Python and its cost grows with both lengths: over a long text it once took 22 s (old
app, audit E-20). So the wording's opening is aligned at no more than ``FUZZY_PLACES`` places, where one
of its words stands that the text holds at most ``FUZZY_RARE`` times (or its rarest) - overlapping ones
as one stretch, and only where none holds the wording each alone again -, and the caller gives no
wording longer than ``anchor_check.MAX_FUZZY``. A table block of a whole plan stays bounded so.
"""

import difflib
import re
import unicodedata

import regex

from app.domain.wording import SUPPLEMENTING, unparted
from app.pipeline.anchor_match import Hit, words
from app.pipeline.anchor_passage import candidates

FUZZY_QUOTE = 300  # the wording's opening the places are looked for with
FUZZY_PLACES = 32
FUZZY_RARE = 4
_WORD = re.compile(r"\w{3,}")
# The likeness asked of a passage, and how much less a passage tightened from the window may score
# before the window is the better passage (old app, live replay 2026-10-04).
MIN_RATIO = 0.8
CLEARLY_WORSE = 0.05
# How far past the window its passage may run: a wording that left out words before the longest shared
# stretch starts the window late by as many characters; 24 hold the two or three words it drops.
TIGHTEN_MARGIN = 24
# A word parted inside a block: a letter, a hyphen, a space, a small letter (pdfplumber keeps a line-end
# hyphen and makes the break a space). Not where the hyphen stands for the elided part of a compound -
# before "und", "oder", "bis", "sowie", "bzw." ("Kühl- und Wärmedämmmaßnahmen"), or before a comma
# ("Haupt-, Real- und ..."), which no space follows.
_IN_BLOCK = regex.compile(
    "(?<=\\p{L})[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}]\\h+(?!(?:" + SUPPLEMENTING + ")\\b)(?=\\p{Ll})"
)


def fuzzy(target: str, text: str) -> Hit | None:
    """The passage most like the wording, with ``normalized`` or ``fuzzy``; None under ``MIN_RATIO``."""
    window = _fuzzy_span(target, text)
    if window is None:
        return None
    low, high, likeness = window
    start, end, score = _passage(text, low, high, target, likeness)
    found = text[start:end]
    if _joined(found) == _joined(target) or _apart(found) == _apart(target):
        return Hit(start, end, "normalized")
    return Hit(start, end, "fuzzy", round(score, 3))


def _joined(text: str) -> list[str]:
    """The words of ``text`` as a normalized match compares them: composed, case folded, whole where a
    hyphen at a line's end parted one - a block keeps its lines (app/conversion/lines.py) - or where a
    conversion kept that hyphen inside a block and made the break a space ("Schwingungsbil- der")."""
    return [word.casefold() for word in words(_IN_BLOCK.sub("", unparted(text)))]


def _apart(text: str) -> list[str]:
    """The same with a hyphen at a line's end left between two words: "Fach-" / "und
    Methodenkompetenz" supplements a word, as "Kompe-" / "tenzen" parts one (domain/wording.py)."""
    return [word.casefold() for word in words(unicodedata.normalize("NFC", text))]


def _fuzzy_span(target: str, text: str) -> tuple[int, int, float] | None:
    """The window most like the wording among its rare words' places, and how alike: the opening is
    aligned on the longest stretch it shares there, the best score wins (the earliest among equals), and
    the whole wording then has to match a window of its own length - an opening the text holds does not
    carry an invented rest. Where no merged stretch holds such a window, each place is aligned alone: in
    a short text the places merge, and the longest stretch shared there may stand beside the passage."""
    probe = target[:FUZZY_QUOTE]
    places = _places(probe, text)
    merged = _merged(places)
    best = _best(probe, text, merged)
    if (best is None or best[0] < MIN_RATIO) and len(merged) < len(places):
        best = _best(probe, text, sorted(set(places)))
    if best is None or best[0] < MIN_RATIO:
        return None
    likeness, start = best
    end = min(len(text), start + len(target))
    if len(target) > len(probe):
        likeness = ratio(text[start:end], target)
        if likeness < MIN_RATIO:
            return None
    return start, end, likeness


def _best(probe: str, text: str, stretches: list[tuple[int, int]]) -> tuple[float, int] | None:
    """The window most like the probe among the stretches, the first among equals: score and start."""
    best: tuple[float, int] | None = None
    for low, high in stretches:
        found = _aligned(probe, text, low, high)
        if found is not None and (best is None or found[0] > best[0]):
            best = found
    return best


def _places(probe: str, text: str) -> list[tuple[int, int]]:
    """Stretches of ``text`` where ``probe`` would stand if one of its rare words stood there - one the
    text holds at most ``FUZZY_RARE`` times, or its rarest where none is that rare: the rarest words
    first, at most ``FUZZY_PLACES`` stretches, half the probe's length to spare on either side, in the
    text's order. A commoner word leads to every passage that shares only a plan's recurring wording
    ("Lernfeld", "Zeitrichtwert")."""
    offsets: dict[str, int] = {}
    for match in _WORD.finditer(probe):
        offsets.setdefault(match.group(), match.start())
    counted = sorted((text.count(word), at, word) for word, at in offsets.items())
    counted = [entry for entry in counted if entry[0]]
    rare = max(FUZZY_RARE, counted[0][0]) if counted else 0
    spare = len(probe) // 2
    stretches: list[tuple[int, int]] = []
    for count, offset, word in counted:
        if count > rare or len(stretches) == FUZZY_PLACES:
            break
        at = text.find(word)
        while at != -1 and len(stretches) < FUZZY_PLACES:
            begin = at - offset
            stretches.append((max(0, begin - spare), min(len(text), begin + len(probe) + spare)))
            at = text.find(word, at + 1)
    return sorted(stretches)


def _merged(stretches: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The stretches, in the text's order, with overlapping ones as one."""
    merged: list[tuple[int, int]] = []
    for low, high in stretches:
        if merged and low <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], high))
        else:
            merged.append((low, high))
    return merged


def _aligned(probe: str, text: str, low: int, high: int) -> tuple[float, int] | None:
    """How alike the window of the probe's length is where the probe aligns on the longest stretch it
    shares with ``text[low:high]``, and where that window starts."""
    region = text[low:high]
    matcher = difflib.SequenceMatcher(None, region, probe, autojunk=False)
    block = matcher.find_longest_match(0, len(region), 0, len(probe))
    if block.size == 0:
        return None
    start = max(0, low + block.a - block.b)
    return ratio(text[start : start + len(probe)], probe), start


def _passage(text: str, low: int, high: int, target: str, likeness: float) -> tuple[int, int, float]:
    """The first passage ``candidates`` offers that is no worse than the window: not clearly less alike
    than ``MIN_RATIO`` or the window's likeness, or holding all of the wording but that much and no less
    than the window - then the rest of it is what the wording left out (a parenthesis: 0.78 against
    0.86). The window itself where none is."""
    floor = max(MIN_RATIO, likeness) - CLEARLY_WORSE
    whole = max(_held(likeness, high - low, target), 1 - CLEARLY_WORSE)
    for start, end in candidates(text, low, high, target, margin=TIGHTEN_MARGIN):
        score = ratio(text[start:end], target)
        if score >= floor or _held(score, end - start, target) >= whole:
            break
    return start, end, score


def _held(likeness: float, length: int, target: str) -> float:
    """How much of the wording a passage of ``length`` holds, from their ratio: twice the characters the
    two share over both lengths."""
    return likeness * (length + len(target)) / (2 * max(len(target), 1))


def ratio(text: str, target: str) -> float:
    return difflib.SequenceMatcher(None, text, target, autojunk=False).ratio()
