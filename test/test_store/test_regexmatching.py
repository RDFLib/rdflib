from rdflib import Graph, Literal, URIRef
from rdflib.plugins.stores.memory import Memory
from rdflib.plugins.stores.regexmatching import REGEXMatching, REGEXTerm


def test_empty_literal_with_regex_subject() -> None:
    store = REGEXMatching(Memory())
    graph = Graph(store, URIRef("urn:graph"))
    subject, predicate = URIRef("urn:s"), URIRef("urn:p")
    for value in ("", "keep"):
        graph.add((subject, predicate, Literal(value)))

    pattern = (REGEXTerm("^urn:s$"), None, Literal(""))
    assert [obj for (_, _, obj), _ in store.triples(pattern, graph)] == [Literal("")]
    assert len(list(store.triples((pattern[0], None, None), graph))) == 2

    store.remove(pattern, graph)
    assert list(graph.objects()) == [Literal("keep")]
