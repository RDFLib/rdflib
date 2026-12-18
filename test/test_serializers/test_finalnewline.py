import rdflib.plugin
from rdflib import Dataset, URIRef


def test_finalnewline():
    """
    http://code.google.com/p/rdflib/issues/detail?id=5
    """

    graph = Dataset()
    graph.add(
        (
            URIRef("http://ex.org/a"),
            URIRef("http://ex.org/b"),
            URIRef("http://ex.org/c"),
        )
    )

    failed = set()
    for p in rdflib.plugin.plugins(None, rdflib.plugin.Serializer):
        # Jelly is binary, so it has no lines
        if p.name in ("jelly", "application/x-jelly-rdf"):
            continue
        v = graph.serialize(format=p.name, encoding="utf-8")
        lines = v.split(b"\n")
        if b"\n" not in v or (lines[-1] != b""):
            failed.add(p.name)
    # JSON-LD does not require a final newline (because JSON doesn't)
    failed = failed.difference({"json-ld", "application/ld+json"})
    assert len(failed) == 0, "No final newline for formats: '%s'" % failed
