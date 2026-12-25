"""The embedding model (plan M3b D1): what makes a vector of a text (``Embedder``), and which model moz in
EMBEDDING_MODELS stands for (``MOZ``) - its version and dimensions known here without loading it, as the
worker asks which texts are due for that version, and the search for candidates compares only its vectors,
where no model lies and no library is installed.

An embedder's class is named, not imported: the child that embeds imports it (app/embedding/child.py), and
with it the libraries only the converter's image has (``installed``).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Final, Protocol

LIBRARIES: Final = ("tokenizers", "safetensors", "torch", "transformers")  # what it needs


class Embedder(Protocol):
    """A model loaded, made by its class of the folder its files are in."""

    name: str
    version: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float] | None]:
        """A vector of length 1 for each text, in their order; None for one the model knows no part of,
        never the zero vector: its distance to any other is no number, and sorts anywhere."""
        ...


@dataclass(frozen=True)
class EmbedderModel:
    """A model as it is pinned: another ``revision`` of its files, or another ``encoder`` - the version of
    our own code that reckons with them, raised where that code's vectors change -, is another version, and
    every text is due again."""

    name: str  # its vectors' (app/db/embeddings.py)
    revision: str  # the commit of the model's repository its files are of
    encoder: int
    dimensions: int
    source: str  # "module:Class", made of the folder the model's files are in

    @property
    def version(self) -> str:
        return f"{self.revision[:12]}/{self.encoder}"


# Hugging Face Mozilla/moz-embeddings-de-en
MOZ: Final = EmbedderModel("moz", "6fcc011271123ba4db6f3897821702145998799c", 1, 256, "app.embedding.moz:Moz")


def installed() -> bool:
    """Whether this image can embed; the libraries are found, not imported: the child imports them."""
    return all(find_spec(library) is not None for library in LIBRARIES)
