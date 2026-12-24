"""m2v (plan M3b V6, D2): a static model, JanSchachtschabel/m2v-gte-256-int8-edu - a row of int8 for each
token, a text's vector the normalized mean of its tokens' rows. Reckoned as model2vec 0.8.2 does, without that
package, with two differences: the unknown token is dropped with a tokenizer of pieces (Unigram) too, where
model2vec finds no name for it and keeps its row; and a text no vector can be made of has None - model2vec
gives the zero vector, or for a lone word mark (app/embedding/tokens.py) the mark's row.

A change that gives other vectors raises ``encoder`` in ``EMBEDDERS`` (app/embedding/base.py).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from app.embedding.base import EMBEDDERS
from app.embedding.tokens import Tokens

LONGEST: Final = 512  # the tokens of a text that count


class M2v:
    name = "m2v"
    version = EMBEDDERS["m2v"].version
    dimensions = EMBEDDERS["m2v"].dimensions

    def __init__(self, directory: Path) -> None:
        import numpy  # in the converter's image alone, as safetensors
        from safetensors.numpy import load_file

        self._numpy: Any = numpy
        arrays: dict[str, Any] = load_file(str(directory / "model.safetensors"))
        self._rows = arrays["embeddings"]
        # where tokens share rows (model2vec's vocabulary quantization): each token's row, and its weight
        self._mapping, self._weights = arrays.get("mapping"), arrays.get("weights")
        self._tokens = Tokens(directory / "tokenizer.json")
        lengths = [len(token) for token in self._tokens.tokenizer.get_vocab()]
        self._signs = LONGEST * int(numpy.median(lengths))  # of a text, before it is cut into tokens

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        known = self._tokens.known([text[: self._signs] for text in texts])
        return [self._vector(tokens[:LONGEST]) for tokens in known]

    def _vector(self, tokens: list[int]) -> list[float] | None:
        if not tokens:
            return None
        rows = self._rows[tokens if self._mapping is None else self._mapping[tokens]].astype("float32")
        if self._weights is not None:
            rows *= self._weights[tokens].astype("float32")[:, None]
        mean = rows.mean(axis=0)
        length = self._numpy.linalg.norm(mean)
        if not length:  # rows that cancel each other out: no direction
            return None
        vector: list[float] = (mean / length).tolist()
        return vector
