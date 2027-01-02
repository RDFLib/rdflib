from __future__ import annotations

from collections.abc import Generator

import pytest

from rdflib import RDF, RDFS, Graph, Literal, Namespace
from rdflib.plugins.sparql import prepareQuery

EX = Namespace("http://example.org/")
PREFIXES = "PREFIX ex: <http://example.org/> "


class _CountingGraph(Graph):
    """Counts the triples that it returns."""

    returned = 0

    def triples(self, triple) -> Generator:
        for result in super().triples(triple):
            self.returned += 1
            yield result


@pytest.fixture
def graph() -> _CountingGraph:
    graph = _CountingGraph()
    graph.bind("rdfs", RDFS)
    for i in range(500):
        graph.add((EX[f"s{i}"], RDFS.label, Literal(f"Thing {i}")))
        graph.add((EX[f"s{i}"], EX.colour, Literal("red")))
    for i in range(3):
        graph.add((EX[f"s{i}"], RDF.type, EX.Wanted))
    return graph


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param(
            "{ ?s a ex:Wanted } { ?s ex:colour ?colour } { ?s rdfs:label ?label }",
            id="three-groups",
        ),
        pytest.param(
            "?s a ex:Wanted . VALUES ?p { rdfs:label } ?s ?p ?label", id="values"
        ),
    ],
)
def test_pattern_is_matched_with_bindings_from_before_it(
    graph: _CountingGraph, pattern: str
) -> None:
    """A selective pattern keeps later ones from reading the whole graph (#3863)."""
    result = graph.query(PREFIXES + f"SELECT ?s ?label {{ {pattern} }}")
    assert set(result) == {(EX[f"s{i}"], Literal(f"Thing {i}")) for i in range(3)}
    assert graph.returned < 20


@pytest.mark.parametrize(
    ["pattern", "lazy"],
    [
        ("{ ?a ex:p ?b } { ?b ex:p ?c } { ?c ex:p ?d }", True),
        # A path of length zero matches a bound term that is not in the graph.
        ("{ ?a ex:p ?b } { ?b ex:p ?c } { ?c ex:p* ?d }", False),
        # Nothing to look ?d up with, so match the last group only once.
        ("{ ?a ex:p ?b } { ?b ex:p ?c } { ?d ex:p ?e }", False),
        # ?c may be unbound.
        ("{ ?a ex:p ?b } { ?b ex:p ?a OPTIONAL { ?a ex:q ?c } } { ?c ex:p ?d }", False),
    ],
)
def test_when_bindings_are_pushed_into_last_group(pattern: str, lazy: bool) -> None:
    query = prepareQuery(PREFIXES + f"SELECT * {{ {pattern} }}")
    assert query.algebra.p.p.lazy is lazy
