"""The versions of the Kern builders and of X5's check (plan M3a): KERN_GRAPH_VERSION, which X5 records
with each check (app/db/runs.py) - the graph the builder writes and how X5 validates it -, and KERN_EXPORT,
which names the kept exports (app/exports/kern_export.py); beside them GATE_VERSION, the MEM export's gate's
(app/exports/mem_gate.py). Each is pinned to a digest of what decides what it versions - the modules' syntax
trees, without docstrings, comments and the version's own line; for the graph's version also the shape files
and model files X5 validates by and the pinned pyshacl's version -, so a change of what is written or checked
without a new version turns a test here red.

A red test here: bump the version beside the builder, then pin the new digest under the new version.
Never pin a version again: its checks (X5) and its kept files stand for the old source. A change of the
check alone - a shape, a vocabulary, pyshacl, any line of shacl_child.py, its logging too - is a new graph
version as well: every draft is owed a check anew, and the kept exports' fingerprint (kern_export.py)
moves, so a frozen file is built anew and says it was checked under the old version, built with the new,
though its graph is the same. The syntax tree is Python's own, so a new minor version of Python may change
every digest at once without a change of the source: then pin the digests anew under the versions they
stand for.
"""

import ast
import hashlib
import inspect
import shutil
import sys
from importlib.metadata import version
from pathlib import Path
from types import ModuleType

import pytest

from app.db import access, assessment_rows, placement_rows, rule_rows, value_rows
from app.exports import (
    kern_assessments,
    kern_child,
    kern_naming,
    kern_others,
    kern_placements,
    kern_rdf,
    kern_rows,
    kern_rules,
    kern_scope,
    kern_values,
    mem_gate,
)
from app.exports.kern_child import KERN_EXPORT
from app.exports.kern_others import KERN_OTHERS
from app.exports.kern_rdf import KERN_GRAPH_VERSION
from app.pipeline import shacl_child
from app.pipeline.shacl_child import MEM_MODEL, MEM_SHAPE_FILES, SHAPE_FILES, model_paths
from app.sources.mem import iris
from app.vocab.loader import MODEL_DIRS

