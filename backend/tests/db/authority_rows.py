"""Releases of invented authority data that the tests of the alignments' review look their targets up in."""

from datetime import date
from typing import Any

import psycopg

from app.db.authority import Entry, Release, Source, replace_release


def entry(id: str, label: str, **changes: Any) -> Entry:
    values = {
        "kind": "item", "description": None, "code": None, "same_as": None, "ambiguous": False,
        "alternatives": (),
    } | changes  # fmt: skip
    return Entry(id=id, label=label, **values)


async def release(
    connection: psycopg.AsyncConnection, source: Source, *entries: Entry, version: str = "2026-12-01"
) -> Release:
    """The entries as the active release of ``source``."""
    return await replace_release(connection, source, version, date(2026, 12, 1), "0" * 64, entries, ())
