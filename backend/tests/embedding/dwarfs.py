"""Dwarf models the tests make of invented words, in the files the pinned models have
(app/embedding/models.py): a few words of a few dimensions, reckoned with by the same code. They need the
libraries only the converter's image has; elsewhere their tests are skipped, but where
CURRICARTA_REQUIRE_EMBEDDING is set (.github/workflows/converter.yml) they fail instead."""

import importlib
import os
from collections.abc import Mapping, Sequence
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


def word_tokenizer(folder: Path, words: Sequence[str]) -> Any:
    """Whole words between spaces; any other word is ``UNKNOWN``, whose number is 0."""
    from tokenizers import Tokenizer, models, pre_tokenizers

    vocabulary = {word: number for number, word in enumerate([UNKNOWN, *words])}
    tokenizer = Tokenizer(models.WordLevel(vocabulary, unk_token=UNKNOWN))
    tokenizer.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    return _kept(tokenizer, folder)


def piece_tokenizer(folder: Path, pieces: Sequence[str]) -> Any:
    """Pieces of words, as the pinned models' tokenizers cut them: a word begins with the mark ▁, and its
    number is told by the file alone. ``UNKNOWN`` is 0, the mark 1."""
    from tokenizers import Tokenizer, models, pre_tokenizers

    listed = [(UNKNOWN, 0.0), ("▁", -4.0), *((piece, -1.0) for piece in pieces)]
    tokenizer = Tokenizer(models.Unigram(listed, unk_id=0))
    tokenizer.pre_tokenizer = pre_tokenizers.Metaspace()
    return _kept(tokenizer, folder)


def _kept(tokenizer: Any, folder: Path) -> Any:
    folder.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(folder / "tokenizer.json"))
    return tokenizer


def m2v_weights(folder: Path, rows: Sequence[Sequence[int]], **beside: Any) -> None:
    """``model.safetensors`` as model2vec writes it: a row of int8 a token, and arrays ``beside`` them."""
    import numpy
    from safetensors.numpy import save_file

    arrays: Mapping[str, Any] = {"embeddings": numpy.array(rows, dtype=numpy.int8), **beside}
    save_file(dict(arrays), str(folder / "model.safetensors"))
