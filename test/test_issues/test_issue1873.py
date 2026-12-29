from rdflib import Graph, URIRef


def test_sparql_error_implicit_bind():
    [r for r in Graph().query('SELECT (concat("", sha1(?x)) AS ?y) WHERE {}')]


def test_sparql_error_explicit_bind():
    g = Graph()
    g.add((URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")))
    rows = list(
        g.query('SELECT ?v ?p ?h WHERE { ?v ?p ?m BIND (concat("", sha1(?x)) AS ?h) }')
    )
    assert rows == [(URIRef("urn:s"), URIRef("urn:p"), None)]
