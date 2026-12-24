"""e5 (app/embedding/e5.py, plan M3b D2): the mean of a text's tokens under the model, told from the padding
of its stack. On a dwarf of a few words and 8 dimensions with weights at random, in the converter's image."""

import json
import math
import re
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from app.embedding import child
from app.embedding.base import EMBEDDERS, EmbedderModel
from app.embedding.child import embed_in_child
from app.embedding.e5 import E5
from app.embedding.models import model_folder
from tests.embedding import dwarfs
from tests.support import make_settings

dwarfs.need("numpy", "tokenizers", "safetensors", "torch", "transformers")

DIMENSIONS = 8
PIECES = ["<s>", "</s>", "▁query", ":", "▁strom", "▁spannung", "▁kraft", "▁masse", "stärke"]
# <unk> is 0 and ▁ is 1 (dwarfs.piece_tokenizer): the numbers of PIECES go on from there
START, END = 2, 3


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder of all models, a dwarf of e5's kind in its place: BERT over pieces of words."""
    import torch
    from tokenizers import processors
    from transformers import BertConfig, BertModel

    directory: Path = tmp_path_factory.mktemp("models")
    folder = model_folder("e5", directory)
    tokenizer = dwarfs.piece_tokenizer(folder, PIECES)
    tokenizer.post_processor = processors.TemplateProcessing(
        single="<s> $A </s>", special_tokens=[("<s>", START), ("</s>", END)]
    )
    tokenizer.save(str(folder / "tokenizer.json"))
    torch.manual_seed(7)
    config = BertConfig(
        vocab_size=2 + len(PIECES),
        hidden_size=DIMENSIONS,
        num_hidden_layers=2,
        num_attention_heads=2,
        intermediate_size=16,
        max_position_embeddings=512,  # one token more has no place, as in e5
    )
    BertModel(config).save_pretrained(folder)
    return directory


@pytest.fixture(scope="module")
def folder(models: Path) -> Path:
    return model_folder("e5", models)


@pytest.fixture(scope="module")
def e5(folder: Path) -> E5:
    return E5(folder)


def reckoned(folder: Path, *tokens: int) -> Any:
    """The normalized mean over ``tokens``, by the model alone: no stack, no padding, no mask."""
    import torch
    from transformers import BertModel

    model = BertModel.from_pretrained(folder, local_files_only=True).eval()
    with torch.inference_mode():
        mean = model(input_ids=torch.tensor([tokens])).last_hidden_state[0].mean(dim=0).tolist()
    length = math.hypot(*mean)
    return pytest.approx([number / length for number in mean], abs=1e-5)


def number(piece: str) -> int:
    return 2 + PIECES.index(piece)


def test_a_text_is_asked_for_as_a_query_and_its_tokens_mean_is_normalized(e5: E5, folder: Path) -> None:
    query = [number("▁query"), number(":")]

    made = e5.embed(["strom", "spannung kraft"])

    assert made[0] == reckoned(folder, START, *query, number("▁strom"), END)
    assert made[1] == reckoned(folder, START, *query, number("▁spannung"), number("▁kraft"), END)


def test_a_text_s_vector_does_not_hang_on_the_length_of_its_neighbours(e5: E5) -> None:
    # the short one is filled up to the long one's length: what fills it must not count
    ((alone,), (beside, _)) = e5.embed(["strom"]), e5.embed(["strom", "masse " * 300])

    assert alone is not None and beside == pytest.approx(alone, abs=1e-5)


def test_a_text_past_512_tokens_is_cut_there(e5: E5) -> None:
    # 512 with <s>, "query:" and </s>: 508 words of it are read
    whole, longer, shorter = e5.embed(["masse " * 508, "masse " * 508 + "strom " * 900, "masse " * 507])

    assert whole is not None and longer == pytest.approx(whole, abs=1e-5)
    assert shorter != pytest.approx(whole, abs=1e-7)


