"""The lines of a packed dump (plan M3d B1): one of any length takes no more memory than the limit."""

import gzip
import tracemalloc
from pathlib import Path

import pytest

from app.authority import dump_lines
from app.authority.dump_lines import lines


def test_a_line_within_the_limit_is_whole_and_a_longer_one_is_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", 10)
    path = tmp_path / "part.gz"
    held = [b"a" * 9 + b"\n", b"b" * 10 + b"\n", b"\n", b"c" * 100 + b"\n", b"d\n", b"e" * 10]
    path.write_bytes(gzip.compress(b"".join(held)))

    assert list(lines(path)) == [(1, held[0]), (2, None), (3, b"\n"), (4, None), (5, b"d\n"), (6, held[5])]
    path.write_bytes(gzip.compress(b"a\n" + b"b" * 11))
    assert list(lines(path)) == [(1, b"a\n"), (2, None)]


def test_a_long_line_is_not_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", 1 << 20)
    path = tmp_path / "part.gz"
    path.write_bytes(gzip.compress(b" " * (64 << 20) + b"\nnext\n"))  # some 64 kB packed

    tracemalloc.start()
    try:
        found = list(lines(path))
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert found == [(1, None), (2, b"next\n")]
    assert most < 8 << 20
