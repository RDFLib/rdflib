"""Smoke-test the base or Jelly installation of a built RDFLib wheel."""

import sys
from importlib.util import find_spec

from rdflib import Graph, Literal, URIRef


def check_roundtrip(rdf_format: str) -> None:
    triple = (URIRef("urn:subject"), URIRef("urn:predicate"), Literal("value"))
    graph = Graph()
    graph.add(triple)
    data = graph.serialize(format=rdf_format, encoding="utf-8")
    assert set(Graph().parse(data=data, format=rdf_format)) == {triple}


if __name__ == "__main__":
    variant = sys.argv[1]
    assert variant in {"base", "jelly"}
    assert (find_spec("pyjelly") is not None) == (variant == "jelly")
    check_roundtrip("turtle")
    if variant == "jelly":
        check_roundtrip("jelly")
