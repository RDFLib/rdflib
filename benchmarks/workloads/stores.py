"""In-memory graph and dataset benchmarks."""

import gc
from time import perf_counter

from rdflib import Dataset, Graph, Literal, URIRef

from . import P, check_rows

Q = URIRef("urn:q")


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


def register(runner):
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
    selected = (None, None, None, first)
    scan(
        "dataset.selected",
        lambda: dataset.quads(selected),
        [(*t, first) for t in triples],
    )

    # Fully bound quad lookups return all memberships of a single triple.
    def lookups(patterns):
        return (quad for t in patterns for quad in dataset.quads(t))

    shared = [triple(i) for i in range(500, 700)]
    missing_subjects = [triple(i) for i in range(2500, 2700)]
    missing_predicates = [(s, Q if p == P else P, o) for s, p, o in shared]
    missing_objects = [(s, p, Literal(-1)) for s, p, _ in shared]
    expected = [(*t, g) for t in shared for g in (first, second)]
    scan("dataset.hit", lambda: lookups(shared), expected)
    scan("dataset.miss_subject", lambda: lookups(missing_subjects), [])
    scan("dataset.miss_predicate", lambda: lookups(missing_predicates), [])
    scan("dataset.miss_object", lambda: lookups(missing_objects), [])
