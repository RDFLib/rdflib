"""Small cross-module probes against stock and adapted classes."""

import json
import os
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

from port import migrate
from variants import prepare


def worker():
    from rdflib import XSD, BNode, Dataset, Graph, Literal, URIRef
    from rdflib.compare import isomorphic
    from rdflib.term import RDFLibGenid

    p = URIRef("urn:p")
    fr, en = Literal("chat", lang="fr"), Literal("chat", lang="en")
    a = Literal("01", datatype=XSD.integer, normalize=False)
    b = Literal("1", datatype=XSD.integer, normalize=False)
    blank = BNode("chat")

    def check(fn):
        try:
            return fn()
        except TypeError as e:
            return type(e).__name__

    def render(fmt):
        g = Graph().add((blank, p, fr)).add((blank, p, en))
        return isomorphic(g, Graph().parse(data=g.serialize(format=fmt), format=fmt))

    def cross():
        ds = Dataset().parse(
            data='_:x <urn:p> "chat"@fr <urn:g> .\n_:x <urn:p> "chat"@en <urn:h> .',
            format="nquads",
        )
        return len({s for s, _, _, _ in ds.quads()}) == 1 and len(ds) == 2

    def independent():
        raw = '_:x <urn:p> "chat"@fr .'
        return (
            len(Graph().parse(data=raw, format="nt").parse(data=raw, format="nt")) == 2
        )

    def xml_result():
        from io import BytesIO

        from rdflib.query import Result

        g = Graph().add((blank, p, fr))
        result = g.query("SELECT ?s ?o WHERE { ?s <urn:p> ?o }")
        s, o = next(
            iter(Result.parse(BytesIO(result.serialize(format="xml")), format="xml"))
        )
        return isinstance(s, BNode) and o == fr

    return {
        name: check(fn)
        for name, fn in {
            "languages": lambda: len({fr, en, Literal("chat", lang="FR")}) == 2,
            "lexical": lambda: a != b and a.eq(b),
            "fresh": lambda: BNode() != BNode(),
            "cross_graph": cross,
            "independent": independent,
            "pickle": lambda: pickle.loads(pickle.dumps((blank, fr))) == (blank, fr),
            "pickle_lexical": lambda: pickle.loads(pickle.dumps(a)) == a,
            "json_stays_distinct": lambda: (
                len(json.loads(json.dumps({fr: 1, en: 2}))) == 2
            ),
            "nt": lambda: render("nt"),
            "turtle": lambda: render("turtle"),
            "xml": lambda: render("xml"),
            "sparql_xml": xml_result,
            "skolem": lambda: RDFLibGenid(blank.skolemize()).de_skolemize() == blank,
        }.items()
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(worker()))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for kind, mode in (
                ("both", "current"),
                ("literal", "value"),
                ("blank", "value"),
                ("both", "value"),
                ("blank", "bounded"),
            ):
                base = prepare(Path(tmp), kind, mode)
                if mode == "value":
                    migrate(base, kind, True)
                output = subprocess.check_output(
                    [sys.executable, "-B", __file__, "--child"],
                    env={**os.environ, "PYTHONPATH": str(base)},
                    text=True,
                )
                print(json.dumps({"kind": kind, "mode": mode, **json.loads(output)}))
