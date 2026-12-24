"""The files of the embedding models (plan M3b D2), each by its size and SHA-256 at the revision ``EMBEDDERS``
pins (app/embedding/base.py). They lie in MODELS_DIR beside Docling's, a folder a model, fetched once by
``python -m app.embedding.fetch_models`` or copied there by hand: what counts is that they are as listed.

Unlike Docling's, whose sizes are checked at a conversion's start, their hashes are compared where a worker
that embeds starts (app/jobs/handlers.py): a file of another revision may have the same size, and its vectors
would be kept as this version's.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Final

from app.conversion.models import MODELS_DIR, ModelFile
from app.embedding.base import EmbedderName

_FOLDER = "embedding"

EMBEDDING_FILES: Final[Mapping[EmbedderName, tuple[ModelFile, ...]]] = {
    "m2v": (
        ModelFile(
            f"{_FOLDER}/m2v/model.safetensors",
            80344408,
            "19eb265035b7d5a771aa39181947315b1ba67232050a885a130b9c04fc4e4bee",
        ),
        ModelFile(
            f"{_FOLDER}/m2v/tokenizer.json",
            15234473,
            "aed6898868c666a674372b1f2e684621e9b22a2893346427e745b413a18a0cfe",
        ),
        ModelFile(
            f"{_FOLDER}/m2v/config.json",
            337,
            "80f23f38f5d90260494a4a2f74a463fe652765e43de1c7ccd215c3a433025092",
        ),
    ),
    "e5": (
        ModelFile(
            f"{_FOLDER}/e5/model.safetensors",
            470641600,
            "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
        ),
        ModelFile(
            f"{_FOLDER}/e5/tokenizer.json",
            17082730,
            "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
        ),
        ModelFile(
            f"{_FOLDER}/e5/config.json",
            655,
            "69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
        ),
        ModelFile(
            f"{_FOLDER}/e5/tokenizer_config.json",
            443,
            "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
        ),
        ModelFile(
            f"{_FOLDER}/e5/special_tokens_map.json",
            167,
            "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
        ),
    ),
}


def model_folder(name: str, directory: Path = MODELS_DIR) -> Path:
    """Where the files of the model ``name`` lie."""
    return directory / _FOLDER / name
