"""Measure canonical text output on graphs built outside the timed callback."""

from functools import partial

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.compare import isomorphic

from . import P


def register(runner):
    ground = Graph()
    distinct = Graph()
    related = Graph()
    for i in range(256):
        value = Literal(f"value {i}")
        ground.add((URIRef(f"urn:s{i}"), P, value))
        distinct.add((BNode(f"leaf{i}"), P, value))
        if i < 64:
            # The roots share a first-degree hash. Their neighbors distinguish them.
            leaf = BNode(f"leaf{i}")
            related.add((BNode(f"root{i}"), P, leaf))
            related.add((leaf, P, value))

    chain = Graph()
    for i in range(32):
        chain.add((BNode(f"root{i}"), P, BNode(f"root{i + 1}")))

    for kind, graph, size in (
        ("ground", ground, 256),
        ("distinct", distinct, 256),
        ("related", related, 128),
        ("chain", chain, 32),
    ):
        name = f"canonical.{kind}"
        # Both revisions support this entry point, including before RDFC-1.0.
        serialize = partial(graph.serialize, format="nt", canon=True)
        text = serialize()
        rows = text.splitlines(keepends=True)
        if (
            len(rows) != size
            or rows != sorted(rows)
            or "_:leaf" in text
            or "_:root" in text
            or not isomorphic(graph, Graph().parse(data=text, format="nt"))
        ):
            raise ValueError(f"Unexpected canonical output for {name}")
        runner.bench_func(name, serialize)
