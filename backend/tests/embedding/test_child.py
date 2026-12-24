"""Texts embedded in a child process (app/embedding/child.py, plan M3b D1): the vectors come back in the
texts' order, a child that breaks or dies is an error of the call by its kind alone, and whatever ends the
waiting ends the child."""

import asyncio
import logging
import math
import tempfile
from importlib.util import find_spec
from pathlib import Path

import pytest

from app.conversion.models import MODELS_DIR
from app.core.settings_work import EMBEDDING_MODELS
from app.embedding import base, child
from app.embedding.base import EMBEDDERS, installed
from app.embedding.child import EmbeddingFailed, embed_in_child
from tests.embedding import support
from tests.embedding.support import beats, standing_in
from tests.support import loop_watch, make_settings

pytestmark = pytest.mark.anyio
WORDING = "Erfundener Wortlaut"


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the temporary folders are made."""
    made = tmp_path / "temporary"
    made.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(made))
    return made


def left(folders: Path) -> list[Path]:
    return list(folders.glob("embed-*"))


async def embed(embedder: type[support.Trigrams], *texts: str) -> list[list[float] | None]:
    return await embed_in_child(make_settings(), "m2v", texts, models={"m2v": standing_in(embedder)})


async def test_each_text_gets_its_vector_in_the_texts_order(folders: Path) -> None:
    made = await embed(support.Trigrams, "Stromstärke", "123 - 4", "Widerstände", "Stromstärke")

    strom, mute, widerstand, again = made
    assert mute is None and strom is not None and widerstand is not None
    assert strom == again != widerstand and len(strom) == support.DIMENSIONS
    assert math.sqrt(sum(number**2 for number in strom)) == pytest.approx(1)
    assert left(folders) == []


async def test_an_embedder_is_made_of_its_model_s_folder() -> None:
    folder = (MODELS_DIR / "embedding" / "m2v").as_posix()

    assert await embed(support.TellingItsFolder, folder, "/elsewhere") == [[1.0], None]


async def test_a_round_of_long_texts_does_not_hold_the_loop() -> None:
    # as an argument of the spawn they would fill the pipe the child drains only once it has started
    async with loop_watch() as longest:
        made = await embed(support.TellingItsFolder, *["Wortlaut " * 1000] * 1000)

    assert len(made) == 1000 and longest[0] < 0.5


async def test_a_child_that_breaks_says_its_error_s_kind_alone(
    folders: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(EmbeddingFailed, match="RuntimeError") as failed:
        await embed(support.Raising, WORDING)

    said = capfd.readouterr().err  # the child's log
    assert "RuntimeError" in said and "support.py" in said
    assert WORDING not in said + str(failed.value) + caplog.text
    assert left(folders) == []


async def test_a_model_that_leaves_a_text_out_gives_no_vectors() -> None:
    # which text it left out nobody could tell: the others' vectors might be each other's
    with pytest.raises(EmbeddingFailed, match="1 vectors for 2 texts"):
        await embed(support.OneShort, "Strom", "Spannung")


@pytest.mark.parametrize("spoilt", ["zero", "nan", "infinite", "vanishing", "short"])
async def test_a_vector_no_search_could_compare_is_named_by_its_place_alone(spoilt: str) -> None:
    # the database would refuse it with its whole batch, and say no more of it than that
    with pytest.raises(EmbeddingFailed, match="vector 2 of 3") as failed:
        await embed(support.Spoiling, WORDING, spoilt, WORDING)

    assert WORDING not in str(failed.value) and spoilt not in str(failed.value)


async def test_a_child_that_dies_without_an_answer_is_an_error() -> None:
    with pytest.raises(EmbeddingFailed, match="exit code 7"):
        await embed(support.Vanishing, WORDING)


async def test_a_child_out_of_memory_names_the_limit_it_ran_under(caplog: pytest.LogCaptureFixture) -> None:
    settings = make_settings(child_memory_limit_mb=65536)
    models = {"m2v": standing_in(support.Exhausted)}

    with caplog.at_level(logging.WARNING, logger="app.core.child"), pytest.raises(EmbeddingFailed):
        await embed_in_child(settings, "m2v", [WORDING], models=models)

    assert "out of memory under CHILD_MEMORY_LIMIT_MB=65536" in caplog.messages


@pytest.mark.parametrize("ending", ["cancel", "deadline"])
async def test_whatever_ends_the_waiting_ends_the_child(
    folders: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str
) -> None:
    beat = tmp_path / "beat"
    monkeypatch.setenv(support.BEAT, str(beat))
    if ending == "deadline":
        monkeypatch.setattr(child, "DEADLINE_S", 5)
    task = asyncio.create_task(embed(support.Working, WORDING))
    while not beats(beat) and not task.done():
        await asyncio.sleep(0.05)

    if ending == "cancel":
        assert beats(beat)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(EmbeddingFailed, match="longer than 5 s"):
            await task

    stopped = beats(beat)
    await asyncio.sleep(0.5)
    assert beats(beat) == stopped and left(folders) == []


def test_every_model_a_setting_may_name_is_pinned_by_its_version_and_nothing_else_is() -> None:
    # known without loading the model: the job asks what is due for it, the search compares no other
    assert tuple(EMBEDDERS) == EMBEDDING_MODELS
    assert {name: (model.version, model.dimensions) for name, model in EMBEDDERS.items()} == {
        "m2v": ("fe575dee8dcb/1", 256),
        "moz": ("6fcc01127112/1", 256),
    }


@pytest.mark.parametrize("missing", ["numpy", "tokenizers", "safetensors", None])
def test_an_image_embeds_where_every_library_is_installed(
    monkeypatch: pytest.MonkeyPatch, missing: str | None
) -> None:
    monkeypatch.setattr(base, "find_spec", lambda name: None if name == missing else find_spec("json"))

    assert installed() is (missing is None)
