"""Whether ESCO has any skill alike (app/db/authority_search.py, ``any_skill_like``): the answer of
``skills_like`` for every text, without its dear search where a whole word says it already. Every entry is
invented."""

import random
from collections.abc import Sequence
from typing import Any

import psycopg
import pytest

from app.db import authority_search
from app.db.authority_search import Found, any_skill_like, skills_like
from app.db.measure_words import invented
from tests.db.test_authority_search import SIGNS, connection, entry, iri, led_by, load, skill

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection"]  # the fixture

WORDS = invented(400, 0, 20, 7)
# Of each kind, and whether a skill is alike; None where both are to be among them
KINDS: dict[str, tuple[list[str], bool | None]] = {
    "whole word": (["Folgen", "die Folge", "Zahlen und Folgen erfinden"], True),
    "likeness alone": (["Stromsterke", "Geschwindigkeitsmessungen"], True),
    "whole word of an occupation, likeness of a skill": (["Stromsterke Glimmerfalter"], True),
    "whole word of no skill": (["Glimmerfalter", "Gaukler", "Veraltetes"], False),
    "stop words alone": (["und", "die und der", "nicht"], None),
    "empty": (["", "   ", SIGNS], False),
    "nothing alike": (["Xyzzyq", "Qwrtzp Vbnmx"], False),
    "invented": ([asked.text.text for some in WORDS.asked.values() for asked in some], None),
    "many words": ([" ".join(f"qx{n}zw" for n in range(150)), " ".join(["qxzw"] * 150 + ["Folgen"])], None),
}


async def loaded(connection: psycopg.AsyncConnection) -> None:
    await load(connection, "esco", skill(1, "Veraltetes tun"), version="0")
    await load(
        connection, "esco",
        skill(1, "Folgen erfinden"), skill(2, "Stromstärke messen"), skill(3, "Geschwindigkeit messen"),
        skill(4, "Regeln nicht brechen"),
        entry(iri(5, "occupation"), "Glimmerfalter", kind="occupation", code="9998"),
        *(skill(10 + n, label.text) for n, label in enumerate(WORDS.concepts[:60])),
    )  # fmt: skip
    await load(connection, "kldb", entry("99998", "Gaukler", kind="kldb", code="99998"))


async def test_it_answers_as_the_search_does_for_every_text(connection: psycopg.AsyncConnection) -> None:
    await loaded(connection)
    # one call for all, in an order that mixes the kinds
    texts = [(kind, text) for kind, (some, _) in KINDS.items() for text in some]
    random.Random(1).shuffle(texts)  # noqa: S311 - an order, no secret

    found = await any_skill_like(connection, [text for _, text in texts])

    searched = await skills_like(connection, [text for _, text in texts], limit=1)
    assert found == [bool(each) for each in searched]
    for kind, (_, alike) in KINDS.items():
        said = {answer for (of, _), answer in zip(texts, found, strict=True) if of == kind}
        assert said == {alike} or alike is None, kind
    assert await any_skill_like(connection, []) == []


async def test_a_text_that_says_a_skill_s_word_is_not_compared_by_likeness(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    await loaded(connection)
    compared: list[list[str]] = []

    async def watched(
        connection: psycopg.AsyncConnection, texts: Sequence[str], **more: Any
    ) -> list[list[Found]]:
        compared.append(list(texts))
        return await skills_like(connection, texts, **more)

    monkeypatch.setattr(authority_search, "skills_like", watched)

    answers = await any_skill_like(connection, ["Folgen", "Stromsterke", "Zahlen erfinden", "Xyzzyq"])

    assert answers == [True, True, True, False]
    assert compared == [["Stromsterke", "Xyzzyq"]]


async def test_the_words_are_looked_up_in_their_index(connection: psycopg.AsyncConnection) -> None:
    many = [f"{number * 7919 % 100_003:x} {number * 104_729 % 1_000_003:x}" for number in range(6000)]
    await load(connection, "esco", *(skill(n, label) for n, label in enumerate(many)))

    # before the server has counted the rows, as after a swap, and after
    for _ in range(2):
        read = await led_by(connection, authority_search.shared(many[:200]))
        assert "authority_label_words" in read
        assert not {"authority_label", "authority_label_trigrams"} & read
        await connection.execute("ANALYZE authority_label, authority_entry")
