"""That a new text of a document cannot be told to others by oversight (plan M4v A2): each is classed in
tests/wording_fields.py, and whoever reads rows says for whom."""

import ast
import re
from pathlib import Path

import psycopg
import pytest

from app.api.app import create_app
from tests.answer_models import text_fields
from tests.api.test_documents import url
from tests.support import make_settings
from tests.wording_fields import STRUCTURE, WORDING, WORKING_STATE

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared


# where the service itself reads a document's rows, all of them: what is reckoned of them reaches nobody
# by it, or the editors and the owner alone, whose right to it the route has asked
THE_SERVICE_READS = {
    # the links an editor's choice is held against, under the locks
    "app.db.occupation_choice.choose_occupation",
    "app.db.search_judgements.judgements",  # the quality reports, given to who runs the command
    "app.db.search_judgements.verbs_without_lemma",
    # the job that links a document's occupations; _answers also gives GET .../occupations/open its list,
    # whose route asks editors_only and editable_content (app/api/occupations.py)
    "app.pipeline.n1_occupation._answers",
    "app.pipeline.n1_occupation.link_occupations",
    "app.pipeline.x5_stage._checked",  # X5, which checks the graph of the whole document
}
# where a reader is made: of the caller's own account and roles, or of nobody's rights. One made elsewhere
# with sees_all would be the service under another name
READERS_ARE_MADE = {
    "app.api.source_content.reader",
    "app.api.source_content.viewer",  # who sees it, not what is told
    # the measure of the map's queries: of an empty database it fills with invented curricula, no other
    "app.db.measure_map._asking",
    "app.db.source_queries",  # SERVICE
    "app.db.source_queries.any_other",  # what a file made for others is read as: no rights at all
}
_QUERY = re.compile(r"\b(SELECT|INSERT|UPDATE)\b")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_HOLDERS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
TEXT_COLUMNS = """
SELECT c.table_name || '.' || c.column_name FROM information_schema.columns c
WHERE c.table_schema = 'public' AND (
    c.data_type IN ('text', 'jsonb', 'tsvector') OR c.udt_name = '_text') AND (
    c.table_name IN ('document', 'document_block', 'conversion', 'variant') OR EXISTS (
        SELECT FROM information_schema.columns o
        WHERE o.table_schema = 'public' AND o.table_name = c.table_name AND o.column_name = 'document_id'
    )
)
"""


def test_every_text_told_to_others_is_classed() -> None:
    fields = text_fields(create_app(make_settings()))
    classed = {
        name for name in WORDING | STRUCTURE | WORKING_STATE if name[0].isupper() or name.count(".") > 1
    }

    assert sorted(fields - classed) == [], "say what they are in tests/wording_fields.py"
    assert sorted(classed - fields) == []


def test_every_text_column_of_a_document_is_classed(url: str) -> None:
    with psycopg.connect(url) as connection:
        columns = {name for (name,) in connection.execute(TEXT_COLUMNS)}
    classed = {
        name for name in WORDING | STRUCTURE | WORKING_STATE if name[0].islower() and name.count(".") == 1
    }

    assert sorted(columns - classed) == [], "say what they are in tests/wording_fields.py"
    assert sorted(classed - columns) == []


def test_who_reads_is_never_left_out() -> None:
    """A reader that went without saying would be told everything: whoever asks for rows names one, and where
    that is the service itself, the place is one of ``THE_SERVICE_READS`` - no route, nor what answers one."""
    defaults, named = [], set()
    for path in Path("app").rglob("*.py"):
        module = path.with_suffix("").as_posix().replace("/", ".")
        for part in ast.parse(path.read_text("utf-8")).body:
            inside = f"{module}.{part.name}" if isinstance(part, _HOLDERS) else module
            for node in ast.walk(part):
                if isinstance(node, _FUNCTIONS) and _reader_with_a_default(node.args):
                    defaults.append(f"{inside}:{node.lineno}")
                if _says(node, "SERVICE"):
                    named.add(inside)

    assert defaults == [], "a reader has no default"
    assert named == THE_SERVICE_READS


def test_a_reader_is_made_in_few_places() -> None:
    """Each ``Reader(...)``, by any name it is imported under, each copy of one with other rights, and
    whatever else is called with ``sees_all``."""
    made = set()
    for path in Path("app").rglob("*.py"):
        module = path.with_suffix("").as_posix().replace("/", ".")
        for part in ast.parse(path.read_text("utf-8")).body:
            inside = f"{module}.{part.name}" if isinstance(part, _HOLDERS) else module
            for node in ast.walk(part):
                if _makes_a_reader(node) or (
                    isinstance(node, ast.alias) and node.name == "Reader" and node.asname
                ):
                    made.add(inside)

    assert made == READERS_ARE_MADE


def test_nothing_reads_the_document_s_copy_of_the_rights() -> None:
    """The entry's are asked (app/db/access.py, ``WORDING``): the copy is of the day the document was made. It
    is written there, and carried on by a draft's copy, which reads the row it is made of whole."""
    written = {"app/db/documents.py", "app/db/draft_copy.py"}
    readers, unnamed = set(), set()
    for path in Path("app").rglob("*.py"):
        said, unsaid = _of_the_copy(path.read_text("utf-8"))
        if said:
            readers.add(path.as_posix())
        if unsaid:
            unnamed.add(path.as_posix())

    assert readers == set()
    assert unnamed == written


@pytest.mark.parametrize("source", [
    # as app/db/documents.py had it, no query by itself
    '_COLUMNS = """d.id, d.iri, d.rights_status, d.title"""',
    'f"SELECT {IDS}, d.rights_status FROM document d"',
])  # fmt: skip
def test_the_copy_of_the_rights_is_found_in_a_part_of_a_query(source: str) -> None:
    assert _of_the_copy(source) == (True, False)


def _of_the_copy(source: str) -> tuple[bool, bool]:
    """Whether a text in ``source`` names the document's rights status as ``d.rights_status``, and whether a
    query of the document names it by no table."""
    named = unnamed = False
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            # in any text: the columns of a query may stand by themselves
            named |= re.search(r"\bd\.rights_status\b", node.value) is not None
            # of no table by its name: it is the document's wherever the query is of one
            unnamed |= bool(
                _QUERY.search(node.value)
                and re.search(r"(?<![.\w])(?<!AS )rights_status\b", node.value)
                and re.search(r"\b(FROM|INTO|UPDATE|JOIN) document\b", node.value)
            )
    return named, unnamed


def _makes_a_reader(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
    return called == "Reader" or any(given.arg == "sees_all" for given in node.keywords)


def _reader_with_a_default(given: ast.arguments) -> bool:
    ahead = [*given.posonlyargs, *given.args]
    late = ahead[len(ahead) - len(given.defaults) :]
    late += [
        each for each, value in zip(given.kwonlyargs, given.kw_defaults, strict=True) if value is not None
    ]
    return any(
        each.arg == "reader"
        or (each.annotation is not None and "Reader" in ast.unparse(each.annotation).split())
        for each in late
    )


def _says(node: ast.AST, name: str) -> bool:
    """By itself, by its module, or imported under another name."""
    return (
        (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id == name)
        or (isinstance(node, ast.Attribute) and node.attr == name)
        or (isinstance(node, ast.alias) and node.name == name and node.asname is not None)
    )


def test_a_text_is_classed_once() -> None:
    assert not (WORDING & STRUCTURE or WORDING & WORKING_STATE or STRUCTURE & WORKING_STATE)
