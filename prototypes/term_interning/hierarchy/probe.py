"""Run one checkout per process. Install downstream packages only on this path."""

import gc
import hashlib
import json
import pickle
import sys
import tempfile
from pathlib import Path

import rdflib
from rdflib import XSD, BNode, Dataset, Graph, Literal, Namespace, URIRef, Variable
from rdflib.store import NodePickler
from rdflib.term import IdentifiedNode, Identifier, Node

root = Path(sys.argv[1]).resolve()
assert Path(rdflib.__file__).resolve().parents[1] == root
out = {}
ex = Namespace("https://example.test/")
fr = Literal("chat", lang="fr")
en = Literal("chat", lang="en")
num = Literal("01", datatype=XSD.integer, normalize=False)
one = Literal("1", datatype=XSD.integer, normalize=False)
iri = URIRef("urn:chat")
blank = BNode("urn:chat")


def check(name, operation):
    try:
        out[name] = operation()
    except Exception as exc:
        out[name] = {
            "error": type(exc).__name__,
            "message": str(exc).split("\n")[0][:170],
        }


def mutation():
    term = Literal("a", lang="en")
    try:
        term._language = "fr"
    except AttributeError:
        return "blocked"
    return "allowed"


def query():
    graph = Graph().add((ex.s, ex.p, num)).add((ex.s, ex.p, one))
    rows = graph.query(
        "SELECT ?n (sameTerm(?n, 1) AS ?same) (?n = 1 AS ?eq) WHERE { ?s ?p ?n }"
    )
    return sorted([str(n), bool(s), bool(eq)] for n, s, eq in rows)


def store(adapt):
    from oxrdflib import OxigraphStore

    if adapt:
        import oxrdflib._converter as cv
        import oxrdflib.store as store_module
        import pyoxigraph as ox

        old = cv.to_ox
        old_pattern = cv.to_ox_term_pattern

        def convert(t):
            if isinstance(t, Literal):
                if t.language:
                    return ox.Literal(str(t), language=t.language)
                return ox.Literal(str(t), datatype=ox.NamedNode(str(t.datatype)))
            if isinstance(t, BNode):
                return ox.BlankNode(str(t))
            if isinstance(t, URIRef) and t != rdflib.graph.DATASET_DEFAULT_GRAPH_ID:
                return ox.NamedNode(str(t))
            return None

        def write(t, context=None):
            value = convert(t)
            return value if value is not None else old(t, context)

        def match(t):
            value = convert(t)
            return value if value is not None else old_pattern(t)

        cv.to_ox = store_module.to_ox = write
        cv.to_ox_term_pattern = match
    triples = {
        (ex.s, ex.p, fr),
        (ex.s, ex.p, en),
        (BNode("a"), ex.p, Literal(42)),
        (ex.s, ex.p, Literal("plain")),
    }
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "db")

        def connection(create):
            backend = OxigraphStore()
            backend.open(db, create=create)
            return Graph(store=backend, identifier=ex.named)

        g = connection(True)
        for t in sorted(triples, key=lambda x: x[2].n3()):
            g.add(t)
        g.close()
        del g
        gc.collect()
        g = connection(False)
        result = set(g) == triples and all(t in g for t in triples)
        g.close()
        return result


def validate_shape(pattern):
    from pyshacl import validate

    from rdflib.namespace import SH

    shapes = Graph()
    shapes.add((ex.shape, rdflib.RDF.type, SH.NodeShape))
    shapes.add((ex.shape, SH.targetNode, ex.s))
    shapes.add((ex.shape, SH.property, ex.rule))
    shapes.add((ex.rule, SH.path, ex.p))
    if pattern:
        shapes.add((ex.rule, SH.pattern, Literal("^ch")))
    else:
        shapes.add((ex.rule, SH.minCount, Literal(1)))
    valid = Graph().add((ex.s, ex.p, fr))
    invalid = Graph()
    if pattern:
        invalid.add((ex.s, ex.p, Literal("dog", lang="en")))
    results = []
    for g in [valid, invalid]:
        conforms, report, _ = validate(g, shacl_graph=shapes)
        results.append(
            [conforms, len(set(report.subjects(rdflib.RDF.type, SH.ValidationResult)))]
        )
    return results


def path():
    graph = Graph().add((ex.a, ex.p, ex.b)).add((ex.b, ex.q, fr))
    return list(graph.objects(ex.a, ex.p / ex.q)) == [fr]


def roundtrip(fmt):
    from rdflib.compare import isomorphic

    g = (
        Graph()
        .add((ex.a, ex.p, fr))
        .add((ex.a, ex.p, en))
        .add((BNode("x"), ex.p, Literal(4)))
    )
    if fmt == "trig":
        ds = Dataset()
        graph = ds.graph(ex.named)
        for t in g:
            graph.add(t)
        parsed = Dataset().parse(data=ds.serialize(format=fmt), format=fmt)
        return len(parsed) == 3 and isomorphic(g, parsed.graph(ex.named))
    return isomorphic(g, Graph().parse(data=g.serialize(format=fmt), format=fmt))


out["str"] = {
    c.__name__: issubclass(c, str)
    for c in (Node, Identifier, IdentifiedNode, URIRef, BNode, Literal, Variable)
}
out["literal_mro"] = [c.__name__ for c in Literal.__mro__]
check(
    "equality",
    lambda: (
        len({iri, blank, Literal("urn:chat"), Variable("urn:chat"), "urn:chat"}) == 5
        and fr != en
        and fr == Literal("chat", lang="FR")
        and hash(fr) == hash(Literal("chat", lang="FR"))
    ),
)
check(
    "term_order",
    lambda: [type(t).__name__ for t in sorted([iri, blank, fr, Variable("x")])],
)
check("literal_slot", mutation)
check("literal_json", lambda: json.loads(json.dumps({fr: 1, en: 2})))
check("identifier_json", lambda: json.loads(json.dumps({iri: 1, blank: 2})))
check("path", path)
check("query", query)
check("pickle_lexical", lambda: str(pickle.loads(pickle.dumps(num))))
for k, v in {
    "plain": Literal("chat"),
    "lang": fr,
    "canonical": one,
    "noncanonical": num,
}.items():
    check("key_" + k, lambda v=v: hashlib.sha256(NodePickler().dumps(v)).hexdigest())
for fmt in ("nt", "turtle", "xml", "json-ld", "trig"):
    check(fmt, lambda fmt=fmt: roundtrip(fmt))
check("shacl_count", lambda: validate_shape(False))
check("shacl_regex", lambda: validate_shape(True))
check("store", lambda: store(False))
check("adapted_store", lambda: store(True))
print(json.dumps(out, ensure_ascii=False, sort_keys=True))
