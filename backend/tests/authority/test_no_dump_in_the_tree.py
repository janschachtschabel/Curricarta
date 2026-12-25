"""The dumps of authority data are third parties' and stay out of the repository and the images (plan M3c B1):
the folder they go to in a development tree is ignored by git and by the image build, and no dump lies among
the files git holds."""

import subprocess
from collections.abc import Mapping
from datetime import date
from pathlib import Path, PurePosixPath

from app.authority.files import DUMPS, Dump, DumpFile
from app.db.authority import Source

ROOT = Path(__file__).resolve().parents[3]
FOLDER = "data/authority"
PACKED = (".sql.gz", ".ttl.gz", ".json.bz2", ".jsonl.gz")


def _rules(name: str) -> list[str]:
    return [line.strip() for line in (ROOT / name).read_text(encoding="utf-8").splitlines()]


def _dumps_among(paths: list[str], dumps: Mapping[Source, Dump]) -> list[str]:
    """The paths that end as a packed dump does, have the name of a pinned file or lie in the dumps' folder,
    in whatever case."""
    pinned = {PurePosixPath(file.path).name.lower() for dump in dumps.values() for file in dump.files}
    return [
        path
        for path in paths
        if path.lower().endswith(PACKED)
        or path.lower().startswith(f"{FOLDER}/")
        or PurePosixPath(path).name.lower() in pinned
    ]


def test_a_dump_is_known_by_its_ending_its_pinned_name_or_its_folder() -> None:
    skills = DumpFile("esco/skills.csv", 1, "0" * 64, None)
    dumps: dict[Source, Dump] = {"esco": Dump("esco", "1", date(2026, 1, 2), (skills,))}
    paths = [
        "a/page.sql.gz",
        "b/GND.TTL.GZ",
        "c/part-00000.jsonl.gz",
        "c/d.json.bz2",
        "docs/Skills.csv",
        "docs/other.csv",
        "ontology/kern.ttl",
    ]
    unpacked = ["data/authority/dewiki-page.sql", "Data/authority/esco/other.csv"]

    assert _dumps_among([*paths, *unpacked, "data/other.csv"], dumps) == [
        "a/page.sql.gz", "b/GND.TTL.GZ", "c/part-00000.jsonl.gz", "c/d.json.bz2", "docs/Skills.csv", *unpacked
    ]  # fmt: skip


def test_no_dump_lies_in_the_tree() -> None:
    # what git holds, and what the next `git add` would take
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    paths = [path for path in listed.stdout.decode("utf-8").split("\0") if path]

    assert "README.md" in paths
    assert _dumps_among(paths, DUMPS) == []


def test_the_folder_of_the_dumps_is_ignored_by_git() -> None:
    ignored = subprocess.run(  # noqa: S603 - git of this machine, a path of the repository
        ["git", "check-ignore", "-q", f"{FOLDER}/esco/skills.csv"],  # noqa: S607
        cwd=ROOT,
        check=False,
    )

    assert ignored.returncode == 0
    assert [rule for rule in _rules(".gitignore") if rule.startswith("!/data")] == ["!/data/seed/"]


def test_the_folder_of_the_dumps_stays_out_of_the_images() -> None:
    rules = _rules(".dockerignore")

    assert "data" in rules
    assert [rule for rule in rules if rule.startswith("!data")] == ["!data/seed"]
