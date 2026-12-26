"""No reading route tells a third party a wording that is not cleared (plan M4v A6): every GET route of the
app (tests/third_party.py), asked as an account that has no part in the document and as a visitor, about a
published document with a mark in every field of its wording (tests/published_document.py), the service set as
open as it can be. What each has to answer is held there too - else a refusal would prove as much as an
answer -, and the same walk over an official wording finds every mark."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.core.storage import FileSystemStorage
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from tests.answer_models import SEARCH, text_fields, told
from tests.api.reading import HIDDEN_WORDS, rights
from tests.api.test_documents import an_account, url
from tests.filled_document import UNTOLD
from tests.published_document import MARK, STEMS, published_document
from tests.reading_routes import DOCUMENT
from tests.third_party import (
    CONCEPTS,
    KERN,
    NODE,
    NOTHING_FOUND,
    SOURCE,
    STATEMENT,
    Answer,
    ask,
    asks_for_hidden_rows,
    expected,
    names_its_row,
    searched_by,
    statuses,
    walk,
    wide_open,
)
from tests.wording_fields import WORDING

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared
# where each column's marks are told once the wording is official
PAGES = {
    "statement": f"{DOCUMENT}/tree", "anchor": f"{DOCUMENT}/tree", "frame_part": f"{DOCUMENT}/rules",
    "assessment": f"{DOCUMENT}/assessments", "specification": f"{DOCUMENT}/specifications",
    "applicability_context": f"{DOCUMENT}/specifications", "decomposition": STATEMENT,
    "concept_link": STATEMENT, "occupation_link": f"{DOCUMENT}/occupations",
    "document_block": f"{DOCUMENT}/blocks?page", "source_file": f"{SOURCE}/file",
}  # fmt: skip
CONTENT = {"statement", "anchor", "frame_part", "assessment", "applicability_context"}
# of the content's columns those the core has no property for
NOT_IN_THE_FILE = {"applicability_context.institution_text", "applicability_context.target_group_text"}


@pytest.fixture(autouse=True)
def as_many_searches_as_it_takes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.search.PER_MINUTE", 1000)


def found_in(answers: dict[str, Answer], words: list[str]) -> dict[str, list[str]]:
    """The answers that say one of ``words``, with those they say."""
    return {asked: said for asked, answer in answers.items() if (said := answer.names(words))}


@pytest.mark.parametrize(
    ("status", "verbatim", "private"),
    [("unklar", "full", False), ("geschuetzt", "full", False), ("amtlich", "quote", False),
     ("amtlich", "hidden", False), ("unklar", "full", True), ("amtlich", "hidden", True)],
)  # fmt: skip
def test_no_reading_route_tells_a_third_party_a_hidden_wording(
    url: str, tmp_path: Path, status: str, verbatim: str, private: bool
) -> None:
    made = published_document(url, FileSystemStorage(tmp_path), private=private)
    values, stranger = dict(made.values), an_account(url, "Fremd")[1]
    # what was told while the wording was cleared lies in the store and is not given out from there
    rights(url, made.whole, "amtlich")
    with wide_open(url, tmp_path) as client:
        assert ask(client, KERN, values, stranger).names([MARK]) == [MARK]
    rights(url, made.whole, status)

    with wide_open(url, tmp_path, verbatim) as client:
        answers = [walk(client, values, header) for header in (stranger, {})]
        asks_for_hidden_rows(made, client, stranger)
        # nor does a search by its words say that they are there
        asked_for = values | {"q": next(m.text for m in made.marks if m.column == "statement.verbatim")}
        found = {asked: ask(client, asked, asked_for, stranger).body for asked in NOTHING_FOUND}
        unknown = replace(made.marks[0], text="Quastenflosser")
        searched = searched_by(client, [unknown, *made.marks], stranger)

    assert found == NOTHING_FOUND
    assert {answer.said for answer in searched.values()} == {searched[unknown].said}
    assert searched[unknown].status == "200"
    assert (searched[unknown].body["documents"], searched[unknown].body["searched_titles"]) == ([], 1)
    # by a part of it too, and in capitals or not: a wording cut short is one, and one that was folded
    words = [MARK, UNTOLD, *HIDDEN_WORDS, *(mark.text for mark in made.marks), *made.untold()]
    for who, given in enumerate(answers):
        assert found_in(given, words) == {}
        assert statuses(given) == expected(who, cleared=False, private=private)
    names_its_row(made, answers[0])


@pytest.mark.parametrize("private", [False, True], ids=["of no account", "private"])
def test_an_official_wording_is_told(url: str, tmp_path: Path, private: bool) -> None:
    """The walk above finds what there is to find: every mark is told, each on its route - but the file of a
    private entry, whose document is published, and what is not the document's."""
    made = published_document(url, FileSystemStorage(tmp_path), private=private)
    rights(url, made.whole, "amtlich")
    stranger = an_account(url, "Fremd")[1]
    with wide_open(url, tmp_path) as client:
        others, visitors = (walk(client, dict(made.values), header) for header in (stranger, {}))
        asks_for_hidden_rows(made, client, stranger)
        searched = searched_by(client, made.marks, stranger)
        app: Any = client.app

    assert statuses(others) == expected(0, cleared=True, private=private)
    assert statuses(visitors) == expected(1, cleared=True, private=private)
    names_its_row(made, others)

    # a mark in every column of the wording, on a confirmed row and on a proposed one where the row has a
    # status, and what is told of the interpretation on a confirmed one
    marked = {".".join(mark.column.split(".")[:2]) for mark in made.marks}
    assert marked == {name for name in WORDING if name.islower()} | {"source_file"}
    for column in marked:
        on = {mark.status for mark in made.marks if mark.column.startswith(column) and mark.told}
        if column.partition(".")[0] in CONTENT:
            assert on == {CONFIRMED, PROPOSED}, column

    for mark in made.marks:
        table = mark.column.partition(".")[0]
        page = NODE if mark.row == "link of the node" else PAGES.get(table, KERN)
        files = {KERN: table in {*CONTENT, "specification"} and mark.column not in NOT_IN_THE_FILE,
                 CONCEPTS: table == "decomposition"}  # fmt: skip
        if made.told(mark):
            assert mark.text in others[page].said, (mark, page)
            assert [
                path for path, holds in files.items() if holds and mark.text not in others[path].said
            ] == [], mark
        else:
            assert [asked for asked, answer in others.items() if answer.names([mark.text])] == [], mark
    # the search finds each text of a statement that is told, and shows it; of anything else nothing
    for mark, answer in searched.items():
        excerpts = told(app, SEARCH, answer.body).get("ExcerptPieceOut.text", [])
        if mark.column == STEMS:  # the section is found by it, and it is shown nowhere
            assert answer.body["documents"] and mark.text not in answer.said
            continue
        if made.told(mark) and mark.column.startswith("statement.") and mark.column != "statement.text_hash":
            assert mark.column in "".join(excerpts), mark  # its words, though the last may be cut off
        else:
            assert not excerpts, mark
        assert bool(answer.body["documents"]) == bool(excerpts), mark
    assert found_in(others, [UNTOLD, *HIDDEN_WORDS, *made.untold()]) == {}
    assert found_in(visitors, [UNTOLD, *HIDDEN_WORDS, *made.untold()]) == {}
    # a visitor reads the content of an entry of no account alone
    assert found_in(visitors, [MARK]).keys() == (set() if private else {
        f"{SOURCE}/file", f"{SOURCE}/conversion/blocks?page",
        f"{SOURCE}/conversion/blocks?page&engine=pdfplumber",
    })  # fmt: skip

    # and in every field of the answers that is wording
    found = set()
    for asked in {*PAGES.values(), NODE} - {f"{SOURCE}/file"}:
        for field, values in told(app, asked.partition("?")[0], others[asked].body).items():
            if any(mark.text in str(values) for mark in made.marks):
                found.add(field)
    found.add("ExcerptPieceOut.text")  # above
    assert sorted(WORDING & text_fields(app) - found) == []
