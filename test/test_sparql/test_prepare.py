import os

from rdflib import RDF, Graph, URIRef
from rdflib.namespace import FOAF
from rdflib.plugins.sparql import prepareQuery, prepareUpdate


def test_prepare_update():
    q = prepareUpdate(
        """\
PREFIX dc: <http://purl.org/dc/elements/1.1/>
INSERT DATA
{ <http://example/book3> dc:title "A new book" ;
                         dc:creator "A.N.Other" .
 } ;
""",
        initNs={},
    )

    g = Graph()
    g.update(q, initBindings={})
    assert len(g) == 2


def test_prepare_query():
    q = prepareQuery(
        "SELECT ?name WHERE { ?person foaf:knows/foaf:name ?name . }",
        initNs={"foaf": FOAF},
    )

    g = Graph()
    g.parse(
        location=os.path.join(
            os.path.dirname(__file__), "..", "..", "examples", "foaf.n3"
        ),
        format="n3",
    )

    tim = URIRef("http://www.w3.org/People/Berners-Lee/card#i")

    assert len(list(g.query(q, initBindings={"person": tim}))) == 50


def test_query_prefix_aliases() -> None:
    # SPARQL 1.1 Query §4.1.1.1: each prefix label resolves independently.
    q = prepareQuery(
        """
        PREFIX a: <http://example.org/>
        PREFIX b: <http://example.org/>
        SELECT ?s WHERE { ?s a:p b:o }
        """
    )
    g = Graph()
    s = URIRef("http://example.org/s")
    g.add((s, URIRef("http://example.org/p"), URIRef("http://example.org/o")))
    assert list(g.query(q)) == [(s,)]


def test_query_prefix_overrides_init_ns() -> None:
    q = prepareQuery(
        "PREFIX a: <http://other.org/> ASK { FILTER(a:p != b:p) }",
        initNs={"a": "http://example.org/", "b": "http://example.org/"},
    )
    assert Graph().query(q).askAnswer


def test_update_prefix_aliases() -> None:
    g = Graph()
    g.update(
        """
        PREFIX rr: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        INSERT DATA { :s rdf:type rr:Property } ;
        PREFIX rr: <http://other.org/>
        INSERT DATA { :s rdf:type rr:Property }
        """,
        initNs={"": "http://example.org/"},
    )
    assert set(g.objects(URIRef("http://example.org/s"), RDF.type)) == {
        RDF.Property,
        URIRef("http://other.org/Property"),
    }
