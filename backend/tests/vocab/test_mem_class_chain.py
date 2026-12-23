"""The class chain of MEM-Schule and the base types the import types by (plan M2 E8/E9): the chain a faithful
extract of the published ontology, the base types from the state classes' table kept apart - a
classification aid the ontology does not entail, never written as FWU's axioms."""

import csv
import json
from pathlib import Path

import pytest
from erzeuge_lp_klassen import HEADER, base_types, build
from erzeuge_schul_lexikon_fwu import CUR, SCHUL, hand_coverage
from erzeuge_schul_lexikon_fwu import build as build_lexicon
from rdflib import OWL, RDF, RDFS, Graph, URIRef

ONTOLOGY = Path(__file__).resolve().parents[3] / "ontology"
LP = "https://w3id.org/lehrplan/ontology/"
BASES = {LP + name for name in (
    "LP_0001015", "LP_0000349", "LP_0000263", "LP_0000332", "LP_0000852", "LP_0030065", "LP_0030325",
)}  # fmt: skip


def source() -> Graph:
    return Graph().parse(ONTOLOGY / "werkzeuge" / "quellen" / "lp.ttl", format="turtle")


def rows() -> list[dict[str, str]]:
    with (ONTOLOGY / "werkzeuge" / "quellen" / "fwu-landesklassen.csv").open(encoding="utf-8") as table:
        return list(csv.DictReader(table, delimiter=";"))


def above(graph: Graph, klass: str) -> set[str]:
    seen: set[str] = set()
    todo = [URIRef(klass)]
    while todo:
        for parent in graph.objects(todo.pop(), RDFS.subClassOf):
            if str(parent) not in seen:
                seen.add(str(parent))
                todo.append(URIRef(str(parent)))
    return seen


def test_the_chain_is_as_its_generator_makes_it_byte_for_byte() -> None:
    # a checkout under core.autocrlf holds the same blob with CRLF: compared as LF
    written = (ONTOLOGY / "mem" / "lp-klassen.ttl").read_bytes().replace(b"\r\n", b"\n")

    assert written == (HEADER + build(source()).serialize(format="turtle")).encode("utf-8")


def test_the_chain_says_nothing_the_ontology_does_not() -> None:
    published = source()

    added = [triple for triple in build(published) if triple not in published]

    assert added == []


def test_a_state_class_reaches_its_base_class_by_the_ontology_s_own_superclasses() -> None:
    # Ziel (SN): a Bereich, as lp.ttl says
    assert LP + "LP_0000349" in above(build(source()), LP + "LP_0030050")


