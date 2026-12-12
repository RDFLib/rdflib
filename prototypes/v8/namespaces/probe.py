"""Disposable RDFLib v8 experiment. Run from the prototype repository root.

PYTHONPATH=. .venv/bin/python prototypes/v8/namespaces/probe.py
"""

from itertools import permutations
from unittest.mock import patch

from rdflib import RDF, Graph, Namespace, URIRef
from rdflib.compare import isomorphic
from rdflib.plugins.parsers.notation3 import BadSyntax, RDFSink, SinkParser
from rdflib.plugins.sparql import algebra, prepareQuery
from rdflib.plugins.sparql.sparql import Prologue

A = Namespace("https://a.example/")
B = Namespace("https://b.example/")
APP = Namespace("https://app.example/")
QUERY = "SELECT ?label WHERE { ex:item <https://schema.org/name> ?label }"


def document(ns, label, prefix="ex"):
    return f'@prefix {prefix}: <{ns}> . {prefix}:item <https://schema.org/name> "{label}" .\n'


class Declarations(SinkParser):
    """Keep every directive, including remappings within one Turtle input."""

    def bind(self, qn, uri):
        self.declarations.append((qn, URIRef(self._bindings[qn])))
        super().bind(qn, uri)


class QueryPrefixes(Prologue):
    """Give each prepared query its own forward mapping, including aliases."""

    def __init__(self):
        super().__init__()
        self.prefixes = {}

    def bind(self, prefix, uri):
        self.prefixes[prefix or ""] = uri

    def resolvePName(self, prefix, localname):  # noqa: N802
        return URIRef(str(self.prefixes[prefix or ""]) + (localname or ""))


class Preferences:
    def __init__(self, policy="unambiguous"):
        self.graph = Graph(bind_namespaces="none")
        self.policy = policy
        self.explicit = {}
        self.hints = {}

    def parse(self, text):
        # Stage the document so an incomplete parse publishes no hints.
        incoming = Graph(bind_namespaces="none")
        parser = Declarations(
            RDFSink(incoming), baseURI="https://input.example/", turtle=True
        )
        parser.declarations = []
        parser.loadBuf(text)
        for triple in incoming:
            self.graph.add(triple)
        for prefix, iri in parser.declarations:
            self.hints.setdefault(prefix, []).append(iri)

    def bind(self, prefix, iri, *, on_conflict="error"):
        if on_conflict not in ("error", "keep", "replace") or iri is None:
            raise ValueError("Invalid binding")
        iri = URIRef(iri)
        if prefix in self.explicit:
            if self.explicit[prefix] == iri or on_conflict == "keep":
                return
            if on_conflict == "error":
                raise ValueError(prefix)
            del self.explicit[prefix]
        self.explicit[prefix] = iri

    def unbind(self, prefix):
        if prefix not in self.namespaces():
            raise KeyError(prefix)
        self.explicit.pop(prefix, None)
        self.hints.pop(prefix, None)

    def namespaces(self):
        result = self.explicit.copy()
        for prefix, history in sorted(self.hints.items()):
            if self.policy == "unambiguous" and len(set(history)) > 1:
                continue
            choice = history[-1] if self.policy == "last" else history[0]
            result.setdefault(prefix, choice)
        return result

    def prepare(self, query=QUERY):
        # Scoped to this single-threaded probe. RDFLib parses and evaluates the query.
        with patch.object(algebra, "Prologue", QueryPrefixes):
            return prepareQuery(query, initNs=self.namespaces())

    def labels(self, query=QUERY):
        prepared = self.prepare(query) if isinstance(query, str) else query
        return sorted(str(row.label) for row in self.graph.query(prepared))

    def serialize(self, fmt):
        # The stock writer needs a single reverse mapping. Supply the first
        # explicit label, then the first usable document hint for each IRI.
        snapshot = Graph(bind_namespaces="none")
        for triple in self.graph:
            snapshot.add(triple)
        preferred = {}
        for prefix, iri in self.namespaces().items():
            preferred.setdefault(iri, prefix)
        for iri, prefix in preferred.items():
            snapshot.bind(prefix, iri)
        if fmt == "pretty-xml":
            # The v7 writer otherwise emits an undeclared prefix for rdf:RDF.
            snapshot.bind("rdf", RDF)
        output = snapshot.serialize(format=fmt)
        reader = "xml" if fmt == "pretty-xml" else fmt
        assert isomorphic(self.graph, Graph().parse(data=output, format=reader))
        return output


