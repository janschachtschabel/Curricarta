"""The fifty sources of the acceptance (tests/test_chain_batch.py) and the server that hands them out: 40
small PDF files, 6 HTML pages, and one each that is gone, forbidden by robots.txt, a scan and too large.
Every word is invented, and each file differs from the others, so that each is a file of its own.

The hosts exist nowhere (``.example``). A worker reaches them through the fetch's own transport and its
check of the address; ``reaching`` alone sends the connection to the server of the test.
"""

import html
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpcore2
import httpx2

from app.conversion.base import Block, Conversion
from app.sources.url_fetch import PinnedBackend, pinned_transport

SCAN = Path(__file__).parents[1] / "conversion" / "fixtures" / "scan.pdf"
MAX_MB = 1  # what the service of the test takes
PUBLIC = "93.184.216.34"
_WINDOWS = "cp1252"
# What becomes of the four no batch can read, by the end of their address
ILL = {
    "weg.pdf": "download_refused",
    "verboten.pdf": "robots_forbidden",
    "scan.pdf": "needs_ocr",
    "gross.pdf": "file_too_large",
}


def lines_of(number: int) -> list[tuple[int, str]]:
    """The curriculum ``number``: the size and the words of each of its lines."""
    return [
        (24, f"Kernlehrplan Physik {number}"),
        (10, f"Dieser Kernlehrplan {number} tritt am 1. August 2019 in Kraft."),
        (16, "Kompetenzen"),
        (10, f"Die Lernenden beschreiben in Versuch {number}, wie Licht sich ausbreitet."),
        (13, "Inhaltsfeld 1: Optik"),
        (10, f"Die Lernenden erklären den Schatten in Versuch {number}."),
        (13, "Inhaltsfeld 2: Akustik"),
        (10, f"Die Lernenden messen den Schall in Versuch {number}."),
        (16, "Leistungsbewertung"),
        (10, f"Die Lernenden beurteilen das Ergebnis von Versuch {number}."),
    ]


def a_pdf(lines: list[tuple[int, str]]) -> bytes:
    """One page with ``lines``, a gap between them; as small as a PDF file with a text layer is."""
    shown, top = [], 780
    for size, words in lines:
        text = words.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        shown.append(f"BT /F1 {size} Tf 60 {top} Td ({text}) Tj ET")
        top -= 3 * size
    content = "\n".join(shown).encode(_WINDOWS)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, places = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % place for place in places)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def a_page(lines: list[tuple[int, str]]) -> bytes:
    body = "\n".join(f'<p title="{size}">{html.escape(words)}</p>' for size, words in lines)
    return f"<!DOCTYPE html><html><head><title>Lehrplan</title></head><body>{body}</body></html>".encode()


def page_read(path: Path, engine: str, max_pages: int) -> Conversion:
    """In Docling's place, which is not installed where these tests run: the paragraphs of ``a_page``."""
    found = re.findall(r'<p title="(\d+)">(.*?)</p>', path.read_text(encoding="utf-8"))
    blocks = tuple(
        Block(
            id=f"p1-b{number}",
            page=1,
            kind="text",
            text=html.unescape(words),
            bbox=None,
            font_size=float(size),
            bold=False,
            italic=False,
        )
        for number, (size, words) in enumerate(found, start=1)
    )
    return Conversion(engine=engine, engine_version="1", pages=1, printed_pages=(None,), blocks=blocks)


def the_sources(pdfs: int, pages: int, *, ill: bool = True) -> dict[str, tuple[str, bytes]]:
    """Address without its scheme -> media type and bytes, in the order of the batch: those that end ill stand
    among the others. What is not to be had, or not to be asked, has no bytes."""
    files = {
        f"land{number % 5}.example/lp{number}.pdf": ("application/pdf", a_pdf(lines_of(number)))
        for number in range(1, pdfs + 1)
    }
    if ill:
        files |= {
            "land0.example/weg.pdf": ("", b""),
            "zu.example/verboten.pdf": ("", b""),
            "land1.example/scan.pdf": ("application/pdf", SCAN.read_bytes()),
            "land2.example/gross.pdf": ("application/pdf", b"%PDF-1.4\n" + b"0" * (MAX_MB << 20)),
        }
    return files | {
        f"land{number % 5}.example/lp{number}.html": ("text/html; charset=utf-8", a_page(lines_of(number)))
        for number in range(pdfs + 1, pdfs + pages + 1)
    }


@contextmanager
def serving(files: dict[str, tuple[str, bytes]]) -> Iterator[tuple[int, list[str]]]:
    """A server of the test with ``files``: its port, and every address asked of it."""
    asked: list[str] = []

    class Answers(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            address = f"{self.headers['Host']}{self.path}"
            asked.append(address)
            kind, body = files.get(address, ("", b""))
            if address == "zu.example/robots.txt":
                kind, body = "text/plain", b"User-agent: *\nDisallow: /\n"
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", kind or "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with suppress(ConnectionError):  # too large: the reader left
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, asked
    finally:
        server.shutdown()
        server.server_close()
        thread.join(10)


def reaching(port: int) -> httpx2.AsyncBaseTransport:
    """The fetch's transport: every host has a public address, and the connection leads to ``port`` here."""

    class Here(httpcore2.AnyIOBackend):
        async def connect_tcp(self, host: str, _port: int, **options: Any) -> httpcore2.AsyncNetworkStream:  # type: ignore[override]
            assert host == PUBLIC
            return await super().connect_tcp("127.0.0.1", port, **options)

    return pinned_transport(PinnedBackend(lambda _host: [PUBLIC], Here()))
