"""JSON-LD 1.1 Expansion steps 13.4.13.2 and 7 apply to the @reverse map."""

import json

import pytest

from rdflib import RDF, Graph, URIRef


def test_reverse_map_reverts_type_scoped_context() -> None:
    doc = {
        "@context": {
            "p": "urn:outer",
            "T": {"@id": "urn:T", "@context": {"p": "urn:inner", "back": "@reverse"}},
        },
        "@id": "urn:s",
        "@type": "T",
        "p": {"@id": "urn:o"},
        "back": {"p": {"@id": "urn:o"}},
    }

    graph = Graph().parse(data=json.dumps(doc), format="json-ld")

    s, o = URIRef("urn:s"), URIRef("urn:o")
    assert set(graph) == {
        (s, RDF.type, URIRef("urn:T")),
        (s, URIRef("urn:inner"), o),
        (o, URIRef("urn:outer"), s),
    }


@pytest.mark.parametrize(
    ("propagate", "predicate"), [(False, "urn:outer"), (True, "urn:inner")]
)
def test_reverse_map_local_context(propagate: bool, predicate: str) -> None:
    doc = {
        "@context": {"p": "urn:outer", "q": "urn:q"},
        "@id": "urn:root",
        "q": {
            "@id": "urn:s",
            "@context": {"@propagate": propagate, "p": "urn:inner"},
            "@reverse": {"p": {"@id": "urn:o"}},
        },
    }

    graph = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(graph) == {
        (URIRef("urn:root"), URIRef("urn:q"), URIRef("urn:s")),
        (URIRef("urn:o"), URIRef(predicate), URIRef("urn:s")),
    }
