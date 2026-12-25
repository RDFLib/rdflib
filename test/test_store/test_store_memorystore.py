import pickle
from unittest.mock import patch

import pytest

import rdflib


@pytest.fixture(scope="function", params=["SimpleMemory", "Memory"])
def get_graph(request):
    g = rdflib.Graph(request.param)
    yield g


def test_memory_store(get_graph):
    g = get_graph
    subj1 = rdflib.URIRef("http://example.org/foo#bar1")
    pred1 = rdflib.URIRef("http://example.org/foo#bar2")
    obj1 = rdflib.URIRef("http://example.org/foo#bar3")
    triple1 = (subj1, pred1, obj1)
    triple2 = (
        subj1,
        rdflib.URIRef("http://example.org/foo#bar4"),
        rdflib.URIRef("http://example.org/foo#bar5"),
    )
    g.add(triple1)
    assert len(g) == 1
    g.add(triple2)
    assert len(list(g.triples((subj1, None, None)))) == 2
    assert len(list(g.triples((None, pred1, None)))) == 1
    assert len(list(g.triples((None, None, obj1)))) == 1
    g.remove(triple1)
    assert len(g) == 1
    assert len(g.serialize()) > 0


def test_sparql_bindings_creating_new_graph():
    # Test for https://github.com/RDFLib/rdflib/issues/3102
    dataset = rdflib.Dataset()
    # Create a graph
    dataset.graph(identifier="urn:example:graph")
    sparql_query = """
    SELECT *
    WHERE {
      GRAPH ?g_1 { }
      GRAPH ?g_2 { }
    }"""

    # Ensure it doesn't raise RuntimeError: Set changed size during iteration
    results = dataset.query(sparql_query)
    assert len(results) == 1


def test_dataset_difference_reuses_contexts_for_a_shared_triple():
    # A shared triple should not cause one scan of all graphs per matched quad.
    triple = (rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p"), rdflib.Literal("value"))
    left = rdflib.Dataset()
    right = rdflib.Dataset()
    first, second, third = map(rdflib.URIRef, ("urn:first", "urn:second", "urn:third"))
    for graph_id in (first, second, third):
        left.graph(graph_id).add(triple)
    for graph_id in (first, second):
        right.graph(graph_id).add(triple)

    with patch.object(
        right.store,
        "_Memory__get_context_for_triple",
        wraps=right.store._Memory__get_context_for_triple,
    ) as scan:
        difference = left - right

    assert scan.call_count == 1
    assert set(difference) == {(*triple, third)}
    _, contexts = next(right.store.triples(triple, context=right.graph(first)))
    assert set(contexts) == {right.graph(first), right.graph(second)}


def test_memory_reads_graph_pickled_before_context_cache():
    graph = rdflib.Graph()
    triple = (rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p"), rdflib.Literal("value"))
    graph.add(triple)
    # Simulate a graph saved before Memory had a context cache.
    vars(graph.store).pop("_Memory__last_contexts", None)
    restored = pickle.loads(pickle.dumps(graph))
    assert triple in restored


def test_memory_contexts_are_snapshots_across_changes():
    dataset = rdflib.Dataset()
    first = dataset.graph(rdflib.URIRef("urn:first"))
    second = dataset.graph(rdflib.URIRef("urn:second"))
    third = dataset.graph(rdflib.URIRef("urn:third"))
    quoted = rdflib.graph.QuotedGraph(dataset.store, rdflib.URIRef("urn:quoted"))
    triple = (rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p"), rdflib.Literal("value"))
    first.add(triple)
    second.add(triple)
    quoted.add(triple)
    original = dataset.store.contexts(triple)
    third.add(triple)
    expanded = dataset.store.contexts(triple)
    first.remove(triple)
    assert set(original) == {first, second}
    assert set(expanded) == {first, second, third}
    assert set(dataset.store.contexts(triple)) == {second, third}


def test_membership_does_not_pickle_lookup_graph():
    dataset = rdflib.Dataset()
    stored = rdflib.Graph(identifier=rdflib.URIRef("urn:obj"))
    lookup = rdflib.Graph(identifier=stored.identifier)
    subject, predicate = rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p")
    lookup.add((subject, predicate, rdflib.URIRef("urn:foreign")))
    first, second = rdflib.URIRef("urn:first"), rdflib.URIRef("urn:second")
    for graph_id in (first, second):
        dataset.graph(graph_id).add((subject, predicate, stored))

    assert (subject, predicate, lookup, first) in dataset
    assert b"urn:foreign" not in pickle.dumps(dataset)
