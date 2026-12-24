"""What the embedders share of reading a text (plan M3b D2): the model's tokenizer.json, read by tokenizers
alone - transformers would build a tokenizer of its own from it -, and the tokens a text is known by."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_WORD_MARK = "▁"  # where a word begins, in a tokenizer of pieces; alone it says nothing of a text


class Tokens:
    def __init__(self, path: Path) -> None:
        from tokenizers import Tokenizer  # in the converter's image alone

        self.tokenizer: Any = Tokenizer.from_file(str(path))
        # the file may bring a cut and a filling of its own: neither is ours
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        self._unknown = _unknown(json.loads(path.read_text(encoding="utf-8"))["model"])

    def known(self, texts: Sequence[str]) -> list[list[int]]:
        """Each text's tokens without the unknown ones and without those a model sets around a text; none
        where nothing but word marks is left."""
        read = self.tokenizer.encode_batch_fast(list(texts), add_special_tokens=False)
        kept = [[token for token in encoding.ids if token != self._unknown] for encoding in read]
        return [tokens if any(map(self._says, tokens)) else [] for tokens in kept]

    def _says(self, token: int) -> bool:
        return bool(self.tokenizer.id_to_token(token).strip(_WORD_MARK))


def _unknown(model: dict[str, Any]) -> int | None:
    """The number of the unknown token, by the file: a model of pieces (Unigram) has it as ``unk_id``, which
    the library does not hand out; the others name the token."""
    if "unk_id" in model:
        number: int | None = model["unk_id"]
        return number
    vocabulary: dict[str, int] = model["vocab"]
    return vocabulary.get(model.get("unk_token") or "")
