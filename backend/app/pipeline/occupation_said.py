"""Which occupation each specification names (plan M3c F1; app/domain/occupation.py, ``first_named``). The
forms of the directory's names are made once for all of them, and where the names are many, in a child process
(app/core/child.py): that takes seconds, in which the event loop would stand still. The caller holds no
database connection meanwhile."""

import asyncio
import json
import logging
import shutil
import tempfile
import traceback
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from app.core.child import ChildLog, log_peak, run_in_child, said_out_of_memory, stand_alone, write
from app.domain.occupation import Named, OccupationName, Open, first_named, index_of

if TYPE_CHECKING:
    from app.core.settings import Settings  # the child reads none

FEW_NAMES: Final = 100  # some ms: less than the start of a child takes by far
FEW_TEXTS: Final = 20
DEADLINE_S: Final = 300.0  # 28,000 names, more than the directory has, take a few seconds

type Said = Named | Open | None


class ComparisonFailed(RuntimeError):
    """The texts were not compared: another attempt may do it."""


async def occupations_said(
    settings: "Settings", texts: Sequence[Sequence[str]], names: Sequence[OccupationName]
) -> list[Said]:
    """What the first of each specification's ``texts`` that names one of ``names`` names, in their order."""
    if not names:
        return [None] * len(texts)
    if len(names) <= FEW_NAMES and len(texts) <= FEW_TEXTS:
        return _compared(texts, names)
    told = ChildLog.of(settings)
    # one mkdir, made here: in a thread, a cancel meanwhile would leave the folder behind
    folder = Path(tempfile.mkdtemp(prefix="occupation-texts-"))
    try:
        handed = folder / "asked.json"
        await asyncio.to_thread(_hand_over, handed, texts, names)
        async with asyncio.timeout(DEADLINE_S):
            return await run_in_child(
                _run, (str(handed), told), prefix="occupation-", read=partial(_outcome, told)
            )
    except TimeoutError:
        raise ComparisonFailed(f"the comparison took longer than {DEADLINE_S:g} s") from None
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _compared(texts: Sequence[Sequence[str]], names: Sequence[OccupationName]) -> list[Said]:
    index = index_of(names)
    return [first_named(some, index) for some in texts]


def _hand_over(path: Path, texts: Sequence[Sequence[str]], names: Sequence[OccupationName]) -> None:
    asked = {"texts": [list(some) for some in texts], "names": [[each.code, each.name] for each in names]}
    path.write_text(json.dumps(asked), encoding="utf-8")


def _run(asked: str, told: ChildLog, out: str) -> None:
    """The child: what the texts name, left in ``out``."""
    stand_alone(told, ())
    try:
        given = json.loads(Path(asked).read_text(encoding="utf-8"))
        said = _compared(given["texts"], [OccupationName(*name) for name in given["names"]])
        write(Path(out) / "said.json", json.dumps([_written(each) for each in said]))
    except Exception as error:
        # its kind and where it was raised; not its message, which may quote a text
        frames = "".join(traceback.format_tb(error.__traceback__))
        logging.getLogger(__name__).error("the comparison raised %s\n%s", type(error).__name__, frames)
        write(Path(out) / "crashed.txt", type(error).__name__)
        raise SystemExit(1) from None
    finally:
        log_peak()


def _written(said: Said) -> dict[str, Any] | None:
    if said is None:
        return None
    if isinstance(said, Named):
        return {"mention": said.mention, "names": [[said.name.code, said.name.name]]}
    return {"names": [[each.code, each.name] for each in said.names]}


def _read(said: dict[str, Any] | None) -> Said:
    if said is None:
        return None
    names = tuple(OccupationName(*name) for name in said["names"])
    return Named(names[0], said["mention"]) if "mention" in said else Open(names)


def _outcome(told: ChildLog, exit_code: int | None, out: Path) -> list[Said]:
    if (out / "said.json").exists():
        return [_read(each) for each in json.loads((out / "said.json").read_text(encoding="utf-8"))]
    if (out / "crashed.txt").exists():
        error = (out / "crashed.txt").read_text(encoding="utf-8")
        if error == "MemoryError":
            said_out_of_memory(told)
        raise ComparisonFailed(f"the comparison raised {error} in its process")
    raise ComparisonFailed(f"the comparison's process ended without an answer (exit code {exit_code})")