# what the graph X5 checks is made of: the rows read, and the triples written of them - of the values too
# (the rows read for the file's head count too: a column read for it alone is a new version as well)
# value_rows: how the values are read; kern_scope: a specification's applicability (plan M3a H1); rule_rows,
# kern_rules: how the rules are read and written (plan M3a I)
# shacl_child: how X5 validates the graph - the version X5 records says what was checked, and a check by
# another validator is another check (a draft checked while every value's vocabulary went unchecked, audit
# 2026-11-14, is owed one); beside it the files and the checker it validates by (check_digest). Not held:
# rdflib and owlrl, on which pyshacl runs (the kept exports' fingerprint holds rdflib's version)
# assessment_rows, kern_assessments: the assessments read and stated (plan M3a J)
# placement_rows, kern_placements: the placements read and stated (plan M3a K)
# access: which rows and wordings the readers above are told - the service all (plan M4v A2)
# kern_naming: the draft naming, which X5's findings are read back by; iris: what becomes an IRI and what a
# literal (storable_iri)
GRAPH_MODULES = (
    kern_rows, value_rows, kern_rdf, kern_values, kern_scope, shacl_child, rule_rows, kern_rules,
    assessment_rows, kern_assessments, placement_rows, kern_placements, access,
    kern_naming, iris,
)  # fmt: skip
ONTOLOGY = Path(__file__).resolve().parents[3] / "ontology"
GRAPH_DIGESTS = {
    1: "c7e87a404943270f9d32ad0fb8788b4132fe809bed8833d9a2cbc5b94163f515",
    2: "8f9b27919fa004d4e2fc31c6796476430409a883523bead68d836dbd9f0850ad",  # the values (plan M3a F1)
    3: "a6d616c76fe83efc1b11e899dff686ef4f3f85dec580ff830e010e538941945e",  # applicability (plan M3a H1)
    # the check beside the graph: the validator, its shape and model files, pyshacl (check_digest); it
    # checks a value's vocabulary and the blank nodes (audit 2026-11-14)
    4: "6dbfbedd032e339397787aef67489b09861a13d59efa4f2fbfca48326e4348ac",
    5: "da1497e0c0852006704316af78a65a1c146cf11500ac10907b00bf4245b0ad36",  # rules (plan M3a I)
    6: "35cec87d049670dbbf7df1e650ed49256f9129a339f0919bcf72a1bee5306ec9",  # assessments (plan M3a J)
    7: "2749dd35ea5938f25354d829fe3dda5fd189e3e53cb4764d1470cca2423f5a1c",  # placements (plan M3a K)
    8: "d896b308f62427eca3656f722ca498dc66710846add3f76bfda7aeb005ca000e",  # rejected ones out (plan M3a L)
    # the shapes' queries bind $this first, a set reads its holder's values alone (plan M3a L)
    9: "1e34c5cce823cf682e640a2ad3d280e3b6c0e8536313ac03c72e9de635aaf819",
    # what the graph leaves out is asked in one place (plan M3a L)
    10: "ea26e1641097037d1c86b355d98ecdcff142d5fc5beab88947e9f7f38a889951",
    # no change of the Kern check: the module names the MEM shapes too, and two came with 1.0.0rc7
    11: "243b64b7e4ebfb69a5aa9c6dff7aa7ba00dd61408989e9897338c979b72f64ad",
    # no change of X5's graph: its rows are read as its reader is told them, the service all (plan M4v A2, A3,
    # A6). 12 is on no main and in no installation yet - main has 11 - and is taken once for the whole of the
    # plan's group A: its later tasks pin their digest here again, in place of this one, until 12 is merged
    12: "3c13973f5a618bb8d105aa70a3c3de0539233cb94bd185a9ab6b264d601de4f7",
    # no change of X5's graph: the rule for one reader's rows is also written for many documents, and the
    # nodes shown tell their depth (plan M4 A1, A3)
    13: "b4966c5df7bddb7c023a5173d48dbe0e448b3288d6078517413d46bf2d945541",
}
# what the kept file is made of beside the graph: its head, its blank nodes' labels, the frozen naming
EXPORT_DIGESTS = {
    "kern-ttl/1": "27e298e01744e2298e4e59681718e411f5f7991335462d7042896437966ae011",
    "kern-ttl/2": "d2653ec27b33ba77eb8c4315c016d581d03aee1b2d367b96206cf60640703840",  # the graph's version
    "kern-ttl/3": "7b86aae1ff4c6ada4205560198ce783cb6d53302e7a4c70ce939927584ae423e",  # value kinds
    "kern-ttl/4": "89c8fb757df5f3c45dcd26bc6e095ba51904fe10152a00ec26e9c7e1a94332d1",  # contexts
    "kern-ttl/5": "6e4da7a2e72c3b406d16824ededcdf2079d9ab7c954a2558b35b17d419efee04",  # rules named by IRI
    "kern-ttl/6": "b4f86ca5b266acd78b682f4ff63ff58cd5a34c90d6b72695878a6f38c6b7ab18",  # assessments by IRI
    "kern-ttl/7": "a81ac0f3f1d452ac61738f42886cef14f4d111771969c0273c330314fc2a2dce",  # placements by IRI
    "kern-ttl/8": "496698ee04f6133e27e0b434932bd0c93f66eff19afc52438376d585fea90e9b",  # one list of kinds
}
# what the MEM export's gate refuses by: the gate, the check in its child - the Kern check's too, whose change
# is one of both - and the MEM shapes over their model (the pinned pyshacl's version is a part of the MEM
# export's fingerprint on its own, app/exports/mem_export.py)
GATE_DIGESTS = {
    "mem-gate/2": "3c8cade260f891b8467cd60546f036e36645b8c4146b2130f062995906455c69",
    # the shapes and class chain of the Lehrplan Ontology 1.0.0rc7
    "mem-gate/3": "35dd17b811a37eebec0f4fe80f9d36e59e8ed2f84090286f393a1ddaa2e9c9ac",
}
# what the kept file for others adds to both (plan M4v A3)
OTHERS_DIGESTS = {"kern-others-ttl/1": "a886f81714a8da18453d68a56d6c0440dba9f42ce76a82884f5ad2108a6f3497"}
_VERSIONS = frozenset({"KERN_GRAPH_VERSION", "KERN_EXPORT", "KERN_OTHERS", "GATE_VERSION"})


