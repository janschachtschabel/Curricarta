"""README, "Einleitungen der Wikipedia": the commands an operator copies from there, run as they stand (plan
M3d B5). For Compose a stand-in is called that notes the call; what the commands do is run beside it, against
the tests' database. Every record is invented."""

import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import httpx2
import psycopg
import pytest

from app.authority.files import DUMPS
from tests.authority.test_load import Ended, articles, command, db, names, outcomes, subjects
from tests.deploy.files import COMPOSE, HELM, ROOT

__all__ = ["Ended", "command", "db"]  # the fixtures

README = (ROOT / "README.md").read_text(encoding="utf-8")
SECTION = (
    README.split("\n#### Einleitungen der Wikipedia\n", 1)[-1].split("\n#### ", 1)[0].split("\n### ", 1)[0]
)
BLOCKS: list[str] = re.findall(r"```bash\n(.*?)```", SECTION, re.DOTALL)
MOUNT = "/authority"


def block(word: str) -> str:
    [found] = [each for each in BLOCKS if word in each]
    return found


def calls(text: str) -> list[list[str]]:
    """The words behind ``docker compose -f … --profile authority run --rm -T`` of each such line."""
    lines = [line.strip() for line in text.splitlines() if "--profile authority run" in line]
    return [shlex.split(line.split("run --rm -T ", 1)[1]) for line in lines]


def bash() -> str:
    """Git's on Windows, where the one on the path may be another system's."""
    git = shutil.which("git")
    beside = Path(git).parents[1] / "bin" / "bash.exe" if git and sys.platform == "win32" else None
    found = str(beside) if beside is not None and beside.exists() else shutil.which("bash")
    if found is None or (sys.platform == "win32" and beside is None):
        pytest.skip("no bash")
    return found


@pytest.mark.parametrize(
    ("codes", "asked", "kept"),
    [([0], 1, True), ([1, 1, 0], 3, True), ([3], 1, False), ([2], 1, False), ([1] * 9, 5, False)],
    ids=["whole", "again", "no use", "amiss", "limited"],
)
def test_the_loop_goes_on_after_code_1_alone_and_keeps_a_whole_list_alone(
    codes: list[int], asked: int, kept: bool, tmp_path: Path
) -> None:
    script = f"""
        codes=({" ".join(map(str, codes))}); at=0
        docker() {{
            echo "$*" >> calls.txt
            local code=${{codes[$at]}}; at=$((at + 1))
            [ "$code" -eq 0 ] && echo '{{"wikipedia": 1}}'
            return "$code"
        }}
        sleep() {{ :; }}
        {block("app.authority.intros")}
    """
    ended = subprocess.run(  # noqa: S603 - the README's own words, with a stand-in for docker
        [bash(), "-c", script],
        cwd=tmp_path,
        capture_output=True,
        timeout=60,
        env={"PATH": os.environ["PATH"]},
    )

    said = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    assert len(said) == asked, ended.stderr
    [word] = {each.split(f"app.authority.intros {MOUNT} ")[1] for each in said}
    assert re.fullmatch(r"[0-9]{8}", word)
    lists = [path.name for path in tmp_path.glob("*.json")]
    assert lists == ([f"wikipedia-{word}.json"] if kept else [])


def test_the_commands_are_those_of_the_services() -> None:
    named = [call for text in BLOCKS for call in calls(text)]
    services = [next(word for word in call if word in COMPOSE["services"]) for call in named]

    assert {"authority-intros", "authority-load"} <= set(services)
    [intros] = [call for call in calls(block("app.authority.intros"))]
    assert intros[1:5] == COMPOSE["services"]["authority-intros"]["command"]
    [load] = calls(block("--pins"))
    # the list beside the volume, read only, and the one source named: the others are not touched
    assert load[-3:] == ["wikipedia", "--pins", "/pins.json"]
    assert any(word.endswith(":/pins.json:ro") for word in load)


def test_the_short_way_comes_first_and_needs_no_list() -> None:
    fetched, loaded = calls(BLOCKS[0])

    for call, name in ((fetched, "authority-fetch"), (loaded, "authority-load")):
        assert call == [name, *COMPOSE["services"][name]["command"], "wikipedia"]
    assert SECTION.index("app.authority.fetch") < SECTION.index("app.authority.intros")


def test_the_documents_name_the_hosts_the_files_come_from() -> None:
    # their names are a firewall's rules: the one of the address, and the suffix of those it redirects to
    [first] = {httpx2.URL(each.url or "").host for each in DUMPS["wikipedia"].files}
    handed_over = (ROOT / "docs/uebergabe/anforderungen.md").read_text(encoding="utf-8")
    [row] = [line for line in handed_over.splitlines() if line.startswith("| Einleitungen der Wikipedia?")]

    for text in (SECTION, row, " ".join(HELM["networkPolicy"]["egress"]["authorityLoad"])):
        assert first in text and "us.aws.cdn.hf.co" in text and "us.gcp.cdn.hf.co" in text
    for text in (SECTION, row):
        assert "ohne Konto" in text and "505 MB" in text


