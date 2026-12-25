"""Run deterministic benchmarks against the imported RDFLib checkout."""

from __future__ import annotations

import os
from pathlib import Path

import rdflib
from rdflib import XSD, Dataset, Graph, Literal, URIRef

P = URIRef("urn:p")
Q = URIRef("urn:q")


def count(rows):
    return sum(1 for _ in rows)


def stores(runner):
    triples = [
        (URIRef(f"urn:s{i}"), Q if i % 5 == 0 else P, Literal(i)) for i in range(2000)
    ]

    def load(store="Memory"):
        graph = Graph(store=store)
        for triple in triples:
            graph.add(triple)
        return graph

    graph = load()
    simple = load("SimpleMemory")
    dataset = Dataset()
    first = dataset.graph(URIRef("urn:a"))
    second = dataset.graph(URIRef("urn:b"))
    for triple in triples:
        first.add(triple)
        second.add(triple)

    def check(name, operation, expected):
        # Validate outside the timed loop so an empty iterator cannot win.
        if operation() != expected:
            raise ValueError(f"Unexpected result for {name}")
        runner.bench_func(name, operation)

    hits = triples[:200]
    misses = [(s, Q, o) for s, _, o in triples[1::10]]
    pattern = (None, Q, None)
    check("memory.scan", lambda: count(graph), 2000)
    check("simplememory.scan", lambda: count(simple), 2000)
    check("memory.filter", lambda: count(graph.triples(pattern)), 400)
    check("memory.hit", lambda: sum(t in graph for t in hits), 200)
    check("memory.miss", lambda: sum(t in graph for t in misses), 0)
    check("memory.insert", lambda: len(load()), 2000)
    check("dataset.shared", lambda: count(dataset.quads()), 4000)
    check("dataset.filter", lambda: count(dataset.quads(pattern)), 800)
    check("dataset.named", lambda: count(first), 2000)


def serializers(runner):
    literals = {
        "plain": Literal("ordinary text"),
        "unicode": Literal("日本語 café 🌍"),
        "escaped": Literal('a "quote"\tand a backslash \\\n'),
        "long": Literal("abcdefgh" * 256),
        "typed": Literal("42", datatype=XSD.integer),
        "language": Literal("bonjour", lang="fr"),
    }
    for kind, value in literals.items():
        graph = Graph()
        for i in range(256):
            graph.add((URIRef(f"urn:s{i}"), P, value))
        for fmt in ("nt", "turtle") if kind == "plain" else ("nt",):
            name = f"{fmt}.{kind}"
            text = graph.serialize(format=fmt)
            if set(Graph().parse(data=text, format=fmt)) != set(graph):
                raise ValueError(f"Round trip failed for {name}")
            runner.bench_func(name, graph.serialize, None, fmt)


def main():
    import pyperf

    source = os.environ.get("BENCHMARK_SOURCE")
    if source and Path(rdflib.__file__).resolve().parent != Path(source) / "rdflib":
        raise RuntimeError(f"Loaded RDFLib from the wrong revision: {rdflib.__file__}")
    runner = pyperf.Runner(processes=1, values=5, min_time=0.02)
    stores(runner)
    serializers(runner)


if __name__ == "__main__":
    main()
