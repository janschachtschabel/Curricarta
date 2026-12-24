"""Embedders the tests start in a child process: one that reckons a vector of a text's trigrams, without a
model or a library, and some that go wrong. They take the place of m2v and moz through ``models`` alone, the
argument of ``embed_in_child`` and ``embed_document``; no setting names one."""

import hashlib
import math
import os
import time
from collections.abc import Sequence
from pathlib import Path

from app.embedding.base import EmbedderModel

DIMENSIONS = 64
BEAT = "CURRICARTA_TEST_BEAT"  # the file Working counts into


class Trigrams:
    """The trigrams of a text's signs, each counted in the dimension its SHA-256 falls on; a text without a
    letter is mute."""

    name = "trigrams"
    version = "0123456789ab/1"
    dimensions = DIMENSIONS

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        return [_vector(text) for text in texts]


class TellingItsFolder(Trigrams):
    """A vector for a text that is its folder's path, none for any other."""

    dimensions = 1

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        return [[1.0] if text == self.directory.as_posix() else None for text in texts]


class OneShort(Trigrams):
    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        return super().embed(texts[1:])


class Spoiling(Trigrams):
    """A vector no table takes for a text that names one."""

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        rest = [0.0] * (DIMENSIONS - 1)
        spoilt: dict[str, list[float]] = {
            "zero": [0.0, *rest],
            "nan": [math.nan, *rest],
            "infinite": [math.inf, *rest],
            "vanishing": [1e-9, *rest],  # zero once it is stored: halfvec holds no number so small
            "short": [1.0],
        }
        return [spoilt.get(text, _vector(text)) for text in texts]


class Raising(Trigrams):
    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        raise RuntimeError(f"cannot embed {texts}")


class Exhausted(Trigrams):
    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        raise MemoryError


class Vanishing(Trigrams):
    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        os._exit(7)


class Working(Trigrams):
    """Counts into the file ``BEAT`` names until it is stopped."""

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        count = 0
        while True:
            count += 1
            with open(os.environ[BEAT], "a", encoding="ascii") as beat:
                beat.write(".")
            time.sleep(0.05)


def standing_in(embedder: type[Trigrams] = Trigrams, encoder: int = 1) -> EmbedderModel:
    """``embedder`` pinned as a model is."""
    source = f"{embedder.__module__}:{embedder.__name__}"
    return EmbedderModel("0123456789abcdef", encoder, embedder.dimensions, source)


def beats(beat: Path) -> int:
    return beat.stat().st_size if beat.exists() else 0


def _vector(text: str) -> list[float] | None:
    if not any(sign.isalpha() for sign in text):
        return None
    counts = [0.0] * DIMENSIONS
    padded = f"  {text.casefold()} "
    for start in range(len(padded) - 2):
        digest = hashlib.sha256(padded[start : start + 3].encode()).digest()
        counts[int.from_bytes(digest[:8]) % DIMENSIONS] += 1
    length = math.sqrt(sum(count * count for count in counts))
    return [count / length for count in counts]
