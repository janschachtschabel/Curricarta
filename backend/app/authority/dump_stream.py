"""A dump packed with bzip2, unpacked as it comes over the net (plan M3d B2): what a block unpacks to is
taken in pieces, and a line past the limit is not held. So the memory stays whatever the dump holds."""

import bz2
from collections.abc import AsyncIterable, AsyncIterator, Iterator
from typing import Final

from app.authority import dump_lines
from app.authority.files import DumpUnreadable

_PIECE: Final = 1 << 20


class NotWhole(DumpUnreadable):
    """A file that came cut short or damaged: asked for again, it may come whole."""


async def unpacked_lines(chunks: AsyncIterable[bytes]) -> AsyncIterator[bytes | None]:
    """The lines of a packed file without their ends, None for one past ``dump_lines.LINE_LIMIT``.
    NotWhole where the file is no bzip2 or ends within a stream; it may have several in a row."""
    unpacking, cutting = _Unpacking(), _Cutting()
    async for chunk in chunks:
        for piece in unpacking.pieces(chunk):
            for line in cutting.lines(piece):
                yield line
    if not unpacking.whole:
        raise NotWhole("the file is cut short: its last stream has no end")
    if cutting.begun:  # the last line may have no end
        for line in cutting.lines(b"\n"):
            yield line


class _Unpacking:
    def __init__(self) -> None:
        self._stream = bz2.BZ2Decompressor()
        self.whole = False  # whether what came ends with a stream's end

    def pieces(self, chunk: bytes) -> Iterator[bytes]:
        while chunk or not (self._stream.eof or self._stream.needs_input):
            if self._stream.eof:
                self._stream = bz2.BZ2Decompressor()
            try:
                piece = self._stream.decompress(chunk, _PIECE)
            except OSError as error:
                raise NotWhole("the file is no bz2, or damaged") from error
            self.whole = self._stream.eof
            chunk = self._stream.unused_data
            yield piece


class _Cutting:
    def __init__(self) -> None:
        self._held = bytearray()
        self._past = False

    @property
    def begun(self) -> bool:
        return self._past or bool(self._held)

    def lines(self, piece: bytes) -> Iterator[bytes | None]:
        *ended, begun = piece.split(b"\n")
        for rest in ended:
            self._hold(rest)
            yield None if self._past else bytes(self._held)
            self._held.clear()
            self._past = False
        self._hold(begun)

    def _hold(self, rest: bytes) -> None:
        self._held += rest
        if len(self._held) >= dump_lines.LINE_LIMIT:  # its end is a byte of it, as the limit counts
            self._past = True
            self._held.clear()
