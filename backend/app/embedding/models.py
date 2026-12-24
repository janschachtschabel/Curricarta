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
    "moz": (
        ModelFile(
            f"{_FOLDER}/moz/model.safetensors",
            122852752,
            "9154f9cb3f7fb3bc2354432e1bb5886aa0c0861daf46540c9d205bd2bfd9c9be",
        ),
        ModelFile(
            f"{_FOLDER}/moz/2_Dense/model.safetensors",
            394400,
            "584ec6c09095a3470443b74505a02d97e70932bac540563f087b1f39fe812b5f",
        ),
        ModelFile(
            f"{_FOLDER}/moz/tokenizer.json",
            1848688,
            "56367211e3fcd7c16c32cb869b37929a8f45e89f8437e1688b7f9aee0e2aeade",
        ),
        ModelFile(
            f"{_FOLDER}/moz/config.json",
            755,
            "1cee39461cc29c7f2606be38de356b74a5b7c5148f5190b256eab133e37e5bb6",
        ),
        ModelFile(
            f"{_FOLDER}/moz/tokenizer_config.json",
            320,
            "801fa91e1f70c6eea313d2e6c428caf69cfc93e8294aebff955004583fef3713",
        ),
        ModelFile(
            f"{_FOLDER}/moz/2_Dense/config.json",
            124,
            "96538bdd60645b2027533a781a3300aeef6ca861a3b1b7d87c685200f9149990",
        ),
    ),
}


def model_folder(name: str, directory: Path = MODELS_DIR) -> Path:
    """Where the files of the model ``name`` lie."""
    return directory / _FOLDER / name
