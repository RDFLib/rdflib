from io import BytesIO

import pytest

from rdflib.graph import Dataset, Graph, ReadOnlyGraphAggregate
from rdflib.namespace import Namespace
from rdflib.term import Literal, URIRef


def test_serialize():
    s1 = URIRef("store:1")
    r1 = URIRef("resource:1")
    r2 = URIRef("resource:2")

    label = URIRef("predicate:label")

    g1 = Graph(identifier=s1)
    g1.add((r1, label, Literal("label 1", lang="en")))
    g1.add((r1, label, Literal("label 2")))

    s2 = URIRef("store:2")
    g2 = Graph(identifier=s2)
    g2.add((r2, label, Literal("label 3")))

    g = Dataset()
    for s, p, o in g1.triples((None, None, None)):
        g.addN([(s, p, o, g1)])
    for s, p, o in g2.triples((None, None, None)):
        g.addN([(s, p, o, g2)])
    r3 = URIRef("resource:3")
    g.add((r3, label, Literal(4)))

    r = g.serialize(format="trix", encoding="utf-8")
    g3 = Dataset()

    g3.parse(BytesIO(r), format="trix")

    for q in g3.quads((None, None, None)):
        # TODO: Fix once getGraph/getContext is in conjunctive graph
        if isinstance(q[3], URIRef):
            tg = Graph(store=g.store, identifier=q[3])
        else:
            # BNode, this is a bit ugly
            # we cannot match the bnode to the right graph automagically
            # here I know there is only one anonymous graph,
            # and that is the default one, but this is not always the case
            tg = g.default_context

        assert q[0:3] in tg


@pytest.mark.parametrize("shared_store", [False, True], ids=["independent", "shared"])
def test_serialize_aggregate(shared_store: bool) -> None:
    """Only the aggregate's selected triples should appear in its TriX output."""
    ex = Namespace("http://example.org/")
    dataset = Dataset()
    if shared_store:
        graphs = [dataset.graph(ex.graph1), dataset.graph(ex.graph2)]
    else:
        graphs = [Graph(), Graph()]
    triple1 = (ex.subject1, ex.predicate, Literal("selected 1"))
    triple2 = (ex.subject2, ex.predicate, Literal("selected 2"))
    graphs[0].add(triple1)
    graphs[1].add(triple2)
    dataset.graph(ex.excluded).add((ex.excluded, ex.predicate, Literal("excluded")))

    if shared_store:
        aggregate = ReadOnlyGraphAggregate(graphs, store=dataset.store)
    else:
        aggregate = ReadOnlyGraphAggregate(graphs)
    data = aggregate.serialize(format="trix")
    parsed = Dataset()
    parsed.parse(data=data, format="trix")

    assert {triple[:3] for triple in parsed.quads()} == {triple1, triple2}


def test_issue_250():
    """

    https://github.com/RDFLib/rdflib/issues/250

    When I have a ConjunctiveGraph with the default namespace set,
    for example

    import rdflib
    g = rdflib.ConjunctiveGraph()
    g.bind(None, "http://defaultnamespace")

    then the Trix serializer binds the default namespace twice in its XML
    output, once for the Trix namespace and once for the namespace I used:

    print(g.serialize(format='trix').decode('UTF-8'))

    <?xml version="1.0" encoding="utf-8"?>
    <TriX
      xmlns:xml="http://www.w3.org/XML/1998/namespace"
      xmlns="http://defaultnamespace"
      xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
      xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
      xmlns="http://www.w3.org/2004/03/trix/trix-1/"
    />

    """

    graph = Dataset()
    graph.bind(None, "http://defaultnamespace")
    sg = graph.serialize(format="trix")
    assert 'xmlns="http://defaultnamespace"' not in sg, sg
    assert 'xmlns="http://www.w3.org/2004/03/trix/trix-1/' in sg, sg


def test_serialize_literal_with_lone_surrogate():
    """Lone surrogates in a literal must be serialized as \\uXXXX escapes, not raise (issue #2590)."""
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.subject, ex.predicate, Literal("\ud800")))
    result = g.serialize(format="trix")
    assert "\\uD800" in result
    assert ">?<" not in result


def test_serialize_literal_with_lone_surrogate_in_cdata():
    """A literal written inside a CDATA section must also have its surrogate escaped."""
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.subject, ex.predicate, Literal("<b>\ud800</b>")))
    result = g.serialize(format="trix")
    assert "<![CDATA[<b>\\uD800</b>]]>" in result