def test_the_dataset_is_named_with_its_licence() -> None:
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())
    dataset = "https://huggingface.co/datasets/JanSchachtschabel/wikipedia-de-einleitungen"

    assert dataset in notice and dataset in SECTION
    assert "CC BY-SA 4.0" in SECTION


def test_the_list_is_read_out_of_a_job_s_log(tmp_path: Path) -> None:
    # a cluster's log has the list and the lines told beside it, in one
    [line] = [line for line in SECTION.splitlines() if "kubectl logs" in line and "sed" in line]
    [cut] = re.findall(r"sed -n '([^']+)'", line)
    listed = '{\n  "wikipedia": {\n    "files": [\n      {\n        "size": 1\n      }\n    ]\n  }\n}\n'
    log = "INFO part 00000: 5 bytes\n" + listed + "INFO the end\n"

    ended = subprocess.run(  # noqa: S603 - as above
        [bash(), "-c", f"sed -n '{cut}'"], input=log.encode(), capture_output=True, timeout=60, check=True
    )

    assert ended.stdout.decode().replace("\r", "") == listed
    assert HELM["authorityIntros"]["command"][2] == "app.authority.intros"


def test_every_text_that_names_the_licence_says_what_was_changed() -> None:
    told = "gekürzt; Reste von Vorlagen und leere Klammern sind entfernt"
    handed_over = (ROOT / "docs/uebergabe/anforderungen.md").read_text(encoding="utf-8")
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())

    assert told in " ".join(SECTION.split()) and told in handed_over
    assert "shortened, with remains of templates and empty brackets taken out" in notice


def test_a_new_shell_does_not_pack_the_whole_folder() -> None:
    # step 4 may come days after step 2: the day is set in the same block, and what was packed is read again
    packed = block("tar -c")
    assert packed.startswith("day=") and packed.rstrip().endswith('tar -tf "wikipedia-$day.tar"')


@pytest.mark.parametrize("asked", ["", "rm"], ids=["shown", "deleted"])
def test_the_extracts_older_than_the_one_loaded_are_shown_and_then_deleted(
    asked: str, tmp_path: Path
) -> None:
    folder = tmp_path / "wikipedia"
    for name in ("20261101", "20261220", "20261221", "20261110.new", "notes"):
        (folder / name).mkdir(parents=True)
        (folder / name / "part").write_text("x", encoding="utf-8")
    [call] = calls(block("rm -r"))
    [script] = [word for word in call if "rm -r" in word]
    assert call[:3] == ["authority-intros", "sh", "-c"] and call[-1] == "$day"
    script = script.replace(MOUNT, tmp_path.as_posix())

    def ended(day: str) -> str:
        said = subprocess.run(  # noqa: S603 - as above
            [bash(), "-c", script, day, *([asked] if asked else [])], capture_output=True, timeout=60
        )
        return said.stdout.decode()

    # without a day nothing is older
    assert ended("") == ""
    assert ended("20261220").split()[1::2] == ["20261101"]
    left = {path.name for path in folder.iterdir()}
    kept = {"20261220", "20261221", "20261110.new", "notes"}
    assert left == (kept if asked else kept | {"20261101"})


@pytest.mark.pg
def test_the_day_before_which_extracts_are_deleted_is_the_one_loaded(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    text = block("rm -r")
    [query] = re.findall(r'^day=\$\(.* psql .*-At -c "([^"]+)"\)$', text, re.MULTILINE)
    assert len(re.findall(r"^day=", text, re.MULTILINE)) == 1

    # none loaded: no day, and nothing is older than that
    assert db.execute(query).fetchall() == []
    dumps = articles(tmp_path, "Glimmer")
    assert command(dumps, "wikipedia").code == 0
    assert db.execute(query).fetchall() == [(f"{dumps['wikipedia'].released_on:%Y%m%d}",)]


@pytest.mark.pg
def test_the_introductions_are_taken_off_again_and_nothing_else(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    dumps = subjects(tmp_path, "Folge") | articles(tmp_path, "Glimmer", "Schimmer")
    assert command(dumps).code == 0
    assert set(outcomes(db)) == {"gnd", "wikipedia"}
    [statements] = re.findall(r'-c "([^"]+)"', block("DELETE FROM authority_source"))

    db.execute(statements)

    assert (names(db), set(outcomes(db))) == (["Erfundenort", "Folge"], {"gnd"})
    assert db.execute("SELECT count(*) FROM authority_entry WHERE kind = 'article'").fetchone() == (0,)
    assert db.execute("SELECT DISTINCT source FROM authority_release").fetchall() == [("gnd",)]
    # and may come again
    assert command(dumps, "wikipedia").code == 0
    assert set(outcomes(db)) == {"gnd", "wikipedia"}
