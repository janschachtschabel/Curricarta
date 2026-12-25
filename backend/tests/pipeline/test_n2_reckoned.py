"""What align.choose will ask and cost, before it asks (app/pipeline/n2_reckoned.py; plan M3c C4), and the
watch before its first request. A model stands in (FunctionModel). Every entry is invented."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.alignment_open import any_open, count_open, note_asked, open_cases
from app.db.decompositions import REJECTED
from app.db.snapshot import snapshot
from app.jobs.context import JobContext
from app.llm.budget import count_tokens
from app.pipeline import n2_batches
from app.pipeline.n1_requests import asker_for
from app.pipeline.n2_reckoned import choice_estimate
from app.pipeline.prompts import n2
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.test_authority_search import entry, load, skill
from tests.pipeline.n1_link_support import sync
from tests.pipeline.n1_support import n1_context
from tests.pipeline.n2_support import Chooser, chosen, homonyms, ruled
from tests.pipeline.test_estimate import Reserved, reserved
from tests.pipeline.test_n2_choose import CONFIRMED
from tests.pipeline.test_n2_choose_beside import narrow
from tests.pipeline.test_run import rows, setup
from tests.support import without_settings_variables
from tests.usage.test_admission import an_account

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["reserved", "setup", "sync"]  # the fixtures

BACKEND = Path(__file__).resolve().parents[2]


async def estimated(context: JobContext, account: uuid.UUID, database_url: str) -> dict[str, Any]:
    async with snapshot(database_url) as connection:
        assert context.llm is not None and context.model is not None
        return await choice_estimate(connection, context.settings, context.llm, account, context.model())


async def test_the_reckoned_requests_are_the_ones_asked(
    setup: Any,
    sync: psycopg.Connection,
    tmp_path: Path,
    database_url: str,
    reserved: Reserved,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(n2_batches, "CASES_PER_REQUEST", 2)
    pool, db = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    concepts = await homonyms(db, sync, context, "Folge", "Reihe", "Kette", "Liste")
    # one is settled; a competency's question is apart, as its candidates are of another source
    add_alignment(sync, concepts[3], target_iri="http://www.wikidata.org/entity/Q900000099", **CONFIRMED)
    add_competency(sync, None, concepts[0], pref_label="Folgen bilden", label_key="folgen bilden")
    await load(db, "esco", skill(1, "erfundene Folgen ordnen", description="Erfunden. " * 60))
    await ruled(db, context)
    account = await an_account(db)

    found = await estimated(context, account, database_url)
    assert (await rows(db, "SELECT count(*) FROM llm_usage"), reserved) == ([(0,)], [])
    await chosen(db, context, account)

    assert (found["cases"], found["no_candidate"], found["too_long"]) == (4, 0, 0)
    assert found["requests"] == len(reserved) == 3
    assert found["input_tokens"] == sum(asked for _, asked, _ in reserved)
    assert found["output_tokens"] == sum(cap for _, _, cap in reserved)
    # 60 tokens an entry and 800 a request, weighed at five: of two, one and one
    assert found["charged_expected"] == found["input_tokens"] + 5 * (4 * 60 + 3 * 800)
    assert found["left_needed"] == found["charged_expected"] + found["room"]
    assert (found["tokens_left"], found["job_ends_as"]) == (10**6, None)
    assert found["assumptions"] == {"answer_tokens_per_entry": 60, "reasoning_tokens_per_request": 800}


async def test_the_estimate_counts_the_introductions(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, reserved: Reserved
) -> None:
    pool, db = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    await homonyms(db, sync, context, "Folge")
    account = await an_account(db)
    before = (await estimated(context, account, database_url))["input_tokens"]
    said = "Eine erfundene Reihung, die nacheinander glimmt und danach wieder erlischt."
    await load(
        db, "wikipedia",
        *(entry(f"Q90000000{n}", "Folge", kind="article", description=said) for n in (1, 2)),
    )  # fmt: skip

    found = await estimated(context, account, database_url)
    await chosen(db, context, account)

    assert found["input_tokens"] >= before + 2 * count_tokens(said)
    assert found["input_tokens"] == sum(asked for _, asked, _ in reserved)


async def test_count_estimate_and_job_agree_on_what_is_open(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    labels = (
        "offen", "vorgeschlagen", "verworfen", "bestätigt", "geschlossen", "gefragt", "zusammengeführt",
        "geerbt", "überstimmt", "anderswo",
    )  # fmt: skip
    of = dict(zip(labels, await homonyms(db, sync, context, *labels), strict=True))
    assert context.llm is not None
    asker = asker_for(context.llm, n2.PROMPT_VERSION)
    here, there = (f"http://www.wikidata.org/entity/Q90000009{n}" for n in (1, 2))
    add_alignment(sync, of["vorgeschlagen"], target_iri=here)
    add_alignment(sync, of["verworfen"], target_iri=here, review_status_iri=REJECTED)
    add_alignment(sync, of["bestätigt"], target_iri=here, **CONFIRMED)
    sync.execute("UPDATE alignment_lookup SET outcome = 'none' WHERE source_id = %s", (of["geschlossen"],))
    [asked] = await open_cases(db, "wikidata", asker, [of["gefragt"]])
    await note_asked(db, "wikidata", asker, [asked.source])
    # what a merge brings along counts: an entry confirmed there settles the case, but not where the concept
    # itself rejects that entry, be that the older word
    add_alignment(sync, of["überstimmt"], target_iri=there, review_status_iri=REJECTED)
    for name in ("geerbt", "überstimmt"):
        merged = add_concept(sync, None, f"{name} von")
        add_alignment(sync, merged, target_iri=there, **CONFIRMED)
        merge(sync, merged, of[name], uuid.uuid4())
    merge(sync, of["zusammengeführt"], of["offen"], uuid.uuid4())
    # confirmed in another system
    add_alignment(
        sync, of["anderswo"], system="gnd", target_iri="https://d-nb.info/gnd/900000001", **CONFIRMED
    )
    still_open = {"offen", "vorgeschlagen", "verworfen", "überstimmt", "anderswo"}

    cases = await open_cases(db, "wikidata", asker)
    assert {case.source.label for case in cases} == still_open
    assert (await count_open(db, "wikidata", asker), await any_open(db, "wikidata", asker)) == (5, True)
    account = await an_account(db)
    assert (await estimated(context, account, database_url))["cases"] == 5
    assert (await chosen(db, context, account))[1]["cases"] == 5
    assert (await count_open(db, "wikidata", asker), await any_open(db, "wikidata", asker)) == (0, False)


async def test_the_watch_lets_pass_what_the_estimate_says_is_needed(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    model = Chooser()
    context = n1_context(pool, tmp_path, model, database_url)
    await homonyms(db, sync, context, "Folge")
    needed = (await estimated(context, await an_account(db), database_url))["left_needed"]

    ended, _ = await chosen(db, context, await an_account(db, needed - 1))
    assert (ended, model.asked) == ("run_over_budget", [])

    assert (await chosen(db, context, await an_account(db, needed)))[0] == "done"


async def test_a_window_too_small_for_any_case_is_named_until_the_model_has_answered(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    long, _ = await homonyms(db, sync, context, "Folge", "Reihe")
    sync.execute("UPDATE concept SET definition = %s WHERE id = %s", ("lang " * 800, long))
    account = await an_account(db)

    async def ends_as(room: int) -> tuple[int, str | None, str]:
        """How many requests the estimate counts and how it says the job ends, and how that then ends."""
        small = narrow(context, room)
        said = await estimated(small, account, database_url)
        return said["requests"], said["job_ends_as"], (await chosen(db, small, account))[0]

    assert await ends_as(0) == (0, "prefix_too_long", "prefix_too_long")
    assert await ends_as(700) == (1, None, "done")  # the other has room
    assert await ends_as(700) == (0, None, "done")  # which was answered: the window is not too small


async def test_the_command_prints_the_estimate_without_the_model_s_key(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    await homonyms(db, sync, n1_context(pool, tmp_path, Chooser(), database_url), "Folge")
    account = await an_account(db)
    with without_settings_variables():
        environment = {**os.environ, "DATABASE_URL": database_url, "OPENAI_MODEL": "gpt-6-luna"}

    def ran(*arguments: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # noqa: S603 - the interpreter running the tests, the tests' own arguments
            [sys.executable, "-m", "app.pipeline.n2_reckoned", *arguments],
            cwd=BACKEND,
            env=environment,
            capture_output=True,
            timeout=120,
            check=False,
        )

    done = ran(str(account))

    assert done.returncode == 0, done.stderr
    printed = json.loads(done.stdout)
    assert (printed["account_id"], printed["cases"], printed["requests"]) == (str(account), 1, 1)
    assert printed["job_ends_as"] == "interpretation_locked"  # the switch is off in this environment
    assert (ran(str(uuid.uuid4())).returncode, ran("nobody").returncode, ran().returncode) == (1, 2, 2)
