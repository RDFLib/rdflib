"""
Simple examples showing how to use the SPARQLStore
"""

import socket
import sys

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, SKOS
from rdflib.plugins.stores.sparqlstore import SPARQLStore, SPARQLUpdateStore
from rdflib.term import Identifier, Literal

# Start a local SPARQL 1.1 endpoint with ./fuseki-server --mem --update /db
# or pass a writable dataset URL as the first argument. This example adds data.

if __name__ == "__main__":
    socket.setdefaulttimeout(30)
    dataset = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3030/db"
    query_endpoint = f"{dataset}/sparql"
    update_endpoint = f"{dataset}/update"

    dbo = Namespace("http://dbpedia.org/ontology/")
    dbr = Namespace("http://dbpedia.org/resource/")

    # EXAMPLE Update Store:
    update_store = SPARQLUpdateStore(
        query_endpoint=query_endpoint,
        update_endpoint=update_endpoint,
    )
    graph = Graph(store=update_store, identifier="http://dbpedia.org")
    graph.add((dbr.Berlin, dbo.populationTotal, Literal(3)))
    graph.add((dbr.Brisbane, dbo.populationTotal, Literal(2)))
    graph.add((dbr["Category:Capitals_in_Europe"], RDF.type, SKOS.Concept))
    graph.add((dbr["Category:Holy_Grail"], RDF.type, SKOS.Concept))
    graph.add((dbr["Category:Hospital_ships_of_Japan"], RDF.type, SKOS.Concept))

    # EXAMPLE Store 1: using a Graph with the Store type string set to "SPARQLStore"
    graph = Graph("SPARQLStore", identifier="http://dbpedia.org")
    graph.open(query_endpoint)

    pop = graph.value(URIRef("http://dbpedia.org/resource/Berlin"), dbo.populationTotal)
    assert isinstance(pop, Identifier)

    print(
        "According to DBPedia, Berlin has a population of {0:,}".format(
            int(pop)
        ).replace(",", ".")
    )
    print()

    # EXAMPLE Query 2: using a SPARQLStore object directly
    st = SPARQLStore(query_endpoint=query_endpoint)

    for p in st.objects(
        URIRef("http://dbpedia.org/resource/Brisbane"), dbo.populationTotal
    ):
        assert isinstance(p, Identifier)
        print("According to DBPedia, Brisbane has a population of {0}".format(int(p)))
    print()

    # EXAMPLE Query 3: doing RDFlib triple navigation using SPARQLStore as a Graph()
    print("Triple navigation using SPARQLStore as a Graph():")
    graph = Graph("SPARQLStore", identifier="http://dbpedia.org")
    graph.open(query_endpoint)
    # we are asking DBPedia for 3 skos:Concept instances
    count = 0

    for s in graph.subjects(predicate=RDF.type, object=SKOS.Concept):
        count += 1
        print(f"\t- {s}")
        if count >= 3:
            break

    # EXAMPLE Query 4: doing RDFlib triple navigation using a Graph() with a SPARQLStore backend
    print("Triple navigation using a Graph() with a SPARQLStore backend:")
    st = SPARQLStore(query_endpoint=query_endpoint)
    graph = Graph(store=st)
    # we are asking DBPedia for 3 skos:Concept instances
    count = 0

    for s in graph.subjects(predicate=RDF.type, object=SKOS.Concept):
        count += 1
        print(f"\t- {s}")
        if count >= 3:
            break

    # EXAMPLE Store 5: using a SPARQL endpoint that requires Basic HTTP authentication
    # NOTE: this example won't run since the endpoint isn't live (or real)
    sparql_store = SPARQLStore(
        query_endpoint="http://fake-sparql-endpoint.com/repository/x",
        auth=("my_username", "my_password"),
    )
    # do normal Graph things
