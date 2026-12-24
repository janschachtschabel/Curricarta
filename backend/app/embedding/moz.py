"""moz (plan M3b V7, D2b): Mozilla/moz-embeddings-de-en, German and English, by torch and transformers. A
text's vector is the mean of the BERT's last layer over its tokens, taken through a linear layer with a file
of its own, and normalized. The model marks a query by a word in front and a document by none, and wants the
word on both sides where short titles are compared with each other, as texts and concepts are here.

A change that gives other vectors raises ``encoder`` in ``MOZ`` (app/embedding/base.py).
"""

import json
from collections.abc import Sequence
from itertools import batched
from pathlib import Path
from typing import Any, Final

from app.embedding.base import MOZ

PREFIX: Final = "query: "
LONGEST: Final = 256  # the tokens of a text the model was made for, with <s>, the prefix and </s>
STACK: Final = 32  # the texts that go through the model together
WORD_MARK: Final = "▁"  # where a word begins, in a tokenizer of pieces


class Moz:
    name = MOZ.name
    version = MOZ.version
    dimensions = MOZ.dimensions

    def __init__(self, directory: Path) -> None:
        import torch  # in the converter's image alone, as tokenizers and transformers
        from tokenizers import Tokenizer
        from transformers import AutoModel
        from transformers.utils import logging as said

        # neither its progress bar nor its report of the load in the service's log: what counts is asked below
        said.disable_progress_bar()
        said.set_verbosity_error()
        self._torch: Any = torch
        # by tokenizers alone: transformers would build a tokenizer of its own from the file. The cut and the
        # filling the file brings are not ours
        path = directory / "tokenizer.json"
        self._tokenizer: Any = Tokenizer.from_file(str(path))
        self._tokenizer.enable_truncation(LONGEST)
        self._tokenizer.no_padding()
        # the unknown token's number in a tokenizer of pieces (Unigram): the library does not hand it out
        self._unknown: int = json.loads(path.read_text(encoding="utf-8"))["model"]["unk_id"]
        model, loaded = AutoModel.from_pretrained(
            str(directory),
            local_files_only=True,
            use_safetensors=True,
            dtype=torch.float32,
            add_pooling_layer=False,  # the mean is ours: whether the file has a pooler is no matter
            output_loading_info=True,
        )
        # the library fills what the file lacks at random, with a mere report: vectors without a meaning
        amiss = sorted(map(str, [*loaded["missing_keys"], *loaded["mismatched_keys"]]))
        if amiss:
            raise RuntimeError(f"moz's weights do not fit its class: {', '.join(amiss)}")
        self._model: Any = model.eval()
        self._weight, self._bias = self._linear(directory / "2_Dense" / "model.safetensors")

    def _linear(self, path: Path) -> tuple[Any, Any]:
        """The linear layer's weight and bias: RuntimeError names the parts that are not as we reckon with."""
        from safetensors.torch import load_file

        parts: dict[str, Any] = load_file(str(path))
        width = self._model.config.hidden_size
        wanted = {"linear.weight": (self.dimensions, width), "linear.bias": (self.dimensions,)}
        found = {key: tuple(part.shape) for key, part in parts.items()}
        amiss = sorted(key for key in wanted.keys() | found.keys() if wanted.get(key) != found.get(key))
        if amiss:
            raise RuntimeError(
                f"moz's linear layer is not of the parts and shapes it needs: {', '.join(amiss)}"
            )
        return parts["linear.weight"].float(), parts["linear.bias"].float()

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        vectors: list[list[float] | None] = [None] * len(texts)
        # asked of the text alone: the prefix is known in any case
        read = self._tokenizer.encode_batch_fast(list(texts), add_special_tokens=False)
        known = [place for place, encoding in enumerate(read) if any(map(self._says, encoding.ids))]
        for stack in batched(known, STACK, strict=False):
            for place, vector in zip(stack, self._reckon([texts[place] for place in stack]), strict=True):
                vectors[place] = vector
        return vectors

    def _says(self, token: int) -> bool:
        """Whether a text is known by this token: not by the unknown one, nor by a lone word mark."""
        return token != self._unknown and bool(self._tokenizer.id_to_token(token).strip(WORD_MARK))

    def _reckon(self, texts: Sequence[str]) -> list[list[float]]:
        torch = self._torch
        read = self._tokenizer.encode_batch_fast([PREFIX + text for text in texts])
        longest = max(len(encoding.ids) for encoding in read)
        fill = [[0] * (longest - len(encoding.ids)) for encoding in read]
        # filled up to one length; the mask leaves out what fills, whichever token it is
        ids = torch.tensor([encoding.ids + zeros for encoding, zeros in zip(read, fill, strict=True)])
        mask = torch.tensor([[1] * (longest - len(zeros)) + zeros for zeros in fill])
        with torch.inference_mode():
            layer = self._model(input_ids=ids, attention_mask=mask).last_hidden_state
            weight = mask.unsqueeze(-1).to(layer.dtype)
            mean = (layer * weight).sum(dim=1) / weight.sum(dim=1)
            made = torch.nn.functional.linear(mean, self._weight, self._bias)
            vectors: list[list[float]] = torch.nn.functional.normalize(made, dim=1).tolist()
        return vectors