def source_digest(*modules: ModuleType) -> str:
    """The digest of the modules' syntax trees, without docstrings and without the versions' lines."""
    return tree_digest(*map(inspect.getsource, modules))


def check_digest() -> str:
    """The digest of the graph's modules, the files X5 validates by - the shape files and the model files it
    loads, line ends as git keeps them - and the pinned pyshacl's version, as the MEM gate's fingerprint
    holds its own (app/exports/mem_export.py)."""
    digest = hashlib.sha256(source_digest(*GRAPH_MODULES).encode())
    digest.update(b"\x00" + version("pyshacl").encode())
    names = {path.relative_to(ONTOLOGY).as_posix() for path in model_paths(ONTOLOGY)} | set(SHAPE_FILES)
    digest.update(files_digest(names))
    return digest.hexdigest()


def gate_digest() -> str:
    """The digest of what the MEM export's gate refuses by, as GATE_DIGESTS says."""
    digest = hashlib.sha256(source_digest(mem_gate, shacl_child).encode())
    digest.update(files_digest({*MEM_SHAPE_FILES, MEM_MODEL}))
    return digest.hexdigest()


def files_digest(names: set[str]) -> bytes:
    """The digest of the ontology's files of these names, line ends as git keeps them."""
    digest = hashlib.sha256()
    for name in sorted(names):  # by name, as on every system (a Windows path sorts without case)
        digest.update(b"\x00" + name.encode() + b"\x00")
        digest.update((ONTOLOGY / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.digest()


def tree_digest(*sources: str) -> str:
    """The digest of the sources' syntax trees, as ``source_digest`` says."""
    digest = hashlib.sha256()
    for source in sources:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                first = node.body[0] if node.body else None
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    node.body = node.body[1:] or [ast.Pass()]
        tree.body = [statement for statement in tree.body if not _versions(statement)]
        digest.update(ast.dump(tree).encode())
    return digest.hexdigest()


def _versions(statement: ast.stmt) -> bool:
    targets = statement.targets if isinstance(statement, ast.Assign) else []
    return any(isinstance(target, ast.Name) and target.id in _VERSIONS for target in targets)


def test_the_graph_s_version_names_the_builder_and_the_check_x5_records() -> None:
    assert max(GRAPH_DIGESTS) == KERN_GRAPH_VERSION
    assert check_digest() == GRAPH_DIGESTS[KERN_GRAPH_VERSION]


def test_the_mem_gate_s_version_names_the_gate_and_the_check_in_its_child() -> None:
    assert list(GATE_DIGESTS)[-1] == mem_gate.GATE_VERSION
    assert gate_digest() == GATE_DIGESTS[mem_gate.GATE_VERSION]


def test_another_pyshacl_or_another_shape_file_is_another_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = sys.modules[__name__]
    pinned = check_digest()
    with monkeypatch.context() as patched:
        patched.setattr(here, "version", lambda _: "0.0.0")
        other_checker = check_digest()
    for folder in MODEL_DIRS:
        shutil.copytree(ONTOLOGY / folder, tmp_path / folder)
    monkeypatch.setattr(here, "ONTOLOGY", tmp_path)
    assert check_digest() == pinned  # the copy is no change
    shapes = tmp_path / SHAPE_FILES[0]
    shapes.write_bytes(shapes.read_bytes() + b"\n# changed\n")

    assert pinned not in {other_checker, check_digest()}


def test_the_export_s_version_names_what_the_kept_file_adds_to_the_graph() -> None:
    assert list(EXPORT_DIGESTS)[-1] == KERN_EXPORT
    assert source_digest(kern_child, kern_naming) == EXPORT_DIGESTS[KERN_EXPORT]


def test_the_others_version_names_what_their_kept_file_adds_to_the_graph() -> None:
    assert list(OTHERS_DIGESTS)[-1] == KERN_OTHERS
    assert source_digest(kern_others) == OTHERS_DIGESTS[KERN_OTHERS]


def test_a_docstring_or_a_comment_is_no_change_of_what_is_written() -> None:
    plain = "X = 1\n\n\ndef made():\n    return X\n"
    told = '"""A module."""\n\nX = 1  # one\n\n\ndef made():\n    """One."""\n    return X\n'
    other = "X = 2\n\n\ndef made():\n    return X\n"

    assert tree_digest(plain) == tree_digest(told) != tree_digest(other)
