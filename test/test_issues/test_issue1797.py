from __future__ import annotations

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.compare import graph_diff, to_canonical_graph


def test_graph_diff_with_unrelated_blank_nodes() -> None:
    g1t = """@prefix : <http://test.org#> .
@prefix owl:   <http://www.w3.org/2002/07/owl#> .
@prefix xsd:   <http://www.w3.org/2001/XMLSchema#> .
@prefix rdfs:  <http://www.w3.org/2000/01/rdf-schema#> .

:C1 a owl:Class ;
    rdfs:subClassOf [ a owl:Restriction ;
                      owl:minCardinality "1"^^xsd:int ;
                      owl:onProperty rdfs:label ] ;
    rdfs:label "C1"@en ."""

    g2t = (
        g1t
        + """
:C2 a owl:Class ;
    rdfs:subClassOf [ a owl:Restriction ;
                      owl:minCardinality "1"^^xsd:int ;
                      owl:onProperty rdfs:comment ] ;
    rdfs:label "C2"@en ."""
    )

    g1 = Graph().parse(data=g1t, format="turtle")
    g2 = Graph().parse(data=g2t, format="turtle")

    in_both, in_first, in_second = graph_diff(g1, g2)
    assert len(in_first) == 0
    assert len(in_both) == len(g1)
    assert len(in_second) == len(g2) - len(g1)


def test_graph_diff_preserves_shared_bnode_edges_across_components() -> None:
    g1 = Graph().parse(data="_:a <urn:p> _:b .", format="turtle")
    g2 = Graph().parse(
        data="_:a <urn:p> _:b .\n_:c <urn:q> _:d .",
        format="turtle",
    )
    in_both, in_first, in_second = graph_diff(g1, g2)
    assert (len(in_both), len(in_first), len(in_second)) == (1, 0, 1)

    g3 = Graph().parse(
        data='_:a <urn:p> _:b .\n_:a <urn:r> "hello" .',
        format="turtle",
    )
    g4 = Graph().parse(
        data='_:a <urn:p> _:b .\n_:a <urn:r> "hello" .\n_:c <urn:p> _:d .',
        format="turtle",
    )
    in_both, in_first, in_second = graph_diff(g3, g4)
    assert (len(in_both), len(in_first), len(in_second)) == (2, 0, 1)


def test_canonicalize_busy_bnode_with_many_literals() -> None:
    g = Graph()
    bn = BNode()
    pred = URIRef("urn:p")
    for i in range(2000):
        g.add((bn, pred, Literal(i)))

    cg = to_canonical_graph(g)
    assert len(cg) == 2000
