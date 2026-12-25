"""Small dumps in the form of their sources, built of invented entries (plan M3c B2)."""

import gzip
import json
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path

from app.authority.files import Dump, DumpFile
from app.db.authority import Source

PROPS, PAGE = "dewiki-1-page_props.sql.gz", "dewiki-1-page.sql.gz"
SUBJECTS, PLACES = "authorities-gnd-sachbegriff_lds.ttl.gz", "authorities-gnd-geografikum_lds.ttl.gz"
PROPS_COLUMNS = ("pp_page", "pp_propname", "pp_value", "pp_sortkey")
PAGE_COLUMNS = ("page_id", "page_namespace", "page_title", "page_is_redirect", "page_touched")
Value = str | int | bytes | None  # bytes: as they stand in the dump

_ESCAPED = {"\\": "\\\\", "'": "\\'", '"': '\\"', "\n": "\\n"}


def dump(source: Source, *names: str) -> Dump:
    return Dump(source, "1", date(2026, 1, 2), tuple(DumpFile(name, 1, "0" * 64, None) for name in names))


def sql_value(value: Value) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return ("'" + "".join(_ESCAPED.get(sign, sign) for sign in value) + "'").encode()
    return b"NULL" if value is None else str(value).encode()


def sql_row(row: Sequence[Value]) -> bytes:
    return b"(" + b",".join(map(sql_value, row)) + b")"


def sql_table(
    table: str, columns: Sequence[str], rows: Iterable[bytes], *, row_a_line: bool = False
) -> bytes:
    """The dump of a table whose rows are written already (``sql_row``): in two statements, as a large one
    has many, each in one line or with one row a line."""
    listed = list(rows)
    half = (len(listed) + 1) // 2
    head = "".join(f"  `{column}` varbinary(255) NOT NULL,\n" for column in columns)
    first, between = (b"\n", b",\n") if row_a_line else (b" ", b",")
    before = (
        f"-- MariaDB dump\n\nCREATE TABLE `{table}` (\n"
        f"{head}  PRIMARY KEY (`{columns[0]}`)\n) ENGINE=InnoDB;\n"
        f"/*!40000 ALTER TABLE `{table}` DISABLE KEYS */;\n"
    )
    statements = [
        f"INSERT INTO `{table}` VALUES".encode() + first + between.join(part) + b";\n"
        for part in (listed[:half], listed[half:])
        if part
    ]
    after = b"UNLOCK TABLES;\n-- Dump completed on 2026-01-02\n"
    return before.encode() + b"".join(statements) + after


def item(page: int, number: int) -> bytes:
    return sql_row((page, "wikibase_item", f"Q{number}", None))


def page(page_id: int, title: Value, *, namespace: int = 0, redirect: int = 0) -> bytes:
    return sql_row((page_id, namespace, title, redirect, "20260102030405"))


def wikidata(
    folder: Path, props: Iterable[bytes], pages: Iterable[bytes], *, row_a_line: bool = False
) -> Dump:
    props_sql = sql_table("page_props", PROPS_COLUMNS, props, row_a_line=row_a_line)
    (folder / PROPS).write_bytes(gzip.compress(props_sql))
    pages_sql = sql_table("page", PAGE_COLUMNS, pages, row_a_line=row_a_line)
    (folder / PAGE).write_bytes(gzip.compress(pages_sql))
    return dump("wikidata", PAGE, PROPS)


def record(number: str, *statements: str) -> str:
    """A GND record as Turtle, and the block about it that follows."""
    subject = f"<https://d-nb.info/gnd/{number}>"
    body = " ;\n\t".join(("a gndo:SubjectHeadingSensoStricto", f'gndo:gndIdentifier "{number}"', *statements))
    return f"{subject} {body} .\n\n{about(number)}"


def about(number: str) -> str:
    return f'<https://d-nb.info/gnd/{number}/about> a foaf:Document ;\n\tdcterms:modified "2026-01-02" .\n\n'


def preferred(name: str) -> str:
    return f'gndo:preferredNameForTheSubjectHeading "{name}"'


def gnd(folder: Path, subjects: str, places: str | None = None) -> Dump:
    """``places`` has a record of its own where none are given: neither file may be empty."""
    head = "@prefix gndo: <https://d-nb.info/standards/elementset/gnd#> .\n"
    head += "@prefix owl: <http://example.org/> .\n\n"
    if places is None:
        places = record("9999999-9", 'gndo:preferredNameForThePlaceOrGeographicName "Erfundenort"')
    for name, text in ((SUBJECTS, subjects), (PLACES, places)):
        (folder / name).write_bytes(gzip.compress((head + text).encode()))
    return dump("gnd", PLACES, SUBJECTS)


def extract(item: object, title: object, text: object) -> bytes:
    """An article's line in the extract of Wikipedia's search dump."""
    return json.dumps({"id": item, "title": title, "text": text}, ensure_ascii=False).encode() + b"\n"


def wikipedia(folder: Path, *parts: Sequence[bytes]) -> Dump:
    """The extract, a file for each of ``parts``, of lines as they stand in it (``extract``)."""
    names = [f"wikipedia/part-{number:05}.jsonl.gz" for number in range(len(parts))]
    (folder / "wikipedia").mkdir(exist_ok=True)
    for name, lines in zip(names, parts, strict=True):
        (folder / name).write_bytes(gzip.compress(b"".join(lines)))
    return dump("wikipedia", *names)
