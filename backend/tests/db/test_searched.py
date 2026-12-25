"""One spelling for a stored title and a term asked (app/db/searched.py): the rule in SQL is the one a term is
cleaned by as it comes in."""

import re
import unicodedata

import psycopg
import pytest

from app.api.source_register import _shown
from app.db.searched import _AS_IT_IS, _SPACES, _UNSEEN, one_spelling

SIGNS = [
    sign
    for sign in map(chr, range(1, 0x110000))
    if unicodedata.category(sign) not in {"Cs", "Cn"}  # no text, and what one Unicode version has not yet
]


@pytest.mark.pg
def test_the_database_spells_a_title_as_a_term_is_spelt(database_url: str) -> None:
    # each sign within a word, and what composes only once a sign between is gone
    texts = [f"a{sign}b" for sign in SIGNS if sign < "\U00010000"] + ["Pru\u00ad\u0308fung\u00a0", "", "ß\n"]

    with psycopg.connect(database_url) as connection:
        spelt = connection.execute(
            f"SELECT t, {one_spelling('t')} FROM unnest(%s::text[]) t",  # noqa: S608 - fixed parts
            (texts,),
        ).fetchall()

    assert [text for text, one in spelt if one != unicodedata.normalize("NFC", str(_shown(text)))] == []
    assert len(spelt) == len(texts)


def test_the_classes_are_the_rule_for_a_term() -> None:
    spaces = {sign for sign in SIGNS if sign != " " and _shown(sign) == " "}
    unseen = {sign for sign in SIGNS if _shown(sign) == ""}

    assert {sign for sign in SIGNS if re.match(f"[{_SPACES}]", sign)} == spaces
    assert {sign for sign in SIGNS if re.match(f"[{_UNSEEN}]", sign)} == unseen


def test_what_is_left_as_it_is_needs_no_rewriting() -> None:
    left = [sign for sign in SIGNS if re.match(f"[{_AS_IT_IS}]", sign)]

    assert [sign for sign in left if _shown(sign) != sign] == []
    assert [sign for sign in left if unicodedata.combining(sign)] == []
    assert set("Lehrplan für Übung, Größe & Maß \N{EN DASH} „5“ (100 %) …") <= set(left)
