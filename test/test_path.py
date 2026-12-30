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


_P, _Q = URIRef("urn:p"), URIRef("urn:q")


@pytest.mark.parametrize("node", [Literal(0), Literal(""), Literal(False)])
@pytest.mark.parametrize(
    ["path", "zero_length"],
    [(_P * OneOrMore, False), (_P * ZeroOrMore, True), (_P * ZeroOrOne, True)],
)
def test_mul_path_to_falsy_literal(
    path: MulPath, zero_length: bool, node: Literal
) -> None:
    """A literal such as 0 or "" is falsy, but it is not an unbound end."""
    graph = Graph()
    graph.add((URIRef("urn:a"), _P, node))
    graph.add((URIRef("urn:b"), _P, Literal(1)))

    expected = {(URIRef("urn:a"), node)} | ({(node, node)} if zero_length else set())
    assert set(path.eval(graph, None, node)) == expected
    assert set(path.eval(graph, URIRef("urn:b"), node)) == set()
    assert set(path.eval(graph, node, None)) == (
        {(node, node)} if zero_length else set()
    )


def test_sequence_path_from_falsy_literal() -> None:
    graph = Graph()
    graph.add((URIRef("urn:a"), _P, Literal(0)))
    graph.add((URIRef("urn:a"), _Q, Literal("x")))
    graph.add((URIRef("urn:b"), _P, Literal(1)))
    graph.add((URIRef("urn:b"), _Q, Literal("y")))

    pairs = set(SequencePath(~_P, _Q).eval(graph, Literal(0), None))
    assert pairs == {(Literal(0), Literal("x"))}


def test_nested_zero_or_one_path_with_falsy_literal() -> None:
    graph = Graph()
    graph.add((URIRef("urn:a"), _P, Literal("")))

    result = graph.query("SELECT * { ?s (<urn:p>?)* ?o }")
    assert {(row.s, row.o) for row in result} == {  # type: ignore[union-attr]
        (URIRef("urn:a"), URIRef("urn:a")),
        (URIRef("urn:a"), Literal("")),
        (Literal(""), Literal("")),
    }


def test_sparql_path_to_falsy_literal() -> None:
    graph = Graph()
    graph.add((URIRef("urn:a"), _P, Literal(0)))
    graph.add((URIRef("urn:b"), _P, Literal(1)))

    result = graph.query("SELECT ?s { ?s <urn:p>+ 0 }")
    assert list(result) == [(URIRef("urn:a"),)]
