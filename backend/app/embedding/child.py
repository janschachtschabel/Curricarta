"""Texts embedded in a child process (plan M3b D1): a model's libraries, its memory and minutes of reckoning
would stand in the worker's event loop, and its lease with them. The child is one of app/core/child.py's: a
cancel, the deadline or a lost lease ends it at once. It loads the model anew each time - a round of up to
1,000 texts (app/embedding/job.py) outweighs that - and leaves the vectors as a file, as the texts reach it:
as an argument of the spawn they would fill the pipe the child drains only once it has started.

A child that breaks, dies or takes too long is ``EmbeddingFailed``, by the kind of its error alone: no word of
the texts reaches a log or a message. So is an answer that has not a vector of length 1 for each text or None:
the database would refuse it with all that is stored beside it, and say less.
"""

import asyncio
import importlib
import json
import logging
import math
import shutil
import tempfile
import traceback
from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from app.conversion.models import MODELS_DIR
from app.core.child import ChildLog, log_peak, run_in_child, said_out_of_memory, stand_alone, write
from app.embedding.base import EMBEDDERS, Embedder, EmbedderModel
from app.embedding.models import model_folder

if TYPE_CHECKING:
    from app.core.settings import Settings  # the child reads none

# A hanging child would hold its job for good, the lease renewed beside it. Far above what a
# round takes: 1,000 texts past moz's 256 tokens took 296 s on two cores, of usual length 68 s (2026-12-24)
DEADLINE_S = 1800.0
LENGTH_TOLERANCE = 0.01  # a sum of rounded numbers is off by far less
_LIBRARIES = ("numpy", "safetensors", "tokenizers", "torch", "transformers", "huggingface_hub")


class EmbeddingFailed(RuntimeError):
    """The texts got no vectors: another attempt may give them some."""


async def embed_in_child(
    settings: "Settings", name: str, texts: Sequence[str], *, models: Mapping[str, EmbedderModel] = EMBEDDERS
) -> list[list[float] | None]:
    """The vectors of ``texts`` by the model ``name``, in their order; None for a text it knows nothing of.
    ``models`` stands in for the pinned models in tests."""
    told = ChildLog.of(settings)
    model = models[name]
    # one mkdir, made here: in a thread, a cancel meanwhile would leave the folder behind
    folder = Path(tempfile.mkdtemp(prefix="embed-texts-"))
    try:
        handed = folder / "texts.json"
        await asyncio.to_thread(_hand_over, handed, texts)
        async with asyncio.timeout(DEADLINE_S):
            return await run_in_child(
                _run,
                (model.source, str(model_folder(name, MODELS_DIR)), str(handed), told),
                prefix="embed-",
                read=partial(_outcome, told, len(texts), model.dimensions),
            )
    except TimeoutError:
        raise EmbeddingFailed(f"the embedding took longer than {DEADLINE_S:g} s") from None
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _hand_over(path: Path, texts: Sequence[str]) -> None:
    path.write_text(json.dumps(list(texts)), encoding="utf-8")


def _outcome(
    told: ChildLog, texts: int, dimensions: int, exit_code: int | None, out: Path
) -> list[list[float] | None]:
    if (out / "vectors.json").exists():
        vectors: list[list[float] | None] = json.loads((out / "vectors.json").read_text(encoding="utf-8"))
        _check(vectors, texts, dimensions)
        return vectors
    if (out / "crashed.txt").exists():
        error = (out / "crashed.txt").read_text(encoding="utf-8")
        if error == "MemoryError":
            said_out_of_memory(told)
        raise EmbeddingFailed(f"the embedding raised {error} in its process")
    raise EmbeddingFailed(f"the embedding's process ended without an answer (exit code {exit_code})")


def _check(vectors: Sequence[Sequence[float] | None], texts: int, dimensions: int) -> None:
    """EmbeddingFailed, by its place alone, where a vector is not what an ``Embedder`` promises: one of no
    length or of no number is no direction to compare, nor is one so short that halfvec keeps zeros of it."""
    if len(vectors) != texts:
        raise EmbeddingFailed(f"the model gave {len(vectors)} vectors for {texts} texts")
    for place, vector in enumerate(vectors, 1):
        if vector is None:
            continue
        if len(vector) != dimensions:
            raise EmbeddingFailed(f"vector {place} of {texts} has {len(vector)} dimensions, not {dimensions}")
        if not abs(math.hypot(*vector) - 1) <= LENGTH_TOLERANCE:  # false for a NaN and an infinity too
            raise EmbeddingFailed(f"vector {place} of {texts} is not of length 1")


def _run(source: str, directory: str, texts: str, told: ChildLog, out: str) -> None:
    """The child: the model's class imported and made of its folder, the vectors left in ``out``."""
    stand_alone(told, _LIBRARIES)
    try:
        module, _, cls = source.partition(":")
        embedder: Embedder = getattr(importlib.import_module(module), cls)(Path(directory))
        vectors = embedder.embed(json.loads(Path(texts).read_text(encoding="utf-8")))
        write(Path(out) / "vectors.json", json.dumps(vectors))
    except Exception as error:
        # its kind and where it was raised; not its message, which may quote a text
        frames = "".join(traceback.format_tb(error.__traceback__))
        logging.getLogger(__name__).error("the embedding raised %s\n%s", type(error).__name__, frames)
        write(Path(out) / "crashed.txt", type(error).__name__)
        raise SystemExit(1) from None
    finally:
        log_peak()
