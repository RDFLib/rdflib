"""Run deterministic benchmarks against the imported RDFLib checkout."""

from __future__ import annotations

import gc
import os
from functools import partial
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import rdflib
from rdflib import XSD, Dataset, Graph, Literal, URIRef

P = URIRef("urn:p")
Q = URIRef("urn:q")


def check_rows(name, rows, expected):
    actual = list(rows)
    if len(actual) != len(expected) or set(actual) != set(expected):
        raise ValueError(f"Unexpected rows for {name}")


def time_insert(loops, load):
    # Memory keeps graph contexts alive in cycles. Bound the number of
    # unreachable graphs and keep full collections out of this timing.
    enabled = gc.isenabled()
    gc.disable()
    elapsed = 0.0
    try:
        for start in range(0, loops, 4):
            batch = range(min(4, loops - start))
            before = perf_counter()
            for _ in batch:
                load()
            elapsed += perf_counter() - before
            gc.collect()
    finally:
        if enabled:
            gc.enable()
    return elapsed


def stores(runner):
    def triple(i):
        return URIRef(f"urn:s{i}"), Q if i % 5 == 0 else P, Literal(i)

    triples = [triple(i) for i in range(2000)]

    def load(store="Memory"):
        graph = Graph(store=store)
        for row in triples:
            graph.add(row)
        return graph

    def scan(name, rows, expected):
        check_rows(name, rows(), expected)
        runner.bench_func(name, lambda: sum(1 for _ in rows()))

    graph = load()
    simple = load("SimpleMemory")
    pattern = (None, Q, None)
    scan("memory.scan", lambda: graph, triples)
    scan("simplememory.scan", lambda: simple, triples)
    scan("memory.filter", lambda: graph.triples(pattern), triples[::5])

    # Independent terms exercise equality as well as hashing on lookup.
    hits = [(URIRef(s), URIRef(p), Literal(o)) for s, p, o in triples[:200]]
    misses = [(s, p, Literal(-1)) for s, p, _ in hits]
    if not all(t in graph for t in hits) or any(t in graph for t in misses):
        raise ValueError("Unexpected Memory membership")
    runner.bench_func("memory.hit", lambda: sum(t in graph for t in hits))
    runner.bench_func("memory.miss", lambda: sum(t in graph for t in misses))
    runner.bench_time_func("memory.insert", time_insert, load)

    dataset = Dataset()
    first, second = URIRef("urn:a"), URIRef("urn:b")
    quads = []
    for identifier, rows in (
        (first, triples),
        (second, [triple(i) for i in range(500, 2500)]),
    ):
        named = dataset.graph(identifier)
        for row in rows:
            named.add(row)
            quads.append((*row, identifier))
    scan("dataset.shared", dataset.quads, quads)
    scan("dataset.filter", lambda: dataset.quads(pattern), quads[::5])
    named_graph = dataset.graph(first)
    scan("dataset.named", lambda: named_graph, triples)


class _CheckedGraph(Graph):
    """Keep graph set semantics from hiding duplicate serialized statements."""

    def add(self, triple):
        if triple in self:
            raise ValueError("Duplicate serialized statement")
        return super().add(triple)


def serializers(runner):
    literals = {
        "plain": lambda i: Literal("ordinary text"),
        "unicode": lambda i: Literal(f"日本語 café 🌍 {i}"),
        "escaped": lambda i: Literal(f'{i} a "quote"\tand a backslash \\\n'),
        "long": lambda i: Literal(f"{i:04d}" + "abcdefgh" * 255 + "abcd"),
        "typed": lambda i: Literal(i, datatype=XSD.integer),
        "language": lambda i: Literal(f"bonjour {i}", lang="fr"),
    }
    for kind, value in literals.items():
        graph = Graph()
        triples = [(URIRef(f"urn:s{i}"), P, value(i)) for i in range(256)]
        for triple in triples:
            graph.add(triple)
        check_rows(kind, graph, triples)
        for fmt in ("nt", "turtle") if kind == "plain" else ("nt",):
            name = f"{fmt}.{kind}"
            serialize = partial(graph.serialize, None, fmt)
            text = serialize()
            if not isinstance(text, str):
                raise TypeError(f"Expected text from {name}")
            # Preserve lexical differences such as "017" vs "17" on readback.
            with patch.object(rdflib, "NORMALIZE_LITERALS", False):
                check_rows(name, _CheckedGraph().parse(data=text, format=fmt), triples)
            runner.bench_func(name, serialize)


def main():
    source = os.environ.get("BENCHMARK_SOURCE")
    if source and Path(rdflib.__file__).resolve().parent != Path(source) / "rdflib":
        raise RuntimeError(f"Loaded RDFLib from the wrong revision: {rdflib.__file__}")
    import pyperf

    runner = pyperf.Runner(processes=1, values=5, min_time=0.02)
    stores(runner)
    serializers(runner)


if __name__ == "__main__":
    main()
