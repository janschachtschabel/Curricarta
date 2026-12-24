"""The concepts export's child process (plan M3b G1): the rows app/exports/concepts_rows.py read, from a file,
written as Turtle (app/exports/concepts_rdf.py) in one of the Kern exporter's children
(app/exports/kern_export.py, ``KernExporter.build``), which reads the answer as the Kern export's: ``ANSWER``,
or the kind of what it raised. A function of its own beside app/exports/kern_child.py's: that module's source
is part of the kept files' version (KERN_EXPORT).
"""

import logging
import os
import pickle
import traceback
from pathlib import Path

from app.core.child import ChildLog, log_peak, stand_alone, write
from app.exports.concepts_rdf import concepts_turtle
from app.exports.kern_child import ANSWER


def run_child(rows: str, told: ChildLog, out: str) -> None:
    """The child: the Turtle of the pickled rows in the file ``rows``, left in ``out``."""
    stand_alone(told, ("rdflib",))
    try:
        # the parent's own file, of its own rows
        data = concepts_turtle(pickle.loads(Path(rows).read_bytes()))  # noqa: S301
        part = Path(out) / (ANSWER + ".part")  # whole or not at all: the parent reads only the renamed file
        part.write_bytes(data)
        os.replace(part, Path(out) / ANSWER)
    except Exception as error:  # MemoryError too
        frames = "".join(traceback.format_tb(error.__traceback__))
        logging.getLogger(__name__).error("the concepts export raised %s\n%s", type(error).__name__, frames)
        write(Path(out) / "crashed.txt", type(error).__name__)
        raise SystemExit(1) from None
    finally:
        log_peak()  # however it ends: the measure of CHILD_MEMORY_LIMIT_MB
