"""The files of the embedding models (plan M3b D2): pinned by revision, size and SHA-256, fetched by one
command (python -m app.embedding.fetch_models) with a stand-in for Hugging Face here, and compared whole
before a worker embeds with them."""

import hashlib
import logging
import re
import runpy
import sys
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.conversion.models import ModelFile
from app.embedding import base, fetch_models
from app.embedding.base import EMBEDDERS, EmbedderName, installed
from app.embedding.models import EMBEDDING_FILES, model_folder
from app.jobs.context import JobContext
from app.jobs.handlers import ModelsMissing, UnknownJobKind, check_models, handlers_for
from app.jobs.queue import Job
from app.pipeline.interpretation import EMBED_KIND
from tests.support import kept_logging, make_settings

CONTENT = b"weights"
PINNED = {
    name: (ModelFile(f"embedding/{name}/model.bin", len(CONTENT), hashlib.sha256(CONTENT).hexdigest()),)
    for name in EMBEDDING_FILES
}


class Net:
    """What stands in for Hugging Face: it writes ``content``, and knows what it was asked for."""

    def __init__(self, content: bytes = CONTENT) -> None:
        self.content = content
        self.asked: list[tuple[EmbedderName, Path]] = []

    def __call__(self, name: EmbedderName, folder: Path) -> None:
        self.asked.append((name, folder))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model.bin").write_bytes(self.content)


def fetch(folder: Path, *names: str, net: Net) -> int:
    return fetch_models.main([str(folder), *names], download=net, files=PINNED)


def test_every_model_s_files_are_pinned_in_its_own_folder() -> None:
    assert list(EMBEDDING_FILES) == list(EMBEDDERS)
    for name, files in EMBEDDING_FILES.items():
        assert {"model.safetensors", "tokenizer.json", "config.json"} <= {
            file.path.removeprefix(f"embedding/{name}/") for file in files
        }
        for file in files:
            # the fetch removes a file that came wrong: none may name a place outside the folder
            assert ".." not in file.path.split("/") and "\\" not in file.path
            assert Path("/models", *file.path.split("/")).is_relative_to(model_folder(name, Path("/models")))
            assert len(file.sha256) == 64 and set(file.sha256) <= set("0123456789abcdef") and file.size > 0


