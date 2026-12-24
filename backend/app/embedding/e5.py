"""e5 (plan M3b V7, D2): intfloat/multilingual-e5-small, by torch and transformers. A text's vector is the
normalized mean of the model's last layer over its tokens. The model tells queries from passages by a word in
front; texts and concepts are each other's likes here, so both sides are ``query: ``.

A change that gives other vectors raises ``encoder`` in ``EMBEDDERS`` (app/embedding/base.py).
"""

from collections.abc import Sequence
from itertools import batched
from pathlib import Path
from typing import Any, Final

from app.embedding.base import EMBEDDERS
from app.embedding.tokens import LONGEST, Tokens

PREFIX: Final = "query: "
STACK: Final = 32  # the texts that go through the model together


class E5:
    name = "e5"
    version = EMBEDDERS["e5"].version
    dimensions = EMBEDDERS["e5"].dimensions

    def __init__(self, directory: Path) -> None:
        import torch  # in the converter's image alone, as transformers
        from transformers import AutoModel
        from transformers.utils import logging as said

        # neither its progress bar nor its report of the load in the service's log: what counts is asked below
        said.disable_progress_bar()
        said.set_verbosity_error()
        self._torch: Any = torch
        self._tokens = Tokens(directory / "tokenizer.json")
        self._tokens.tokenizer.enable_truncation(LONGEST)  # with <s>, the prefix and </s>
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
            raise RuntimeError(f"e5's weights do not fit its class: {', '.join(amiss)}")
        self._model: Any = model.eval()

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        vectors: list[list[float] | None] = [None] * len(texts)
        # asked of the text alone: the prefix is known in any case
        known = [place for place, tokens in enumerate(self._tokens.known(texts)) if tokens]
        for stack in batched(known, STACK, strict=False):
            for place, vector in zip(stack, self._reckon([texts[place] for place in stack]), strict=True):
                vectors[place] = vector
        return vectors

    def _reckon(self, texts: Sequence[str]) -> list[list[float]]:
        torch = self._torch
        read = self._tokens.tokenizer.encode_batch_fast([PREFIX + text for text in texts])
        longest = max(len(encoding.ids) for encoding in read)
        fill = [[0] * (longest - len(encoding.ids)) for encoding in read]
        # filled up to one length; the mask leaves out what fills, whichever token it is
        ids = torch.tensor([encoding.ids + zeros for encoding, zeros in zip(read, fill, strict=True)])
        mask = torch.tensor([[1] * (longest - len(zeros)) + zeros for zeros in fill])
        with torch.inference_mode():
            layer = self._model(input_ids=ids, attention_mask=mask).last_hidden_state
            weight = mask.unsqueeze(-1).to(layer.dtype)
            mean = (layer * weight).sum(dim=1) / weight.sum(dim=1)
            vectors: list[list[float]] = torch.nn.functional.normalize(mean, dim=1).tolist()
        return vectors
