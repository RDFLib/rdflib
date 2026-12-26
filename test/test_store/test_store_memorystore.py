import pytest

import rdflib
from rdflib.graph import QuotedGraph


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


@pytest.mark.parametrize("quoted", [False, True])
def test_memory_contexts_survive_membership_changes(quoted: bool) -> None:
    dataset = rdflib.Dataset()
    store = dataset.store
    first = (
        QuotedGraph(store, rdflib.URIRef("urn:first"))
        if quoted
        else dataset.graph(rdflib.URIRef("urn:first"))
    )
    second = dataset.graph(rdflib.URIRef("urn:second"))
    triple = (rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p"), rdflib.Literal(1))
    first.add(triple)

    # Each iterator must retain the memberships at the time of the lookup.
    _, original = next(store.triples((None, None, None), context=first))
    second.add(triple)
    shared = store.contexts(triple)
    first.remove(triple)

    assert list(original) == ([] if quoted else [first])
    assert set(shared) == ({second} if quoted else {first, second})
    assert list(store.contexts(triple)) == [second]


def test_partial_lookup_keeps_shared_and_overridden_memberships() -> None:
    dataset = rdflib.Dataset()
    first = dataset.default_graph
    second = dataset.graph(rdflib.URIRef("urn:second"))
    s, p = rdflib.URIRef("urn:s"), rdflib.URIRef("urn:p")
    shared = (s, p, rdflib.Literal(1))
    other = (s, p, rdflib.Literal(2))
    first.add(shared)
    first.add(other)
    second.add(shared)

    # Defer consuming both context iterators until the memberships have changed.
    matches = dict(dataset.store.triples((s, p, None)))
    second.remove(shared)
    second.add(other)
    assert set(matches[shared]) == {first, second}
    assert list(matches[other]) == [first]
    assert set(dataset.store.quads((s, p, None))) == {
        (*shared, first),
        (*other, first),
        (*other, second),
    }
