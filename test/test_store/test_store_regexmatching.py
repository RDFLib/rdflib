from __future__ import annotations

from rdflib.graph import Graph
from rdflib.plugins.stores.memory import Memory
from rdflib.plugins.stores.regexmatching import REGEXMatching, REGEXTerm
from rdflib.term import URIRef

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
