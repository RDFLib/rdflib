"""N-Triples and Turtle serialization benchmarks."""

from functools import partial
from unittest.mock import patch

import rdflib
from rdflib import XSD, Graph, Literal, URIRef

from . import P, check_rows


class _CheckedGraph(Graph):
    """Keep graph set semantics from hiding duplicate serialized statements."""

    def add(self, triple):
        if triple in self:
            raise ValueError("Duplicate serialized statement")
        return super().add(triple)


def register(runner):
    literals = {
        "plain": lambda i: Literal("ordinary text"),
        "unicode": lambda i: Literal(f"日本語 café 🌍 {i}"),
        "escaped": lambda i: Literal(f'{i} a "quote"\tand a backslash \\\n'),
        "dense": lambda i: Literal(f"{i:04d}" + '"\t\\\n' * 256),
        "controls": lambda i: Literal(f"{i:04d}" + "\x00\x0b\x1f\x7f" * 64),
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