def missing(operation):
    try:
        operation()
    except KeyError:
        return
    raise AssertionError("Expected an unresolved prefix")


def compare():
    docs = {"A": document(A, "A"), "B": document(B, "B")}
    for order in permutations(docs):
        stock = Graph(bind_namespaces="none")
        for name in order:
            stock.parse(data=docs[name], format="turtle")
        print(
            "".join(order),
            "stock",
            sorted(str(row.label) for row in stock.query(QUERY)),
        )
        for policy in ("first", "last", "unambiguous"):
            model = Preferences(policy)
            model.parse(docs[order[0]])
            saved = model.prepare()
            model.parse(docs[order[1]])
            assert model.labels(saved) == [order[0]]
            assert set(model.graph) == set(stock)
            if policy == "unambiguous":
                missing(model.prepare)
                assert "ex" not in model.namespaces()
                answer = "explicit prefix required"
            else:
                answer = model.labels()
                assert answer == [order[0] if policy == "first" else order[-1]]
            print("".join(order), policy, answer)
            assert model.labels(f"PREFIX ex: <{B}> " + QUERY) == ["B"]
            before = model.namespaces()
            for fmt in ("turtle", "xml", "pretty-xml"):
                model.serialize(fmt)
                assert model.namespaces() == before
            model.bind("ex", A)
            assert model.labels() == ["A"]
            model.unbind("ex")
            missing(model.prepare)

    model = Preferences()
    model.parse(docs["A"])
    model.parse(docs["A"])
    assert model.labels() == ["A"]
    model.bind("ex", B)
    assert model.labels() == []
    model.parse(docs["B"])
    assert model.labels() == ["B"]
    model.bind("ex", A, on_conflict="keep")
    try:
        model.bind("ex", A)
    except ValueError:
        assert model.labels() == ["B"]
    else:
        raise AssertionError("Expected an application binding conflict")

    model = Preferences()
    model.bind("ex", APP)
    model.parse(docs["A"])
    model.parse(docs["B"])
    assert model.labels() == []
    assert model.labels(f"PREFIX ex: <{A}> " + QUERY) == ["A"]
    assert model.namespaces()["ex"] == URIRef(APP)
    model.bind("ex", B, on_conflict="replace")
    assert model.labels() == ["B"]
    model.unbind("ex")
    missing(model.prepare)
    model.parse(docs["A"])
    assert model.labels() == ["A"]

    model = Preferences()
    model.parse(docs["A"] + docs["B"])
    assert len(model.graph) == 2
    missing(model.prepare)
    model.parse(docs["A"])
    missing(model.prepare)
    model.parse(document(A, "A", "a") + document(A, "A", "alias"))
    assert bool(model.graph.query(model.prepare("ASK { FILTER(a:item = alias:item) }")))
    assert model.labels(QUERY.replace("ex:", "alias:")) == ["A"]
    model.parse(document(B, "B", ""))
    assert model.labels(QUERY.replace("ex:", ":")) == ["B"]
    before = model.namespaces()
    try:
        model.parse(document(B, "B", "a") + "bad input")
    except BadSyntax:
        assert model.namespaces() == before
    else:
        raise AssertionError("Expected a syntax error")
    model.bind("a", B)
    assert model.labels(QUERY.replace("ex:", "a:")) == ["B"]
    model.unbind("a")
    missing(lambda: model.prepare(QUERY.replace("ex:", "a:")))
    assert model.labels(QUERY.replace("ex:", "alias:")) == ["A"]
    print(
        "Passed: scope, repeated imports, aliases, default prefix, failed parse, prepared queries, application precedence, removal and serialization."
    )


if __name__ == "__main__":
    compare()
