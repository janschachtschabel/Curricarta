"""What a dwarf model is made of, invented words in the files the pinned one has (app/embedding/models.py),
reckoned with by the same code. It needs the libraries only the converter's image has; elsewhere its tests are
skipped, but where CURRICARTA_REQUIRE_EMBEDDING is set (.github/workflows/converter.yml) they fail instead."""

import importlib
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

REQUIRED = "CURRICARTA_REQUIRE_EMBEDDING"
UNKNOWN = "<unk>"


def need(*libraries: str) -> None:
    """The calling module's tests skipped where one of ``libraries`` is missing."""
    for library in libraries:
        if os.environ.get(REQUIRED):
            importlib.import_module(library)
        else:
            pytest.importorskip(library)


def piece_tokenizer(folder: Path, pieces: Sequence[str]) -> Any:
    """Pieces of words, as the pinned model's tokenizer cuts them: a word begins with the mark ▁, and its
    number is told by the file alone. ``UNKNOWN`` is 0, the mark 1."""
    from tokenizers import Tokenizer, models, pre_tokenizers

    listed = [(UNKNOWN, 0.0), ("▁", -4.0), *((piece, -1.0) for piece in pieces)]
    tokenizer = Tokenizer(models.Unigram(listed, unk_id=0))
    tokenizer.pre_tokenizer = pre_tokenizers.Metaspace()
    folder.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(folder / "tokenizer.json"))
    return tokenizer