def test_the_texts_go_through_the_model_in_stacks_of_32(e5: E5, monkeypatch: pytest.MonkeyPatch) -> None:
    stacks: list[int] = []
    forward = e5._model.forward

    def counted(*args: Any, **told: Any) -> Any:
        stacks.append(len(told["input_ids"]))
        return forward(*args, **told)

    monkeypatch.setattr(e5._model, "forward", counted)
    texts = ["strom", "spannung", "kraft", "masse", "strom kraft"] * 14
    made = e5.embed(texts)

    assert stacks == [32, 32, 6]
    assert same(made[65:], made[:5]) and not same(made[1:6], made[:5])  # in the texts' order


def same(some: Sequence[list[float] | None], others: Sequence[list[float] | None]) -> bool:
    return all(
        one is not None and other is not None and math.dist(one, other) < 1e-5
        for one, other in zip(some, others, strict=True)
    )


def test_a_text_without_a_known_token_has_no_vector(e5: E5) -> None:
    # "query:" in front is ours: it makes no text known
    made = e5.embed(["§§", "strom", "", " ", "strom §"])

    assert [vector is None for vector in made] == [True, False, True, True, False]
    assert e5.embed(["§"]) == [None] and e5.embed([]) == []


def test_the_vectors_are_plain_numbers_of_length_1(e5: E5) -> None:
    (vector,) = e5.embed(["stromstärke"])

    assert vector is not None and {type(value) for value in vector} == {float}
    assert json.loads(json.dumps(vector)) == vector and len(vector) == DIMENSIONS
    assert math.hypot(*vector) == pytest.approx(1, abs=1e-6)


def test_it_is_the_model_the_table_pins(e5: E5) -> None:
    assert (e5.name, e5.version, e5.dimensions) == ("e5", EMBEDDERS["e5"].version, 384)


def rewritten(folder: Path, target: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    """The dwarf in ``target``, its weights changed."""
    from safetensors.torch import load_file, save_file

    shutil.copytree(folder, target)
    weights = load_file(str(target / "model.safetensors"))
    change(weights)
    save_file(weights, str(target / "model.safetensors"), metadata={"format": "pt"})
    return target


KEY = "encoder.layer.1.output.dense.weight"


def test_weights_that_lack_a_part_of_the_model_are_refused(folder: Path, tmp_path: Path) -> None:
    # transformers fills it at random and says so in a report: vectors would come, of no meaning
    def without(weights: dict[str, Any]) -> None:
        del weights[KEY]

    with pytest.raises(RuntimeError, match=re.escape(KEY)):
        E5(rewritten(folder, tmp_path / "e5", without))


def test_weights_of_another_shape_are_refused(folder: Path, tmp_path: Path) -> None:
    def cut(weights: dict[str, Any]) -> None:
        weights[KEY] = weights[KEY][:, :8].clone()

    with pytest.raises(RuntimeError):
        E5(rewritten(folder, tmp_path / "e5", cut))


def test_the_pooler_no_vector_is_made_of_may_be_missing(e5: E5, folder: Path, tmp_path: Path) -> None:
    def without(weights: dict[str, Any]) -> None:
        for key in [key for key in weights if key.startswith("pooler.")]:
            del weights[key]

    assert same(E5(rewritten(folder, tmp_path / "e5", without)).embed(["strom"]), e5.embed(["strom"]))


@pytest.mark.anyio
async def test_a_child_embeds_with_it_and_says_nothing_but_its_peak(
    models: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(child, "MODELS_DIR", models)
    dwarf = EmbedderModel("0" * 40, 1, DIMENSIONS, EMBEDDERS["e5"].source)

    made = await embed_in_child(make_settings(), "e5", ["strom", "§"], models={"e5": dwarf})

    assert [vector is None for vector in made] == [False, True]
    # no progress bar of the library, no report of its load in the service's log
    assert all("peak memory" in line for line in capfd.readouterr().err.splitlines())