def test_the_base_types_are_the_table_s_byte_for_byte_and_say_what_they_are() -> None:
    written = (ONTOLOGY / "mem" / "grundtypen.json").read_bytes().replace(b"\r\n", b"\n")

    assert written == (json.dumps(base_types(rows()), ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    assert "nicht" in json.loads(written)["hinweis"]  # a classification aid, not entailed by the ontology


def test_every_curricular_state_class_has_a_base_type() -> None:
    types = base_types(rows())["grundtypen"]
    curricular = [row for row in rows() if row["basistyp"].startswith("CE-")]

    assert len(types) == len(curricular) == 429
    assert [row["iri"] for row in curricular if not set(types[row["iri"]]) & BASES] == []


def test_a_base_type_the_table_derives_from_the_chain_the_chain_holds_but_three_standards() -> None:
    # the table and lp.ttl agree, but for three Bista classes the table derives by a chain lp.ttl does not
    # give them (the KMK's are typed by a table of their own, plan M2 E13)
    chain = build(source())

    disagreeing = {
        row["iri"].removeprefix(LP) for row in rows()
        if row["basistyp"].startswith("CE-") and row["herleitung"] == "Oberklassenkette"
        and not set(row["basistyp_iri"].split(" + ")) <= above(chain, row["iri"]) | {row["iri"]}
    }  # fmt: skip

    assert disagreeing == {"LP_0030264", "LP_0000268", "LP_0030265"}


def test_a_base_type_the_chain_holds_is_not_said_to_follow_from_a_function_value() -> None:
    chain = build(source())

    late = [
        row["label"] for row in rows()
        if row["basistyp"].startswith("CE-") and row["herleitung"].startswith("Funktionswert")
        and set(row["basistyp_iri"].split(" + ")) <= above(chain, row["iri"])
    ]  # fmt: skip

    assert late == []


def test_the_table_holds_the_published_state_classes_under_their_labels_and_no_other() -> None:
    chain = build(source())
    classes = {str(each) for each in chain.subjects(RDF.type, OWL.Class)}
    table = {row["iri"]: row["label"] for row in rows()}
    # a state class: labelled "Leitidee (TH)", under one of the seven base classes
    states = {
        klass for klass in classes
        if above(chain, klass) & BASES and any(
            str(label).endswith(")") for label in chain.objects(URIRef(klass), RDFS.label)
        )
    }  # fmt: skip

    assert set(table) - classes == set()
    assert states - set(table) == set()
    assert {
        iri: label for iri, label in table.items()
        if label not in {str(each) for each in chain.objects(URIRef(iri), RDFS.label)}
    } == {}  # fmt: skip


def lexicon() -> Graph:
    return Graph().parse(ONTOLOGY / "profile" / "schule-lexikon-fwu.ttl", format="turtle")


def test_the_state_lexicon_is_as_its_generator_makes_it() -> None:
    made = build_lexicon(rows(), hand_coverage(ONTOLOGY / "profile" / "schule.ttl"))

    assert set(lexicon()) == set(made)


@pytest.mark.parametrize(
    ("klass", "word", "target"),
    [
        ("LP_0000564", "Verweis auf vernetzte Kompetenzen", "Verweis"),
        ("LP_4e0f5fbc_4bc4_4eae_bbf3_3d692ba59a4b", "Verweis auf vernetzte Kompetenzen", "Verweis"),
        ("LP_0000424", "Verweis auf Inhalt", "Verweis"),
        ("LP_0030257", "Verweis auf Inhalt", "Verweis"),
        ("LP_0030322", "Querschnittsaufgabe", "Querschnittsbereich"),
        ("LP_0030323", "Lernausgangslage", "Kompetenzerwartung"),
        ("LP_0030324", "Wahlbereich", "Inhaltsbereich"),  # the hand cue on it is Saxony's
        ("LP_0030029", "Themenfeld", "Inhaltsbereich"),
        ("LP_0030131", "Begegnungssituation", "Kompetenzerwartung"),
        # rc7 calls it "Ziel (SN)": too common a word to tell a Saxon area by, so its former name stays
        ("LP_0030050", "Allgemeines fachliches Ziel", "Inhaltsbereich"),
    ],
)
def test_a_class_new_or_renamed_in_rc7_is_told_by_its_word(klass: str, word: str, target: str) -> None:
    graph = lexicon()
    cue = SCHUL[f"fwu-{klass}"]

    assert [str(each) for each in graph.objects(cue, CUR.surfaceForm)] == [word]
    assert list(graph.objects(cue, CUR.mapsTo)) == [SCHUL[target]]


@pytest.mark.parametrize(
    "klass",
    [
        "LP_0030337",  # Prinzip (TH): a word of any text, no sign of an area
        "LP_0030321",  # Leitidee (TH): the hand cue of schule.ttl holds everywhere
        "LP_0030032", "LP_0030286", "LP_0030291", "LP_0030293", "LP_0030294", "LP_0030296",  # gone in rc7
    ],
)  # fmt: skip
def test_a_class_without_a_word_of_its_own_gets_no_cue(klass: str) -> None:
    assert (SCHUL[f"fwu-{klass}"], None, None) not in lexicon()
