"""m2v (app/embedding/m2v.py, plan M3b D2): a text's vector is the mean of its tokens' rows, as model2vec
0.8.2 reckons it. On a dwarf of 20 words and 4 dimensions, in the converter's image."""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.embedding import child
from app.embedding.base import EMBEDDERS, EmbedderModel
from app.embedding.child import embed_in_child
from app.embedding.m2v import M2v
from app.embedding.models import model_folder
from tests.embedding import dwarfs
from tests.support import make_settings

dwarfs.need("numpy", "tokenizers", "safetensors")

# of 5 signs in the middle, so 512 tokens' worth of a text is its first 2,560 signs
WORDS = ["a", "b", "strom", "masse", "kraft", "gegenstrom", "widerstandswert"]
FILLERS = [f"wort{number}" for number in range(12)]
ROWS = {
    "a": [100, 0, 0, 0],
    "b": [0, 100, 0, 0],
    "strom": [127, 127, 0, 0],
    "masse": [127, 0, 127, 0],
    "kraft": [0, 0, 0, 3],
    "gegenstrom": [-127, -127, 0, 0],
    "widerstandswert": [0, 0, 5, 0],
}
UNKNOWN_ROW = [9, 9, 9, 9]  # what an unknown word would add


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    made = model_folder("m2v", tmp_path)
    dwarfs.word_tokenizer(made, [*WORDS, *FILLERS])
    dwarfs.m2v_weights(made, [UNKNOWN_ROW, *ROWS.values(), *[[1, 1, 1, 1]] * len(FILLERS)])
    return made


def one(folder: Path, text: str) -> list[float] | None:
    (vector,) = M2v(folder).embed([text])
    return vector


def unit(*numbers: float) -> Any:
    length = math.hypot(*numbers)
    return pytest.approx([number / length for number in numbers], abs=1e-6)


def test_the_mean_of_known_tokens_is_normalized(folder: Path) -> None:
    # (127, 127, 0, 0) + (127, 0, 127, 0) + (0, 0, 0, 3): past what an int8 holds, before it is a mean
    assert one(folder, "strom masse kraft") == unit(254, 127, 127, 3)


def test_unknown_tokens_count_for_nothing(folder: Path) -> None:
    assert one(folder, "blorx strom quux masse") == one(folder, "strom masse") != one(folder, "strom")


def test_a_text_no_vector_can_be_made_of_has_none_and_keeps_its_place(folder: Path) -> None:
    # not a known word, no word at all, and two words that cancel each other out
    made = M2v(folder).embed(["strom", "blorx", "", "strom gegenstrom", "kraft"])

    assert made == [unit(1, 1, 0, 0), None, None, None, unit(0, 0, 0, 1)]
    assert M2v(folder).embed([]) == []


def test_the_vectors_are_plain_numbers(folder: Path) -> None:
    # they go out as JSON (app/embedding/child.py), which knows none of numpy's
    vector = one(folder, "strom masse")

    assert vector is not None and {type(number) for number in vector} == {float}
    assert json.loads(json.dumps(vector)) == vector


def test_past_512_known_tokens_nothing_counts(folder: Path) -> None:
    within, past = one(folder, "a " * 511 + "b"), one(folder, "blorx " + "a " * 512 + "b")

    assert within == unit(511, 1, 0, 0) and past == unit(1, 0, 0, 0)
    # an unknown word takes no place among them
    assert one(folder, "blorx " + "a " * 511 + "b") == within


def test_a_text_is_cut_at_512_tokens_of_the_middle_length_first(folder: Path) -> None:
    # as model2vec does: 160 words of 16 signs with their space are the 2,560 it reads
    text = "widerstandswert " * 160

    assert one(folder, text + "strom") == one(folder, "widerstandswert")
    assert one(folder, text[16:] + "strom") != one(folder, "widerstandswert")


def test_a_model_of_fewer_rows_is_read_by_its_mapping_and_weights(folder: Path) -> None:
    # model2vec's vocabulary quantization: tokens share rows, and each has a weight of its own
    import numpy

    tokens = 1 + len(WORDS) + len(FILLERS)
    mapping = numpy.zeros(tokens, dtype=numpy.int64)
    mapping[2] = 1  # "b"; "a" and all others read row 0
    weights = numpy.ones(tokens, dtype=numpy.float64)
    weights[1] = 3.0  # "a"
    dwarfs.m2v_weights(folder, [[10, 0, 0, 0], [0, 10, 0, 0]], mapping=mapping, weights=weights)

    assert one(folder, "a b") == unit(3, 1, 0, 0)


def test_pieces_of_words_are_known_by_the_file_s_own_number_of_the_unknown(tmp_path: Path) -> None:
    # the library names it for whole words alone; "▁" says where a word begins, and nothing of it
    dwarfs.piece_tokenizer(tmp_path, ["▁strom", "stärke"])
    dwarfs.m2v_weights(tmp_path, [UNKNOWN_ROW, [0, 0, 0, 50], [10, 0, 0, 0], [0, 10, 0, 0]])

    made = M2v(tmp_path).embed(["stromstärke", "stromstärke§", "§", "  "])

    assert made == [unit(1, 1, 0, 0), unit(1, 1, 0, 0), None, None]


def test_it_is_the_model_the_table_pins(folder: Path) -> None:
    m2v, pinned = M2v(folder), EMBEDDERS["m2v"]

    assert (m2v.name, m2v.version, m2v.dimensions) == ("m2v", pinned.version, 256)


@pytest.mark.anyio
@pytest.mark.usefixtures("folder")
async def test_a_child_embeds_with_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(child, "MODELS_DIR", tmp_path)  # where the fixture made it
    dwarf = EmbedderModel("0" * 40, 1, 4, EMBEDDERS["m2v"].source)

    made = await embed_in_child(make_settings(), "m2v", ["strom", "blorx"], models={"m2v": dwarf})

    assert made == [unit(1, 1, 0, 0), None]
