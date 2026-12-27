"""
A collection of utilities for canonicalizing and inspecting graphs.

These utilities compare graphs independently of their blank node identifiers.

Warning: the time to canonicalize bnodes may increase exponentially on
degenerate larger graphs. Use with care!

The default algorithm is [RDFC-1.0](https://www.w3.org/TR/rdf-canon/).
The legacy `algorithm="RGDA1"` is deprecated in RDFLib 8 and will be removed in 9.
RDFC labels can change when unrelated triples are added. To avoid spurious
changes, graph_diff matches complete blank-node components independently.

```python
>>> first = Graph().parse(data='_:a <urn:p> "hello" .', format="nt")
>>> second = Graph().parse(data='_:b <urn:p> "hello" .', format="nt")
>>> isomorphic(first, second)
True
>>> print(canonical_nquads(first), end="")
_:c14n0 <urn:p> "hello" .
>>> common, left, right = graph_diff(first, second)
>>> len(common), len(left), len(right)
(1, 0, 0)

```
"""

from __future__ import annotations

__all__ = [
    "CanonicalizationError",
    "canonical_bnode_map",
    "canonical_nquads",
    "to_canonical_dataset",
    "graph_digest",
    "isomorphic",
    "to_canonical_graph",
    "graph_diff",
    "similar",
]

import warnings
from collections import defaultdict
from collections.abc import Iterable, Iterator
from hashlib import sha256
from inspect import currentframe
from time import perf_counter

from rdflib._rdfc import (
    _RDFC,
    CanonicalizationError,
    _check_max_work,
    _ground_line,
    _is_blank_node,
)
from rdflib._rgda1 import _TripleCanonicalizer
from rdflib.graph import (
    _DEFAULT_MAX_WORK,
    DATASET_DEFAULT_GRAPH_ID,
    ConjunctiveGraph,
    Dataset,
    Graph,
    ReadOnlyGraphAggregate,
    _CanonicalizationAlgorithm,
    _OptionalIdentifiedQuadType,
)
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef

_Stats = dict[str, int | float | str]


