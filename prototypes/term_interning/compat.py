"""Probe what breaks if just the IRI factory changes in an otherwise stock install."""

import json
import pickle
import sys
from urllib.parse import urlsplit
from weakref import ref

from bench import MODES, factory

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import split_uri

TEXT = "https://example.org/book"


def probe(mode):
    make, _, _ = factory(mode)
    a = make(TEXT)
    b = make(TEXT.encode().decode())
    p = make("urn:p")
    label = Literal("chat", lang="fr")
    g = Graph().add((a, p, label))
    row = {"mode": mode}
    checks = {
        "identical": lambda: a is b,
        "string": lambda: isinstance(a, str),
        "json": lambda: json.dumps(a) == json.dumps(TEXT),
        "pickle": lambda: pickle.loads(pickle.dumps(a)) == a,
        "namespace": lambda: split_uri(a) == ("https://example.org/", "book"),
        "URL": lambda: urlsplit(a).path == "/book",
        "paths": lambda: bool(a / p),
        "nt": lambda: (
            (URIRef(TEXT), URIRef("urn:p"), label)
            in Graph().parse(data=g.serialize(format="nt"), format="nt")
        ),
        "turtle": lambda: (
            (URIRef(TEXT), URIRef("urn:p"), label)
            in Graph().parse(data=g.serialize(format="turtle"), format="turtle")
        ),
        "SPARQL": lambda: bool(g.query("ASK { ?s <urn:p> ?o }")),
        "existing_keys": lambda: (URIRef(TEXT), URIRef("urn:p"), label) in g,
        "sys.intern": lambda: sys.intern(a) is a,
        "weakref": lambda: ref(a)() is a,
    }
    for key, fn in checks.items():
        try:
            row[key] = fn()
        except Exception as exc:
            row[key] = type(exc).__name__
    return row


if __name__ == "__main__":
    for mode in MODES:
        print(json.dumps(probe(mode)))
