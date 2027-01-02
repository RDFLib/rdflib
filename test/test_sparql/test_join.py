from __future__ import annotations

from collections import Counter
from collections.abc import Generator

import pytest

from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef, Variable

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


def test_pattern_is_matched_once_for_repeated_bindings() -> None:
    """Many solutions with the same ?a do not repeat the work for the last group."""
    graph = _CountingGraph()
    graph.add((EX.a, RDF.type, EX.Thing))
    for i in range(50):
        graph.add((EX.a, EX.fan, EX[f"i{i}"]))
        graph.add((EX.a, EX.p, EX[f"o{i}"]))
    result = graph.query(
        PREFIXES + "SELECT * { { ?a a ex:Thing } { ?a ex:fan ?i } { ?a ex:p ?o } }"
    )
    assert len(result) == 50 * 50
    assert graph.returned == 1 + 50 + 50


TRIPLES = [
    (EX.s, EX.p, EX.o),
    (EX.s, EX.q, EX.v),
    (EX.s, EX.b, EX.z),
    (EX.s, EX.q, EX.w),
]


@pytest.mark.parametrize(
    ["pattern", "expected"],
    [
        pytest.param(
            "{ ?s ex:p ?o } { ?s ex:q ?v } { ?s ex:q ?w . ?s ex:q ?v }",
            [
                {"s": EX.s, "o": EX.o, "v": v, "w": w}
                for v in (EX.v, EX.w)
                for w in (EX.v, EX.w)
            ],
            id="shared-variable-in-one-of-two-triple-patterns",
        ),
        pytest.param(
            "{ ?s ex:p ?o } { ?s ex:p ?o OPTIONAL { ?s ex:none ?v } } { ?s ex:q ?v }",
            [{"s": EX.s, "o": EX.o, "v": v} for v in (EX.v, EX.w)],
            id="shared-variable-unbound-by-optional",
        ),
        pytest.param(
            "{ VALUES ?s { ex:s ex:missing } } { ?s ex:p ?o } { ?s ex:p* ?v }",
            [{"s": EX.s, "o": EX.o, "v": v} for v in (EX.s, EX.o)],
            id="property-path",
        ),
    ],
)
def test_solutions_of_join_after_join(
    pattern: str, expected: list[dict[str, URIRef]]
) -> None:
    graph = Graph()
    for triple in TRIPLES:
        graph.add(triple)
    result = graph.query(PREFIXES + f"SELECT * {{ {pattern} }}")
    assert Counter(
        frozenset((str(k), v) for k, v in solution.items())
        for solution in result.bindings
    ) == Counter(frozenset(solution.items()) for solution in expected)


def test_bind_that_disagrees_with_outer_binding_is_not_joined() -> None:
    """The group is joined with ?x = ex:a, so ex:b must not be looked up."""
    graph = Graph()
    for triple in TRIPLES:
        graph.add(triple)
    result = graph.query(
        PREFIXES
        + """
        SELECT ?z {
            VALUES ?x { ex:a }
            OPTIONAL { { ?s ex:p ?o } { ?s ex:q ?v } BIND(ex:b AS ?x) { ?s ?x ?z } }
        }
        """
    )
    assert EX.z not in {s.get(Variable("z")) for s in result.bindings}