def test_fetching_twice_asks_the_net_once(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    net = Net()

    with caplog.at_level(logging.INFO, logger="app.embedding.fetch_models"):
        assert [fetch(tmp_path, "m2v", net=net), fetch(tmp_path, "m2v", net=net)] == [0, 0]

    assert net.asked == [("m2v", tmp_path / "embedding" / "m2v")]
    assert "1 model files" in caplog.text


def test_a_file_of_other_bytes_is_removed_and_told(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    net = Net(b"we1ghts")  # the size is right

    assert fetch(tmp_path, "m2v", net=net) == 1

    assert "embedding/m2v/model.bin" in caplog.text
    assert not (tmp_path / "embedding" / "m2v" / "model.bin").exists()


def test_a_download_that_fails_is_told_and_the_next_model_fetched_all_the_same(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    asked: list[EmbedderName] = []

    def broken(name: EmbedderName, folder: Path) -> None:
        asked.append(name)
        folder.mkdir(parents=True)
        (folder / "model.bin").write_bytes(CONTENT if name == "moz" else b"we1ghts")
        if name == "m2v":
            raise ConnectionError("the net is down")

    assert fetch_models.main([str(tmp_path)], download=broken, files=PINNED) == 1

    assert asked == ["m2v", "moz"]
    assert "m2v: the download raised ConnectionError" in caplog.text
    assert "embedding/m2v/model.bin" in caplog.text and "embedding/moz/model.bin" not in caplog.text
    assert not (tmp_path / "embedding" / "m2v" / "model.bin").exists()
    assert (tmp_path / "embedding" / "moz" / "model.bin").exists()


def test_a_file_copied_by_hand_needs_no_download(tmp_path: Path) -> None:
    by_hand, net = tmp_path / "embedding" / "m2v", Net()
    by_hand.mkdir(parents=True)
    (by_hand / "model.bin").write_bytes(CONTENT)

    assert fetch(tmp_path, "m2v", net=net) == 0
    # and only the model that is not there is asked for
    assert fetch(tmp_path, "m2v", "moz", net=net) == 0
    assert net.asked == [("moz", tmp_path / "embedding" / "moz")]


def test_a_file_in_a_folder_of_the_model_s_own_is_compared_removed_and_copied_as_any_other(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sha256 = hashlib.sha256(CONTENT).hexdigest()
    paths = ("embedding/moz/model.bin", "embedding/moz/2_Dense/model.bin")  # of one name, as moz has them
    files: dict[EmbedderName, tuple[ModelFile, ...]] = {
        "moz": tuple(ModelFile(path, len(CONTENT), sha256) for path in paths)
    }
    outer, inner = (tmp_path / path for path in paths)

    def net(name: EmbedderName, folder: Path) -> None:
        (folder / "2_Dense").mkdir(parents=True)
        (folder / "model.bin").write_bytes(CONTENT)
        (folder / "2_Dense" / "model.bin").write_bytes(b"we1ghts")

    assert fetch_models.main([str(tmp_path), "moz"], download=net, files=files) == 1
    assert paths[1] in caplog.text and paths[0] not in caplog.text
    assert outer.exists() and not inner.exists()

    embeds = {EMBED_KIND: anything}
    with pytest.raises(ModelsMissing, match=re.escape(f"files {paths[1]} are not")):
        check_models(embeds, tmp_path, embedders=("moz",), embedding_files=files)
    inner.write_bytes(CONTENT)
    check_models(embeds, tmp_path, embedders=("moz",), embedding_files=files)


def test_without_a_name_every_model_is_fetched(tmp_path: Path) -> None:
    net = Net()

    assert fetch(tmp_path, net=net) == 0
    assert [name for name, _ in net.asked] == ["m2v", "moz"]


@pytest.mark.parametrize("arguments", [[], ["folder", "m3v"]])
def test_a_call_amiss_fetches_nothing_and_says_how(
    arguments: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    net = Net()

    assert fetch_models.main(arguments, download=net, files=PINNED) == 2
    assert net.asked == []
    assert "usage: python -m app.embedding.fetch_models <folder> [m2v] [moz]" in caplog.text


@pytest.mark.parametrize("name", EMBEDDING_FILES)
def test_the_download_asks_for_the_pinned_revision_and_the_listed_files_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: EmbedderName
) -> None:
    asked: list[tuple[str, dict[str, Any]]] = []
    hub = SimpleNamespace(snapshot_download=lambda repository, **told: asked.append((repository, told)))
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)

    fetch_models.download(name, tmp_path)

    ((repository, told),) = asked
    repositories = {"m2v": "JanSchachtschabel/m2v-gte-256-int8-edu", "moz": "Mozilla/moz-embeddings-de-en"}
    assert repository == repositories[name]
    assert told == {
        "revision": EMBEDDERS[name].revision,
        "local_dir": tmp_path,
        "allow_patterns": [file.path.removeprefix(f"embedding/{name}/") for file in EMBEDDING_FILES[name]],
    }
    # a model's folder may have folders of its own: a file is asked for by its path in the repository
    assert ("2_Dense/model.safetensors" in told["allow_patterns"]) == (name == "moz")


@pytest.mark.parametrize("command", ["app.embedding.fetch_models", "app.conversion.fetch_models"])
def test_the_command_logs_no_address_it_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    # Hugging Face answers a file with an address that is signed: whoever has it may fetch by it for a while
    def ask(*_: Any, **__: Any) -> None:
        logging.getLogger("httpx").info("HTTP Request: GET https://cdn.invalid/file?Signature=abc")

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=ask))
    downloader = SimpleNamespace(download_models=ask)
    monkeypatch.setitem(sys.modules, "docling.utils.model_downloader", downloader)
    monkeypatch.setattr(sys, "argv", [command, str(tmp_path)])
    monkeypatch.delitem(sys.modules, command, raising=False)  # else runpy warns of the module it finds

    with kept_logging(), pytest.raises(SystemExit) as ended:
        logging.getLogger("httpx").setLevel(logging.NOTSET)
        logging.getLogger().handlers.clear()  # as a process of its own begins: pytest has its own there
        runpy.run_module(command, run_name="__main__")

    said = capsys.readouterr().err
    assert ended.value.code == 1
    assert "is not as its list has it" in said
    assert "Signature" not in said


async def anything(job: Job) -> Any:
    return None


def test_a_worker_that_embeds_does_not_start_without_its_models(tmp_path: Path) -> None:
    fetch(tmp_path, "m2v", net=Net())
    embeds = {EMBED_KIND: anything}

    check_models(embeds, tmp_path, embedders=("m2v",), embedding_files=PINNED)
    with pytest.raises(ModelsMissing, match=r"embedding/moz/model\.bin") as missing:
        check_models(embeds, tmp_path, embedders=("m2v", "moz"), embedding_files=PINNED)

    assert f"python -m app.embedding.fetch_models {tmp_path} m2v moz" in str(missing.value)
    # a worker of other kinds, or without a model configured, needs none
    check_models({"source.convert": anything}, tmp_path, embedders=("moz",), embedding_files=PINNED)
    check_models(embeds, tmp_path / "none", embedding_files=PINNED)


def test_a_file_of_its_size_and_other_bytes_stops_the_start(tmp_path: Path) -> None:
    # the file of another revision may have the same size: its vectors would pass for the new version's
    fetch(tmp_path, "m2v", net=Net())
    (tmp_path / "embedding" / "m2v" / "model.bin").write_bytes(b"we1ghts")

    with pytest.raises(ModelsMissing, match=r"embedding/m2v/model\.bin"):
        check_models({EMBED_KIND: anything}, tmp_path, embedders=("m2v",), embedding_files=PINNED)


def having(monkeypatch: pytest.MonkeyPatch, *libraries: str) -> None:
    monkeypatch.setattr(base, "find_spec", lambda name: find_spec("json") if name in libraries else None)


SMALL = ("numpy", "tokenizers", "safetensors")


def test_moz_needs_torch_and_transformers_beside_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    having(monkeypatch, *SMALL)
    assert installed() and installed(("m2v",)) and not installed(("m2v", "moz"))
    having(monkeypatch, *SMALL, "torch")
    assert not installed(("m2v", "moz"))
    having(monkeypatch, *SMALL, "torch", "transformers")
    assert installed(("m2v", "moz"))


def test_a_worker_s_start_goes_by_the_models_its_settings_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def context(models: str) -> JobContext:
        return cast(JobContext, SimpleNamespace(settings=make_settings(embedding_models=models)))

    having(monkeypatch, *SMALL)
    # by the pinned files, and tmp_path has none of them
    with pytest.raises(ModelsMissing, match=r"fetch_models .* m2v$"):
        handlers_for(context("m2v"), (EMBED_KIND,), tmp_path)
    assert set(handlers_for(context(""), (EMBED_KIND,), tmp_path)) == {EMBED_KIND}
    # an image that cannot reckon with moz has no such kind: its worker would fail every job
    with pytest.raises(UnknownJobKind, match=EMBED_KIND):
        handlers_for(context("m2v,moz"), (EMBED_KIND,), tmp_path)
