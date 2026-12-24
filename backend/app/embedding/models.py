"""The files of the embedding model (plan M3b D2), each by its size and SHA-256 at the revision ``MOZ`` pins
(app/embedding/base.py). They lie in MODELS_DIR beside Docling's, in a folder of the model, fetched once by
``python -m app.embedding.fetch_models`` or copied there by hand: what counts is that they are as listed.

Unlike Docling's, whose sizes are checked at a conversion's start, their hashes are compared where a worker
that embeds starts (app/jobs/handlers.py): a file of another revision may have the same size, and its vectors
would be kept as this version's.
"""

from pathlib import Path
from typing import Final

from app.conversion.models import ModelFile

_FOLDER = "embedding/moz"

EMBEDDING_FILES: Final = (
    ModelFile(
        f"{_FOLDER}/model.safetensors",
        122852752,
        "9154f9cb3f7fb3bc2354432e1bb5886aa0c0861daf46540c9d205bd2bfd9c9be",
    ),
    ModelFile(
        f"{_FOLDER}/2_Dense/model.safetensors",
        394400,
        "584ec6c09095a3470443b74505a02d97e70932bac540563f087b1f39fe812b5f",
    ),
    ModelFile(
        f"{_FOLDER}/tokenizer.json",
        1848688,
        "56367211e3fcd7c16c32cb869b37929a8f45e89f8437e1688b7f9aee0e2aeade",
    ),
    ModelFile(
        f"{_FOLDER}/config.json",
        755,
        "1cee39461cc29c7f2606be38de356b74a5b7c5148f5190b256eab133e37e5bb6",
    ),
    ModelFile(
        f"{_FOLDER}/tokenizer_config.json",
        320,
        "801fa91e1f70c6eea313d2e6c428caf69cfc93e8294aebff955004583fef3713",
    ),
    ModelFile(
        f"{_FOLDER}/2_Dense/config.json",
        124,
        "96538bdd60645b2027533a781a3300aeef6ca861a3b1b7d87c685200f9149990",
    ),
)


def model_folder(directory: Path) -> Path:
    """Where the model's files lie in ``directory``, the folder of all models."""
    return directory / _FOLDER
