"""Which columns of rows read hold something: what tests/test_page_and_export.py asks of its document, so
that a column nobody filled there - a new one among them - is not taken for one held against the pages (plan
M4v A3)."""

from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass
from typing import Any
from uuid import UUID


class Columns:
    """The columns met, as ``Kind.column``, and those of them that held a value in some row."""

    def __init__(self) -> None:
        self.met: set[str] = set()
        self.filled: set[str] = set()

    def of_rows(self, kind: str, rows: Iterable[Mapping[Any, Any]]) -> None:
        for row in rows:
            for name, value in row.items():
                self._held(f"{kind}.{name}", value)

    def of(self, value: Any) -> None:
        """Of the rows that are objects, each by its class, and of all that hang on them."""
        if is_dataclass(value) and not isinstance(value, type):
            for each in fields(value):
                held = getattr(value, each.name)
                self._held(f"{type(value).__name__}.{each.name}", held)
                self.of(held)
        elif isinstance(value, Mapping):
            for held in value.values():
                self.of(held)
        elif isinstance(value, Iterable) and not isinstance(value, str | bytes | UUID):
            for held in value:
                self.of(held)

    def _held(self, name: str, value: Any) -> None:
        self.met.add(name)
        if value is not None and value is not False and value not in ("", [], (), {}):
            self.filled.add(name)

    def empty(self) -> set[str]:
        return self.met - self.filled
