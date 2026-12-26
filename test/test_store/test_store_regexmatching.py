from __future__ import annotations

from rdflib.graph import Graph
from rdflib.plugins.stores.memory import Memory
from rdflib.plugins.stores.regexmatching import REGEXMatching, REGEXTerm
from rdflib.term import Literal, URIRef

S = URIRef("urn:example:s")
P = URIRef("urn:example:p")
O = URIRef("urn:example:o")  # noqa: E741
G1 = URIRef("urn:example:g1")
G_EMPTY = URIRef("urn:example:g-empty")


def make_store() -> REGEXMatching:
    store = REGEXMatching(Memory())
    store.add((S, P, O), Graph(store, G1))
    return store


def test_regex_triples_with_empty_context() -> None:
    store = make_store()
    empty = Graph(store, G_EMPTY)
    assert len(empty) == 0
    assert list(store.triples((REGEXTerm("urn:example:s"), None, None), empty)) == []


def test_regex_remove_with_empty_context_keeps_other_contexts() -> None:
    store = make_store()
    store.remove((REGEXTerm("urn:example:s"), None, None), Graph(store, G_EMPTY))
    assert len(list(store.triples((S, P, O), None))) == 1


def test_regex_remove_with_context() -> None:
    store = make_store()
    store.remove((REGEXTerm("urn:example:s"), None, None), Graph(store, G1))
    assert list(store.triples((S, P, O), None)) == []


def test_regex_remove_with_empty_context_naming_shared_triple() -> None:
    store = make_store()
    other = Graph(store, URIRef("urn:example:g2"))
    other.add((S, P, O))
    # An empty graph from another store names the first graph by identifier.
    store.remove((REGEXTerm("urn:example:s"), None, None), Graph(identifier=G1))
    assert (S, P, O) not in Graph(store, G1)
    assert (S, P, O) in other


def make_store_with_literals() -> tuple[REGEXMatching, Graph]:
    store = REGEXMatching(Memory())
    graph = Graph(store, G1)
    for value in ("", "keep"):
        graph.add((URIRef("urn:s"), P, Literal(value)))
    return store, graph


def test_regex_triples_with_empty_literal() -> None:
    store, graph = make_store_with_literals()
    pattern = (REGEXTerm("^urn:s$"), None, Literal(""))
    assert [triple for triple, _ in store.triples(pattern, graph)] == [
        (URIRef("urn:s"), P, Literal(""))
    ]


def test_regex_remove_with_empty_literal() -> None:
    store, graph = make_store_with_literals()
    store.remove((REGEXTerm("^urn:s$"), None, Literal("")), graph)
    assert list(graph) == [(URIRef("urn:s"), P, Literal("keep"))]