def _check_algorithm(algorithm: str, *graphs: Graph) -> None:
    if algorithm == "RDFC-1.0":
        return
    if algorithm != "RGDA1":
        raise ValueError(f"Unknown canonicalization algorithm: {algorithm!r}")
    if any(isinstance(graph, Dataset) for graph in graphs):
        raise ValueError("RGDA1 supports graphs only")
    # Calls through Graph.isomorphic and serializers have different depths.
    # Attribute the deprecation to the application on all supported Pythons.
    frame = currentframe()
    stacklevel = 1
    while frame is not None and frame.f_globals.get("__name__", "").startswith(
        "rdflib."
    ):
        frame = frame.f_back
        stacklevel += 1
    warnings.warn(
        "RGDA1 is deprecated in RDFLib 8 and will be removed in RDFLib 9. "
        "Use the default RDFC-1.0 algorithm instead.",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


def _legacy_canonicalizer(graph: Graph) -> _TripleCanonicalizer:
    # The old wrapper took a snapshot. Multiple passes must see the same
    # blank node IDs and each triple exactly once, even for graph views.
    return _TripleCanonicalizer(_graph(_quads(graph)))


def graph_digest(
    graph: Graph,
    stats: _Stats | None = None,
    *,
    algorithm: _CanonicalizationAlgorithm = "RDFC-1.0",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> int:
    """Return a content digest of a graph or dataset as an unsigned integer.

    The default hashes the UTF-8 output of
    [`canonical_nquads()`][rdflib.compare.canonical_nquads] with SHA-256
    and interprets the result as a big-endian integer. Dataset graph names
    participate. Empty named graphs have no statements to hash.

    If supplied, `stats` receives the hexadecimal digest, elapsed seconds
    and number of distinct statements. `max_work` limits RDFC-1.0 work as
    in `canonical_nquads()`.

    The deprecated `algorithm="RGDA1"` selects the old graph-only digest
    and statistics. It has no work limit and will be removed in RDFLib 9.

    Example:
        ```python
        >>> graph = Graph().parse(data='_:a <urn:p> "hello" .', format="nt")
        >>> expected = sha256(canonical_nquads(graph).encode("utf-8"))
        >>> graph_digest(graph) == int.from_bytes(expected.digest(), "big")
        True

        ```
    """
    _check_algorithm(algorithm, graph)
    if algorithm == "RGDA1":
        return _legacy_canonicalizer(graph).to_hash(stats=stats)

    start = perf_counter()
    lines = sorted(_RDFC("sha256", max_work).canonical_statements(_quads(graph)))
    digest = sha256()
    for line in lines:
        digest.update(line.encode("utf-8", "_rdflib_nt_escape"))
    if stats is not None:
        stats["to_hash_runtime"] = perf_counter() - start
        stats["graph_digest"] = digest.hexdigest()
        stats["triple_count"] = len(lines)
    return int.from_bytes(digest.digest(), "big")


def isomorphic(
    graph1: Graph,
    graph2: Graph,
    *,
    algorithm: _CanonicalizationAlgorithm = "RDFC-1.0",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> bool:
    """Compare graphs or datasets up to a consistent renaming of blank nodes.

    Dataset graph names participate in RDFC-1.0. As with N-Quads, empty
    named graphs are omitted. A legacy ConjunctiveGraph supplies its union
    of triples. The deprecated RGDA1 algorithm accepts graphs only.

    Example:
        ```python
        >>> g1 = Graph().parse(format='n3', data='''
        ...     @prefix : <http://example.org/ns#> .
        ...     <http://example.org> :rel <http://example.org/a> .
        ...     <http://example.org> :rel <http://example.org/b> .
        ...     <http://example.org> :rel [ :label "A bnode." ] .
        ... ''')
        >>> g2 = Graph().parse(format='n3', data='''
        ...     @prefix ns: <http://example.org/ns#> .
        ...     <http://example.org> ns:rel [ ns:label "A bnode." ] .
        ...     <http://example.org> ns:rel <http://example.org/b>,
        ...             <http://example.org/a> .
        ... ''')
        >>> isomorphic(g1, g2)
        True
        >>> g3 = Graph().parse(format='n3', data='''
        ...     @prefix : <http://example.org/ns#> .
        ...     <http://example.org> :rel <http://example.org/a> .
        ...     <http://example.org> :rel <http://example.org/b> .
        ...     <http://example.org> :rel <http://example.org/c> .
        ... ''')
        >>> isomorphic(g1, g3)
        False

        ```
    """
    _check_algorithm(algorithm, graph1, graph2)
    if algorithm == "RGDA1":
        return (
            _legacy_canonicalizer(graph1).to_hash()
            == _legacy_canonicalizer(graph2).to_hash()
        )
    _check_max_work(max_work)
    if graph1 is graph2:
        return True

    def canonical_statements(graph: Graph) -> dict[str, None]:
        # Each input gets its own work budget. Only serialized output
        # needs the final sort and join.
        return _RDFC("sha256", max_work).canonical_statements(_quads(graph))

    return canonical_statements(graph1) == canonical_statements(graph2)


def to_canonical_graph(
    g1: Graph,
    stats: _Stats | None = None,
    *,
    algorithm: _CanonicalizationAlgorithm = "RDFC-1.0",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> ReadOnlyGraphAggregate:
    """Return a read-only graph with canonical blank node labels.

    Use to_canonical_dataset for a Dataset. The deprecated RGDA1 option preserves legacy labels
    and color refinement statistics.
    """
    _check_algorithm(algorithm, g1)
    if isinstance(g1, Dataset):
        raise ValueError("Use to_canonical_dataset() to preserve graph names")
    if algorithm == "RGDA1":
        return _legacy_canonicalizer(g1).canonical_graph(stats)
    graph = _graph(_canonical_quads(g1, max_work, stats))
    return ReadOnlyGraphAggregate([graph])


def _quads(graph: Graph) -> Iterator[_OptionalIdentifiedQuadType]:
    # ConjunctiveGraph represents a union of triples for graph comparison.
    # Only Dataset comparisons include graph names.
    if isinstance(graph, Dataset):
        default = graph.default_graph.identifier
        for s, p, o, name in graph.quads():
            yield s, p, o, None if name == default else name
    elif isinstance(graph, ConjunctiveGraph) and not graph.default_union:
        # Triple queries are limited to the default graph in this view.
        # Project all contexts instead. Repeated triples are deduplicated
        # by the canonicalizer, just as for a ReadOnlyGraphAggregate.
        for s, p, o, _ in graph.quads((None, None, None)):
            yield s, p, o, None
    else:
        for s, p, o in graph:
            yield s, p, o, None


def canonical_nquads(
    graph: Graph,
    *,
    hash_algorithm: str = "sha256",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> str:
    """Return RDFC-1.0 canonical N-Quads for a graph or dataset.

    A Graph (including a legacy ConjunctiveGraph union) supplies the default
    graph. A Dataset retains graph names across
    the entire dataset. Language tags are lowercased. The hash algorithm can
    be `sha256` (the standard default), `sha384` or `sha512`.

    Each N-degree call costs one unit of work. Searches with competing
    neighbors also cost one unit per distinct permutation.
    Exceeding the budget raises CanonicalizationError. The search may prune
    different paths depending on input order, so the work required can vary
    even when the canonical output is identical. Use None to disable the
    budget only for trusted inputs. Nested permutation searches are also
    subject to Python's recursion limit.
    """
    return _RDFC(hash_algorithm, max_work).serialize(_quads(graph))


def canonical_bnode_map(
    graph: Graph,
    *,
    hash_algorithm: str = "sha256",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> dict[BNode, BNode]:
    """Map input blank nodes to RDFC-1.0 BNodes, using canonical_nquads options."""
    return _RDFC(hash_algorithm, max_work).bnode_map(_quads(graph))


def _relabel(
    quads: Iterable[_OptionalIdentifiedQuadType], labels: dict[BNode, BNode]
) -> Iterator[_OptionalIdentifiedQuadType]:
    def term(node: Node) -> Node:
        if type(node) is URIRef or type(node) is Literal:
            return node
        if isinstance(node, BNode):
            return labels[node]
        if isinstance(node, URIRef):
            return URIRef(node)
        return node

    for s, p, o, name in quads:
        graph_name = term(name) if name is not None else None
        assert graph_name is None or isinstance(graph_name, IdentifiedNode)
        yield term(s), term(p), term(o), graph_name


def _canonical_quads(
    graph: Graph,
    max_work: int | None,
    stats: _Stats | None = None,
) -> Iterator[_OptionalIdentifiedQuadType]:
    # Store queries may assign new blank node identifiers on every read.
    start = perf_counter()
    quads = list(_quads(graph))
    labels = _RDFC("sha256", max_work).bnode_map(quads)
    if stats is not None:
        stats["triple_count"] = len(quads)
        stats["blank_node_count"] = len(labels)
        stats["canonicalize_triples_runtime"] = perf_counter() - start
    yield from _relabel(quads, labels)


def _dataset(quads: Iterable[_OptionalIdentifiedQuadType]) -> Dataset:
    result = Dataset()
    graphs: dict[IdentifiedNode, Graph] = {}
    default = []
    for s, p, o, name in quads:
        if name is None:
            default.append((s, p, o))
        else:
            if name not in graphs:
                graphs[name] = result.graph(name)
            graphs[name].add((s, p, o))
    # A Dataset can use a custom default graph, leaving RDFLib's usual
    # default identifier available as a real graph name. Keep them separate.
    if DATASET_DEFAULT_GRAPH_ID in graphs:
        i = 1
        while (identifier := URIRef(f"{DATASET_DEFAULT_GRAPH_ID}:{i}")) in graphs:
            i += 1
        result.default_graph = result.graph(identifier)
    result.default_graph += default
    return result


def to_canonical_dataset(
    graph: Graph, *, max_work: int | None = _DEFAULT_MAX_WORK
) -> Dataset:
    """Return a new Dataset with RDFC-1.0 labels shared across all graphs.

    As in N-Quads, empty named graphs have no representation.
    """
    return _dataset(_canonical_quads(graph, max_work))


_Ground = dict[str, _OptionalIdentifiedQuadType]
_QuadSet = set[_OptionalIdentifiedQuadType]
_Components = dict[tuple[str, int], tuple[_QuadSet, list[BNode]]]


def _components(graph: Graph, max_work: int | None) -> tuple[_Ground, _Components]:
    """Index connected blank-node components by canonical bytes and occurrence."""
    state = _RDFC("sha256", max_work)
    ground: _Ground = {}
    mentions: dict[BNode, list[_OptionalIdentifiedQuadType]] = defaultdict(list)
    for quad in _quads(graph):
        nodes = {node for node in quad if _is_blank_node(node)}
        if not nodes:
            # Different URIRef subclasses may denote the same RDF IRI.
            ground[_ground_line(quad)] = quad
        for node in nodes:
            mentions[node].append(quad)

    result: _Components = {}
    counts: dict[str, int] = defaultdict(int)
    for root in list(mentions):
        if root not in mentions:
            continue
        pending = [root]
        part: _QuadSet = set()
        while pending:
            for quad in mentions.pop(pending.pop(), ()):
                if quad in part:
                    continue
                part.add(quad)
                pending.extend(
                    node for node in quad if _is_blank_node(node) and node in mentions
                )
        key, order = state.component(part)
        result[key, counts[key]] = part, order
        counts[key] += 1
    return ground, result


def _graph(quads: Iterable[_OptionalIdentifiedQuadType]) -> Graph:
    graph = Graph()
    graph += ((s, p, o) for s, p, o, _ in quads)
    return graph


def graph_diff(
    g1: Graph,
    g2: Graph,
    *,
    algorithm: _CanonicalizationAlgorithm = "RDFC-1.0",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> tuple[Graph, Graph, Graph]:
    """Return common, left-only and right-only statements.

    RDFC-1.0 matches whole components connected through blank nodes, including
    graph names. Each copy matches at most once. An edit within a component
    reports the entire old and new components. Labels are local to the diff.
    Dataset inputs yield three Datasets. The deprecated RGDA1 option retains the legacy graph diff.
    """
    _check_algorithm(algorithm, g1, g2)
    if algorithm == "RGDA1":
        cg1 = _legacy_canonicalizer(g1).canonical_graph()
        cg2 = _legacy_canonicalizer(g2).canonical_graph()
        return cg1 * cg2, cg1 - cg2, cg2 - cg1

    left, parts1 = _components(g1, max_work)
    right, parts2 = _components(g2, max_work)
    both = {left[key] for key in left.keys() & right.keys()}
    removed = {left[key] for key in left.keys() - right.keys()}
    added = {right[key] for key in right.keys() - left.keys()}
    # Give corresponding copies the same labels, and unrelated copies
    # disjoint labels so that the results can be safely recombined.
    offset = 0
    for key in sorted(parts1.keys() | parts2.keys()):
        if key in parts1:
            part, nodes = parts1[key]
            target = both if key in parts2 else removed
        else:
            part, nodes = parts2[key]
            target = added
        labels = {node: BNode(f"c14n{offset + i}") for i, node in enumerate(nodes)}
        target.update(_relabel(part, labels))
        offset += len(nodes)
    build = _dataset if isinstance(g1, Dataset) or isinstance(g2, Dataset) else _graph
    return build(both), build(removed), build(added)


_MOCK_BNODE = BNode()


def similar(g1: Graph, g2: Graph):
    """Checks if the two graphs are "similar".

    Checks if the two graphs are "similar", by comparing sorted triples where
    all bnodes have been replaced by a singular mock bnode (the
    `_MOCK_BNODE`).

    This is a much cheaper, but less reliable, alternative to the comparison
    algorithm in `isomorphic`.
    """
    return all(t1 == t2 for (t1, t2) in _squashed_graphs_triples(g1, g2))


def _squashed_graphs_triples(g1: Graph, g2: Graph):
    for t1, t2 in zip(sorted(_squash_graph(g1)), sorted(_squash_graph(g2))):
        yield t1, t2


def _squash_graph(graph: Graph):
    return (_squash_bnodes(triple) for triple in graph)


def _squash_bnodes(triple):
    return tuple((isinstance(t, BNode) and _MOCK_BNODE) or t for t in triple)
