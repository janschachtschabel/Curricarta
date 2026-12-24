"""moz (app/embedding/moz.py, plan M3b D2b): the mean of a text's tokens under the model, told from the
padding of its stack, through a linear layer with a file of its own. On a dwarf of a few words, 8 wide and
with weights at random, in the converter's image."""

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
from app.embedding.models import model_folder
from app.embedding.moz import Moz
from tests.embedding import dwarfs
from tests.support import make_settings

dwarfs.need("numpy", "tokenizers", "safetensors", "torch", "transformers")

WIDTH = 8  # of the BERT; the linear layer makes 256 of it, as of the pinned one's 384
DIMENSIONS = 256
DENSE = Path("2_Dense", "model.safetensors")
PIECES = ["<s>", "</s>", "▁query", ":", "▁strom", "▁spannung", "▁kraft", "▁masse", "stärke"]
# <unk> is 0 and ▁ is 1 (dwarfs.piece_tokenizer): the numbers of PIECES go on from there
START, END = 2, 3


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder of all models, a dwarf of moz's kind in its place: BERT over pieces of words, and
    a linear layer in a folder of its own."""
    import torch
    from safetensors.torch import save_file
    from tokenizers import processors
    from transformers import BertConfig, BertModel

    directory: Path = tmp_path_factory.mktemp("models")
    folder = model_folder("moz", directory)
    tokenizer = dwarfs.piece_tokenizer(folder, PIECES)
    tokenizer.post_processor = processors.TemplateProcessing(
        single="<s> $A </s>", special_tokens=[("<s>", START), ("</s>", END)]
    )
    # a tokenizer.json may bring a cut and a filling of its own: neither is ours
    tokenizer.enable_truncation(6)
    tokenizer.enable_padding(direction="left", length=12, pad_id=number("▁masse"))
    tokenizer.save(str(folder / "tokenizer.json"))
    torch.manual_seed(7)
    config = BertConfig(
        vocab_size=2 + len(PIECES),
        hidden_size=WIDTH,
        num_hidden_layers=2,
        num_attention_heads=2,
        intermediate_size=16,
        max_position_embeddings=256,  # one token more has no place
    )
    BertModel(config).save_pretrained(folder)
    (folder / DENSE).parent.mkdir()
    layer = {"linear.weight": torch.randn(DIMENSIONS, WIDTH), "linear.bias": torch.randn(DIMENSIONS)}
    save_file(layer, str(folder / DENSE))
    return directory


@pytest.fixture(scope="module")
def folder(models: Path) -> Path:
    return model_folder("moz", models)


@pytest.fixture(scope="module")
def moz(folder: Path) -> Moz:
    return Moz(folder)


def reckoned(folder: Path, *tokens: int) -> Any:
    """The mean over ``tokens`` through the linear layer, normalized, by the files alone: no stack, no
    padding, no mask."""
    import torch
    from safetensors.torch import load_file
    from transformers import BertModel

    model = BertModel.from_pretrained(folder, local_files_only=True).eval()
    layer = load_file(str(folder / DENSE))
    with torch.inference_mode():
        mean = model(input_ids=torch.tensor([tokens])).last_hidden_state[0].mean(dim=0)
        made = (layer["linear.weight"] @ mean + layer["linear.bias"]).tolist()
    length = math.hypot(*made)
    return pytest.approx([number / length for number in made], abs=1e-5)


def number(piece: str) -> int:
    return 2 + PIECES.index(piece)


def test_a_text_is_asked_for_as_a_query_and_its_tokens_mean_goes_through_the_linear_layer(
    moz: Moz, folder: Path
) -> None:
    query = [number("▁query"), number(":")]

    made = moz.embed(["strom", "spannung kraft"])

    assert made[0] == reckoned(folder, START, *query, number("▁strom"), END)
    assert made[1] == reckoned(folder, START, *query, number("▁spannung"), number("▁kraft"), END)


def test_a_text_s_vector_does_not_hang_on_the_length_of_its_neighbours(moz: Moz) -> None:
    # the short one is filled up to the long one's length: what fills it must not count
    ((alone,), (beside, _)) = moz.embed(["strom"]), moz.embed(["strom", "masse " * 200])

    assert alone is not None and beside == pytest.approx(alone, abs=1e-5)


def test_a_text_past_256_tokens_is_cut_there(moz: Moz) -> None:
    # 256 with <s>, "query:" and </s>: 252 words of it are read
    whole, longer, shorter = moz.embed(["masse " * 252, "masse " * 252 + "strom " * 900, "masse " * 251])

    assert whole is not None and longer == pytest.approx(whole, abs=1e-5)
    assert shorter != pytest.approx(whole, abs=1e-7)


def test_the_texts_go_through_the_model_in_stacks_of_32(moz: Moz, monkeypatch: pytest.MonkeyPatch) -> None:
    stacks: list[int] = []
    forward = moz._model.forward

    def counted(*args: Any, **told: Any) -> Any:
        stacks.append(len(told["input_ids"]))
        return forward(*args, **told)

    monkeypatch.setattr(moz._model, "forward", counted)
    texts = ["strom", "spannung", "kraft", "masse", "strom kraft"] * 14
    made = moz.embed(texts)

    assert stacks == [32, 32, 6]
    assert same(made[65:], made[:5]) and not same(made[1:6], made[:5])  # in the texts' order


def same(some: Sequence[list[float] | None], others: Sequence[list[float] | None]) -> bool:
    return all(
        one is not None and other is not None and math.dist(one, other) < 1e-5
        for one, other in zip(some, others, strict=True)
    )


def test_a_text_without_a_known_token_has_no_vector(moz: Moz) -> None:
    # "query:" in front is ours: it makes no text known
    made = moz.embed(["§§", "strom", "", " ", "strom §"])

    assert [vector is None for vector in made] == [True, False, True, True, False]
    assert moz.embed(["§"]) == [None] and moz.embed([]) == []


def test_the_vectors_are_plain_numbers_of_length_1(moz: Moz) -> None:
    (vector,) = moz.embed(["stromstärke"])

    assert vector is not None and {type(value) for value in vector} == {float}
    assert json.loads(json.dumps(vector)) == vector and len(vector) == DIMENSIONS
    assert math.hypot(*vector) == pytest.approx(1, abs=1e-6)


def test_it_is_the_model_the_table_pins(moz: Moz) -> None:
    assert (moz.name, moz.version, moz.dimensions) == ("moz", EMBEDDERS["moz"].version, 256)


def rewritten(
    folder: Path,
    target: Path,
    change: Callable[[dict[str, Any]], None],
    file: Path = Path("model.safetensors"),
) -> Path:
    """The dwarf in ``target``, the weights in its ``file`` changed."""
    from safetensors.torch import load_file, save_file

    shutil.copytree(folder, target)
    weights = load_file(str(target / file))
    change(weights)
    save_file(weights, str(target / file), metadata={"format": "pt"})
    return target


KEY = "encoder.layer.1.output.dense.weight"


def test_weights_that_lack_a_part_of_the_model_are_refused(folder: Path, tmp_path: Path) -> None:
    # transformers fills it at random and says so in a report: vectors would come, of no meaning
    def without(weights: dict[str, Any]) -> None:
        del weights[KEY]

    with pytest.raises(RuntimeError, match=re.escape(KEY)):
        Moz(rewritten(folder, tmp_path / "moz", without))


def test_weights_of_another_shape_are_refused(folder: Path, tmp_path: Path) -> None:
    def cut(weights: dict[str, Any]) -> None:
        weights[KEY] = weights[KEY][:, :8].clone()

    with pytest.raises(RuntimeError):
        Moz(rewritten(folder, tmp_path / "moz", cut))


def lacks_its_bias(layer: dict[str, Any]) -> None:
    del layer["linear.bias"]


def has_another_name(layer: dict[str, Any]) -> None:
    layer["dense.weight"] = layer.pop("linear.weight")


def lies_on_its_side(layer: dict[str, Any]) -> None:
    layer["linear.weight"] = layer["linear.weight"].T.contiguous()


def has_a_bias_too_long(layer: dict[str, Any]) -> None:
    layer["linear.bias"] = layer["linear.bias"].repeat(2)


def has_a_part_we_do_not_reckon_with(layer: dict[str, Any]) -> None:
    layer["scale"] = layer["linear.bias"].clone()


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (lacks_its_bias, "linear.bias"),
        (has_another_name, "dense.weight, linear.weight"),
        (lies_on_its_side, "linear.weight"),
        (has_a_bias_too_long, "linear.bias"),
        (has_a_part_we_do_not_reckon_with, "scale"),
    ],
)
def test_a_linear_layer_that_does_not_fit_is_refused_by_the_names_of_its_parts(
    folder: Path, tmp_path: Path, change: Callable[[dict[str, Any]], None], named: str
) -> None:
    with pytest.raises(RuntimeError, match=rf"linear layer.*: {re.escape(named)}$"):
        Moz(rewritten(folder, tmp_path / "moz", change, DENSE))


def test_the_pooler_no_vector_is_made_of_may_be_missing(moz: Moz, folder: Path, tmp_path: Path) -> None:
    def without(weights: dict[str, Any]) -> None:
        for key in [key for key in weights if key.startswith("pooler.")]:
            del weights[key]

    assert same(Moz(rewritten(folder, tmp_path / "moz", without)).embed(["strom"]), moz.embed(["strom"]))


@pytest.mark.anyio
async def test_a_child_embeds_with_it_and_says_nothing_but_its_peak(
    models: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(child, "MODELS_DIR", models)
    dwarf = EmbedderModel("0" * 40, 1, DIMENSIONS, EMBEDDERS["moz"].source)

    made = await embed_in_child(make_settings(), "moz", ["strom", "§"], models={"moz": dwarf})

    assert [vector is None for vector in made] == [False, True]
    # no progress bar of the library, no report of its load in the service's log
    assert all("peak memory" in line for line in capfd.readouterr().err.splitlines())
