"""``python -m app.embedding.fetch_models <folder> [m2v] [moz]``: the embedding models' files
(app/embedding/models.py) fetched into ``<folder>`` - MODELS_DIR's volume, beside Docling's - and checked
against their list, by size and SHA-256; every model where none is named. Once, by the operator, in the
converter's image (it carries huggingface_hub), with HF_HUB_OFFLINE=0: the image keeps the library offline.

It asks Hugging Face for a model only where one of its files is not as listed: run again, or after the files
were copied into the folder by hand, it checks, offline. A file not as listed after the fetch is removed,
and a download that fails keeps no other model from its own. Exit code 0 when every file is as listed, 1
when one is not (each named on stderr and gone), 2 for a call amiss.
"""

import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

from app.conversion.models import ModelFile, differing
from app.core.logging import configure_logging
from app.embedding.base import EMBEDDERS, EmbedderName
from app.embedding.models import EMBEDDING_FILES, model_folder

log = logging.getLogger("app.embedding.fetch_models")  # also when run as __main__

REPOSITORIES: Final[Mapping[EmbedderName, str]] = {
    "m2v": "JanSchachtschabel/m2v-gte-256-int8-edu",
    "moz": "Mozilla/moz-embeddings-de-en",
}


def download(name: EmbedderName, folder: Path) -> None:
    """The listed files of the model ``name`` at its pinned revision, from Hugging Face into ``folder``."""
    from huggingface_hub import snapshot_download  # in the converter's image alone

    # by their paths in the repository, folders with them, which are the same in ours
    listed = [Path(file.path).relative_to(model_folder(name, Path())) for file in EMBEDDING_FILES[name]]
    snapshot_download(
        REPOSITORIES[name],
        revision=EMBEDDERS[name].revision,
        local_dir=folder,
        allow_patterns=[path.as_posix() for path in listed],
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    download: Callable[[EmbedderName, Path], None] = download,
    files: Mapping[EmbedderName, Sequence[ModelFile]] = EMBEDDING_FILES,
) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if not args or set(args[1:]) - set(files):
        log.error("usage: python -m app.embedding.fetch_models <folder> [m2v] [moz]")
        return 2
    directory = Path(args[0])
    wrong: list[str] = []
    for name, listed in files.items():
        if args[1:] and name not in args[1:]:
            continue
        amiss = differing(directory, listed)
        if amiss:
            try:
                download(name, model_folder(name, directory))
            except Exception as error:  # the net down, or HF_HUB_OFFLINE left on: the next model is tried too
                log.error("%s: the download raised %s", name, type(error).__name__)
            amiss = differing(directory, listed)
        if not amiss:
            log.info("%s: %d model files in %s, each as listed", name, len(listed), directory)
        wrong += amiss
    for path in wrong:
        log.error("%s is not as its list has it: absent, of another size, or other bytes", path)
        if (directory / path).is_file():
            (directory / path).unlink()
    return 1 if wrong else 0


if __name__ == "__main__":
    # the HTTP client quiet: the addresses it is sent on to are signed
    configure_logging("INFO", "text", stream=sys.stderr)
    sys.exit(main())
