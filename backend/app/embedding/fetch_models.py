"""``python -m app.embedding.fetch_models <folder>``: the embedding model's files (app/embedding/models.py)
fetched into ``<folder>`` - MODELS_DIR's volume, beside Docling's - and checked against their list, by size
and SHA-256. Once, by the operator, in the converter's image (it carries huggingface_hub), with
HF_HUB_OFFLINE=0: the image keeps the library offline.

It asks Hugging Face only where a file is not as listed: run again, or after the files were copied into the
folder by hand, it checks, offline. A file not as listed after the fetch is removed. Exit code 0 when every
file is as listed, 1 when one is not (each named on stderr and gone), 2 for a call amiss.
"""

import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from app.conversion.models import ModelFile, differing
from app.core.logging import configure_logging
from app.embedding.base import MOZ
from app.embedding.models import EMBEDDING_FILES, model_folder

log = logging.getLogger("app.embedding.fetch_models")  # also when run as __main__

REPOSITORY: Final = "Mozilla/moz-embeddings-de-en"


def download(folder: Path) -> None:
    """The model's listed files at its pinned revision, from Hugging Face into ``folder``."""
    from huggingface_hub import snapshot_download  # in the converter's image alone

    # by their paths in the repository, folders with them, which are the same in ours
    listed = [Path(file.path).relative_to(model_folder(Path())) for file in EMBEDDING_FILES]
    snapshot_download(
        REPOSITORY,
        revision=MOZ.revision,
        local_dir=folder,
        allow_patterns=[path.as_posix() for path in listed],
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    download: Callable[[Path], None] = download,
    files: Sequence[ModelFile] = EMBEDDING_FILES,
) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 1:
        log.error("usage: python -m app.embedding.fetch_models <folder>")
        return 2
    directory = Path(args[0])
    wrong = differing(directory, files)
    if wrong:
        try:
            download(model_folder(directory))
        except Exception as error:  # the net down, or HF_HUB_OFFLINE left on: what it left is looked at too
            log.error("the download raised %s", type(error).__name__)
        wrong = differing(directory, files)
    if not wrong:
        log.info("%d model files in %s, each as listed", len(files), directory)
    for path in wrong:
        log.error("%s is not as its list has it: absent, of another size, or other bytes", path)
        if (directory / path).is_file():
            (directory / path).unlink()
    return 1 if wrong else 0


if __name__ == "__main__":
    # the HTTP client quiet: the addresses it is sent on to are signed
    configure_logging("INFO", "text", stream=sys.stderr)
    sys.exit(main())
