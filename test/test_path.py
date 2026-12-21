from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING, Union

import pytest

from rdflib import RDF, RDFS, BNode, Graph, Literal, URIRef, paths
from rdflib.collection import Collection
from rdflib.namespace import DCAT, DCTERMS
from rdflib.paths import (
    AlternativePath,
    InvPath,
    MulPath,
    NegatedPath,
    OneOrMore,
    Path,
    SequencePath,
    ZeroOrMore,
    ZeroOrOne,
)
from rdflib.term import Node

if TYPE_CHECKING:
    from rdflib._type_checking import _MulPathMod

g = Graph()
nsm = g.namespace_manager


@pytest.mark.parametrize(
    "path, no_nsm, with_nsm",
    [
        (~RDF.type, f"^<{RDF.type}>", "^rdf:type"),
        (
            RDF.type / RDFS.subClassOf,
            f"<{RDF.type}>/<{RDFS.subClassOf}>",
            "rdf:type/rdfs:subClassOf",
        ),
        (
            RDF.type | RDFS.subClassOf,
            f"<{RDF.type}>|<{RDFS.subClassOf}>",
            "rdf:type|rdfs:subClassOf",
        ),
        (-RDF.type, f"!(<{RDF.type}>)", "!(rdf:type)"),
        # type errors: Unsupported operand types for * ("URIRef" and "str")
        # note on type errors: The operator is defined but in an odd place
        (
            RDFS.subClassOf * ZeroOrMore,  # type: ignore[operator]
            f"<{RDFS.subClassOf}>*",
            "rdfs:subClassOf*",
        ),
        (
            RDFS.subClassOf * OneOrMore,  # type: ignore[operator]
            f"<{RDFS.subClassOf}>+",
            "rdfs:subClassOf+",
        ),
        (
            RDFS.subClassOf * ZeroOrOne,  # type: ignore[operator]
            f"<{RDFS.subClassOf}>?",
            "rdfs:subClassOf?",
        ),
        (
            RDF.type / MulPath(RDFS.subClassOf, "*"),
            f"<{RDF.type}>/<{RDFS.subClassOf}>*",
            "rdf:type/rdfs:subClassOf*",
        ),
        (
            RDF.type / ((SequencePath(RDFS.subClassOf)) * "*"),
            f"<{RDF.type}>/<{RDFS.subClassOf}>*",
            "rdf:type/rdfs:subClassOf*",
        ),
        (
            RDF.type / RDFS.subClassOf * "*",
            f"(<{RDF.type}>/<{RDFS.subClassOf}>)*",
            "(rdf:type/rdfs:subClassOf)*",
        ),
        (
            -(RDF.type | RDFS.subClassOf),
            f"!(<{RDF.type}>|<{RDFS.subClassOf}>)",
            "!(rdf:type|rdfs:subClassOf)",
        ),
        (
            -(RDF.type | ((SequencePath(RDFS.subClassOf)) * "*")),
            f"!(<{RDF.type}>|<{RDFS.subClassOf}>*)",
            "!(rdf:type|rdfs:subClassOf*)",
        ),
        (
            SequencePath(RDFS.subClassOf),
            f"<{RDFS.subClassOf}>",
            "rdfs:subClassOf",
        ),
        (
            AlternativePath(RDFS.subClassOf),
            f"<{RDFS.subClassOf}>",
            "rdfs:subClassOf",
        ),
    ],
)
def test_paths_n3(
    path: Union[InvPath, SequencePath, AlternativePath, MulPath, NegatedPath],
    no_nsm: str,
    with_nsm: str,
) -> None:
    logging.debug("path = %s", path)
    assert path.n3() == no_nsm
    assert path.n3(nsm) == with_nsm


def test_mulpath_n3():
    uri = "http://example.com/foo"
    n3 = (URIRef(uri) * ZeroOrMore).n3()
    assert n3 == "<" + uri + ">*"


@pytest.mark.parametrize(
    ["lhs", "rhs"],
    [
        (DCTERMS.temporal / DCAT.endDate, DCTERMS.temporal / DCAT.endDate),
        (SequencePath(DCTERMS.temporal, DCAT.endDate), DCTERMS.temporal / DCAT.endDate),
    ],
)
def test_eq(lhs: Path, rhs: Path) -> None:
    logging.debug("lhs = %s/%r, rhs = %s/%r", type(lhs), lhs, type(rhs), rhs)
    assert lhs == rhs


@pytest.mark.parametrize(
    ["lhs", "rhs"],
    [
        (DCTERMS.temporal / DCAT.endDate, DCTERMS.temporal / DCAT.endDate),
        (SequencePath(DCTERMS.temporal, DCAT.endDate), DCTERMS.temporal / DCAT.endDate),
    ],
)
def test_hash(lhs: Path, rhs: Path) -> None:
    logging.debug("lhs = %s/%r, rhs = %s/%r", type(lhs), lhs, type(rhs), rhs)
    assert hash(lhs) == hash(rhs)


@pytest.mark.parametrize(
    ["insert_path", "check_path"],
    [
        (DCTERMS.temporal / DCAT.endDate, DCTERMS.temporal / DCAT.endDate),
        (SequencePath(DCTERMS.temporal, DCAT.endDate), DCTERMS.temporal / DCAT.endDate),
    ],
)
def test_dict_key(insert_path: Path, check_path: Path) -> None:
    d = {insert_path: "foo"}
    assert d[check_path] == "foo"


@pytest.mark.parametrize("mod", ["*", "+"])
def test_mul_path_on_chain_longer_than_recursion_limit(mod: _MulPathMod) -> None:
    # https://github.com/RDFLib/rdflib/issues/1967
    length = sys.getrecursionlimit() + 100
    p = URIRef("urn:p")
    nodes = [URIRef(f"urn:n{i}") for i in range(length + 1)]
    g = Graph()
    for a, b in zip(nodes, nodes[1:]):
        g.add((a, p, b))
    expected = length + 1 if mod == "*" else length

    forward = list(MulPath(p, mod).eval(g, nodes[0]))
    assert len(forward) == expected
    assert forward[-1] == (nodes[0], nodes[-1])

    backward = list(MulPath(p, mod).eval(g, None, nodes[-1]))
    assert len(backward) == expected
    assert backward[-1] == (nodes[0], nodes[-1])


def test_sparql_list_items_longer_than_recursion_limit() -> None:
    # https://github.com/RDFLib/rdflib/issues/1967
    items: list[Node] = [Literal(i) for i in range(sys.getrecursionlimit() + 100)]
    g = Graph()
    head = BNode()
    Collection(g, head, items)
    g.add((URIRef("urn:list"), URIRef("urn:items"), head))
    result = g.query(
        "SELECT ?item { <urn:list> <urn:items>/rdf:rest*/rdf:first ?item }"
    )
    assert {row[0] for row in result} == set(items)  # type: ignore[index]


def test_eval_path_replaces_legacy_alias() -> None:
    graph = Graph()
    subject, intermediate, target = BNode(), BNode(), BNode()
    graph.add((subject, RDF.type, intermediate))
    graph.add((intermediate, RDFS.subClassOf, target))

    assert not hasattr(paths, "evalPath")
    path = RDF.type / RDFS.subClassOf
    assert list(paths.eval_path(graph, (subject, path, None))) == [(subject, target)]
