"""
A collection of utilities for canonicalizing and inspecting graphs.

These utilities compare graphs independently of their blank node identifiers.

Warning: the time to canonicalize bnodes may increase exponentially on
degenerate larger graphs. Use with care!

The default algorithm is [RDFC-1.0](https://www.w3.org/TR/rdf-canon/).
Use `algorithm="RGDA1"` for the previous graph labels and digests.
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
    "IsomorphicGraph",
    "to_isomorphic",
    "isomorphic",
    "to_canonical_graph",
    "graph_diff",
    "similar",
]

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from hashlib import sha256
from typing import (
    TYPE_CHECKING,
    Optional,
    Union,
)

from rdflib._rdfc import (
    _RDFC,
    CanonicalizationError,
    _check_max_work,
    _ground_line,
    _is_blank_node,
)
from rdflib.graph import (
    _DEFAULT_MAX_WORK,
    DATASET_DEFAULT_GRAPH_ID,
    ConjunctiveGraph,
    Dataset,
    Graph,
    ReadOnlyGraphAggregate,
    _CanonicalizationAlgorithm,
    _OptionalIdentifiedQuadType,
    _TripleType,
)
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef

if TYPE_CHECKING:
    from _hashlib import HASH


def _total_seconds(td):
    result = td.days * 24 * 60 * 60
    result += td.seconds
    result += td.microseconds / 1000000.0
    return result


class _runtime:  # noqa: N801
    def __init__(self, label):
        self.label = label

    def __call__(self, f):
        if self.label is None:
            self.label = f.__name__ + "_runtime"

        def wrapped_f(*args, **kwargs):
            start = datetime.now()
            result = f(*args, **kwargs)
            if "stats" in kwargs and kwargs["stats"] is not None:
                stats = kwargs["stats"]
                stats[self.label] = _total_seconds(datetime.now() - start)
            return result

        return wrapped_f


class _call_count:  # noqa: N801
    def __init__(self, label):
        self.label = label

    def __call__(self, f):
        if self.label is None:
            self.label = f.__name__ + "_runtime"

        def wrapped_f(*args, **kwargs):
            if "stats" in kwargs and kwargs["stats"] is not None:
                stats = kwargs["stats"]
                if self.label not in stats:
                    stats[self.label] = 0
                stats[self.label] += 1
            return f(*args, **kwargs)

        return wrapped_f


def _check_algorithm(algorithm: str, graph: Graph) -> None:
    if algorithm not in ("RDFC-1.0", "RGDA1"):
        raise ValueError(f"Unknown canonicalization algorithm: {algorithm!r}")
    if algorithm == "RGDA1" and isinstance(graph, Dataset):
        raise ValueError("RGDA1 supports graphs only")


class IsomorphicGraph(ConjunctiveGraph):
    """A graph with isomorphism-based equality and integer digests.

    RDFC-1.0 uses SHA-256 of canonical N-Quads. Select `algorithm="RGDA1"`
    for the original graph digest.

    An implementation of RGDA1 (publication below),
    a combination of Sayers & Karp's graph digest algorithm using
    sum and SHA-256 <http://www.hpl.hp.com/techreports/2003/HPL-2003-235R1.pdf>
    and traces <http://pallini.di.uniroma1.it>, an average case
    polynomial time algorithm for graph canonicalization.

    McCusker, J. P. (2015). WebSig: A Digital Signature Framework for the Web.
    Rensselaer Polytechnic Institute, Troy, NY.
    http://gradworks.umi.com/3727015.pdf
    """

    def __init__(self, *, algorithm: _CanonicalizationAlgorithm = "RDFC-1.0", **kwargs):
        super().__init__(**kwargs)
        _check_algorithm(algorithm, self)
        self.algorithm = algorithm
        # Stores distinguish contexts by identifier, even when two wrappers
        # see the same union. Reuse one plain graph across bulk writes.
        # Dataset.graph() may change its base, so keep it separate from
        # the wrapper's default graph.
        self._identifier_graph = Graph(
            store=self.store,
            identifier=self.identifier,
            bind_namespaces=self._bind_namespaces,
        )

    def _as_context(self, target: Graph) -> Graph:
        if target.store is self.store:
            return self._identifier_graph
        if isinstance(target, ConjunctiveGraph):
            return target.get_context(self.identifier)
        # Graph.addN only accepts a matching graph identifier.
        return target

    def __eq__(self, other):
        """Graph isomorphism testing."""
        if not isinstance(other, IsomorphicGraph):
            return False
        # Equality must be transitive even for wrappers with different digest
        # preferences. Explicit isomorphic(..., algorithm=...) selects RGDA1.
        return isomorphic(self, other)

    def __ne__(self, other):
        """Negative graph isomorphism testing."""
        return not self.__eq__(other)

    def __hash__(self):
        # Equal wrappers can have different identifiers. A content hash
        # would change on mutation and recursively query the Memory store.
        return hash(IsomorphicGraph)

    def graph_digest(
        self,
        stats: Stats | None = None,
        *,
        algorithm: _CanonicalizationAlgorithm | None = None,
        max_work: int | None = _DEFAULT_MAX_WORK,
    ) -> int:
        """Synonym for IsomorphicGraph.internal_hash."""
        return self.internal_hash(stats=stats, algorithm=algorithm, max_work=max_work)

    def internal_hash(
        self,
        stats: Stats | None = None,
        *,
        algorithm: _CanonicalizationAlgorithm | None = None,
        max_work: int | None = _DEFAULT_MAX_WORK,
    ) -> int:
        """
        This is defined instead of `__hash__` to avoid a circular recursion
        scenario with the Memory store for rdflib which requires a hash lookup
        in order to return a generator of triples.
        """
        if algorithm is None:
            algorithm = self.algorithm
        _check_algorithm(algorithm, self)
        if algorithm == "RGDA1":
            return _TripleCanonicalizer(self).to_hash(stats=stats)
        start = datetime.now()
        digest = sha256(
            canonical_nquads(self, max_work=max_work).encode(
                "utf-8", "_rdflib_nt_escape"
            )
        )
        if stats is not None:
            stats["to_hash_runtime"] = _total_seconds(datetime.now() - start)
            stats["graph_digest"] = digest.hexdigest()
            stats["triple_count"] = len(self)
        return int.from_bytes(digest.digest(), "big")


HashFunc = Callable[[str], int]
ColorItem = tuple[Union[int, str], URIRef, Union[int, str]]
ColorItemTuple = tuple[ColorItem, ...]
HashCache = Optional[dict[ColorItemTuple, str]]
Stats = dict[str, Union[int, float, str]]


class Color:
    def __init__(
        self,
        nodes: list[IdentifiedNode],
        hashfunc: HashFunc,
        color: ColorItemTuple = (),
        hash_cache: HashCache = None,
    ):
        if hash_cache is None:
            hash_cache = {}
        self._hash_cache = hash_cache
        self.color = color
        self.nodes = nodes
        self.hashfunc = hashfunc
        self._hash_color = None

    def __str__(self):
        nodes, color = self.key()
        return "Color %s (%s nodes)" % (color, nodes)

    def key(self):
        return (len(self.nodes), self.hash_color())

    def hash_color(self, color: tuple[ColorItem, ...] | None = None) -> str:
        if color is None:
            color = self.color
        if color in self._hash_cache:
            return self._hash_cache[color]

        def stringify(x):
            if isinstance(x, Node):
                return x.n3()
            else:
                return str(x)

        if isinstance(color, Node):
            return stringify(color)
        value = 0
        for triple in color:
            value += self.hashfunc(" ".join([stringify(x) for x in triple]))
        val: str = "%x" % value
        self._hash_cache[color] = val
        return val

    def distinguish(self, W: Color, graph: Graph):  # noqa: N803
        colors: dict[str, Color] = {}
        for n in self.nodes:
            new_color: tuple[ColorItem, ...] = list(self.color)  # type: ignore[assignment]
            for node in W.nodes:
                new_color += [  # type: ignore[operator]
                    (1, p, W.hash_color()) for s, p, o in graph.triples((n, None, node))
                ]
                new_color += [  # type: ignore[operator]
                    (W.hash_color(), p, 3) for s, p, o in graph.triples((node, None, n))
                ]
            new_color = tuple(new_color)
            new_hash_color = self.hash_color(new_color)

            if new_hash_color not in colors:
                c = Color([], self.hashfunc, new_color, hash_cache=self._hash_cache)
                colors[new_hash_color] = c
            colors[new_hash_color].nodes.append(n)
        return colors.values()

    def discrete(self):
        return len(self.nodes) == 1

    def copy(self):
        return Color(
            self.nodes[:], self.hashfunc, self.color, hash_cache=self._hash_cache
        )


_HashT = Callable[[], "HASH"]


class _TripleCanonicalizer:
    def __init__(self, graph: Graph, hashfunc: _HashT = sha256):
        self.graph = graph

        def _hashfunc(s: str):
            h = hashfunc()
            h.update(str(s).encode("utf8"))
            return int(h.hexdigest(), 16)

        self._hash_cache: HashCache = {}
        self.hashfunc = _hashfunc

    def _discrete(self, coloring: list[Color]) -> bool:
        return len([c for c in coloring if not c.discrete()]) == 0

    def _initial_color(self) -> list[Color]:
        """Finds an initial color for the graph.

        Finds an initial color of the graph by finding all blank nodes and
        non-blank nodes that are adjacent. Nodes that are not adjacent to blank
        nodes are not included, as they are a) already colored (by URI or literal)
        and b) do not factor into the color of any blank node.
        """
        bnodes: set[BNode] = set()
        others = set()
        self._neighbors = defaultdict(set)
        for s, p, o in self.graph:
            nodes = set([s, p, o])
            b = set([x for x in nodes if isinstance(x, BNode)])
            if len(b) > 0:
                others |= nodes - b
                bnodes |= b
                if isinstance(s, BNode):
                    self._neighbors[s].add(o)
                if isinstance(o, BNode):
                    self._neighbors[o].add(s)
                if isinstance(p, BNode):
                    self._neighbors[p].add(s)
                    self._neighbors[p].add(p)
        if len(bnodes) > 0:
            return [Color(list(bnodes), self.hashfunc, hash_cache=self._hash_cache)] + [
                # type error: List item 0 has incompatible type "Union[IdentifiedNode, Literal]"; expected "IdentifiedNode"
                # type error: Argument 3 to "Color" has incompatible type "Union[IdentifiedNode, Literal]"; expected "tuple[tuple[Union[int, str], URIRef, Union[int, str]], ...]"
                Color([x], self.hashfunc, x, hash_cache=self._hash_cache)  # type: ignore[list-item, arg-type]
                for x in others
            ]
        else:
            return []

    def _individuate(self, color, individual):
        new_color = list(color.color)
        new_color.append((len(color.nodes),))

        color.nodes.remove(individual)
        c = Color(
            [individual], self.hashfunc, tuple(new_color), hash_cache=self._hash_cache
        )
        return c

    def _get_candidates(self, coloring: list[Color]) -> Iterator[tuple[Node, Color]]:
        for c in [c for c in coloring if not c.discrete()]:
            for node in c.nodes:
                yield node, c

    def _refine(self, coloring: list[Color], sequence: list[Color]) -> list[Color]:
        sequence = sorted(sequence, key=lambda x: x.key(), reverse=True)
        coloring = coloring[:]
        while len(sequence) > 0 and not self._discrete(coloring):
            W = sequence.pop()  # noqa: N806
            for c in coloring[:]:
                if len(c.nodes) > 1 or isinstance(c.nodes[0], BNode):
                    colors = sorted(
                        c.distinguish(W, self.graph),
                        key=lambda x: x.key(),
                        reverse=True,
                    )
                    coloring.remove(c)
                    coloring.extend(colors)
                    try:
                        si = sequence.index(c)
                        sequence = sequence[:si] + colors + sequence[si + 1 :]
                    except ValueError:
                        sequence = colors[1:] + sequence
        combined_colors: list[Color] = []
        combined_color_map: dict[str, Color] = dict()
        for color in coloring:
            color_hash = color.hash_color()
            # This is a hash collision, and be combined into a single color for individuation.
            if color_hash in combined_color_map:
                combined_color_map[color_hash].nodes.extend(color.nodes)
            else:
                combined_colors.append(color)
                combined_color_map[color_hash] = color
        return combined_colors

    @_runtime("to_hash_runtime")
    def to_hash(self, stats: Stats | None = None):
        result = 0
        for triple in self.canonical_triples(stats=stats):
            result += self.hashfunc(" ".join([x.n3() for x in triple]))
        if stats is not None:
            stats["graph_digest"] = "%x" % result
        return result

    def _experimental_path(self, coloring: list[Color]) -> list[Color]:
        coloring = [c.copy() for c in coloring]
        while not self._discrete(coloring):
            color = [x for x in coloring if not x.discrete()][0]
            node = color.nodes[0]
            new_color = self._individuate(color, node)
            coloring.append(new_color)
            coloring = self._refine(coloring, [new_color])
        return coloring

    def _create_generator(
        self,
        colorings: list[list[Color]],
        groupings: dict[Node, set[Node]] | None = None,
    ) -> dict[Node, set[Node]]:
        if not groupings:
            groupings = defaultdict(set)
        for group in zip(*colorings):
            g = set([c.nodes[0] for c in group])
            for n in group:
                g |= groupings[n]
            for n in g:
                groupings[n] = g
        return groupings

    @_call_count("individuations")
    def _traces(
        self,
        coloring: list[Color],
        stats: Stats | None = None,
        depth: list[int] = [0],
    ) -> list[Color]:
        if stats is not None and "prunings" not in stats:
            stats["prunings"] = 0
        depth[0] += 1
        candidates = self._get_candidates(coloring)
        best: list[list[Color]] = []
        best_score = None
        best_experimental_score = None
        last_coloring = None
        generator: dict[Node, set[Node]] = defaultdict(set)
        visited: set[Node] = set()
        for candidate, color in candidates:
            if candidate in generator:
                v = generator[candidate] & visited
                if len(v) > 0:
                    visited.add(candidate)
                    continue
            visited.add(candidate)
            coloring_copy: list[Color] = []
            color_copy = None
            for c in coloring:
                c_copy = c.copy()
                coloring_copy.append(c_copy)
                if c == color:
                    color_copy = c_copy
            new_color = self._individuate(color_copy, candidate)
            coloring_copy.append(new_color)
            refined_coloring = self._refine(coloring_copy, [new_color])
            color_score = tuple([c.key() for c in refined_coloring])
            experimental = self._experimental_path(coloring_copy)
            experimental_score = set([c.key() for c in experimental])
            if last_coloring:
                # type error: Statement is unreachable
                generator = self._create_generator(
                    [last_coloring, experimental], generator
                )
            last_coloring = experimental
            if best_score is None or best_score < color_score:
                best = [refined_coloring]
                best_score = color_score
                best_experimental_score = experimental_score
            elif best_score > color_score:
                # prune this branch.
                if stats is not None and isinstance(stats["prunings"], int):
                    stats["prunings"] += 1
            elif experimental_score != best_experimental_score:
                best.append(refined_coloring)
            else:
                # prune this branch.
                if stats is not None and isinstance(stats["prunings"], int):
                    stats["prunings"] += 1
        discrete: list[list[Color]] = [x for x in best if self._discrete(x)]
        if len(discrete) == 0:
            best_score = None
            best_depth = None
            for coloring in best:
                d = [depth[0]]
                new_color = self._traces(coloring, stats=stats, depth=d)
                color_score = tuple([c.key() for c in refined_coloring])
                if best_score is None or color_score > best_score:
                    discrete = [new_color]
                    best_score = color_score
                    best_depth = d[0]
            depth[0] = best_depth  # type: ignore[assignment]
        return discrete[0]

    def canonical_triples(self, stats: Stats | None = None):
        if stats is not None:
            start_coloring = datetime.now()
        coloring = self._initial_color()
        if stats is not None:
            stats["triple_count"] = len(self.graph)
            stats["adjacent_nodes"] = max(0, len(coloring) - 1)
        coloring = self._refine(coloring, coloring[:])
        if stats is not None:
            stats["initial_coloring_runtime"] = _total_seconds(
                datetime.now() - start_coloring
            )
            stats["initial_color_count"] = len(coloring)

        if not self._discrete(coloring):
            depth = [0]
            coloring = self._traces(coloring, stats=stats, depth=depth)
            if stats is not None:
                stats["tree_depth"] = depth[0]
        elif stats is not None:
            stats["individuations"] = 0
            stats["tree_depth"] = 0
        if stats is not None:
            stats["color_count"] = len(coloring)

        bnode_labels: dict[Node, str] = dict(
            [(c.nodes[0], c.hash_color()) for c in coloring]
        )
        if stats is not None:
            stats["canonicalize_triples_runtime"] = _total_seconds(
                datetime.now() - start_coloring
            )
        for triple in self.graph:
            result = tuple(self._canonicalize_bnodes(triple, bnode_labels))
            yield result

    def _canonicalize_bnodes(
        self,
        triple: _TripleType,
        labels: dict[Node, str],
    ):
        for term in triple:
            if isinstance(term, BNode):
                yield BNode(value="cb%s" % labels[term])
            else:
                yield term


def to_isomorphic(
    graph: Graph, *, algorithm: _CanonicalizationAlgorithm = "RDFC-1.0"
) -> IsomorphicGraph:
    """Return a graph wrapper with isomorphism-based equality and digests."""
    if isinstance(graph, Dataset):
        raise ValueError("Use isomorphic() to compare datasets with named graphs")
    if isinstance(graph, IsomorphicGraph) and graph.algorithm == algorithm:
        return graph
    result = IsomorphicGraph(identifier=graph.identifier, algorithm=algorithm)
    result += ((s, p, o) for s, p, o, _ in _quads(graph))
    return result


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
    of triples. RGDA1 accepts graphs only.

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
    _check_algorithm(algorithm, graph1)
    _check_algorithm(algorithm, graph2)
    if algorithm == "RGDA1":
        return (
            _TripleCanonicalizer(graph1).to_hash()
            == _TripleCanonicalizer(graph2).to_hash()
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
    stats: Stats | None = None,
    *,
    algorithm: _CanonicalizationAlgorithm = "RDFC-1.0",
    max_work: int | None = _DEFAULT_MAX_WORK,
) -> ReadOnlyGraphAggregate:
    """Return a read-only graph with canonical blank node labels.

    Use to_canonical_dataset for a Dataset. RGDA1 preserves legacy labels
    and color refinement statistics.
    """
    _check_algorithm(algorithm, g1)
    if isinstance(g1, Dataset):
        raise ValueError("Use to_canonical_dataset() to preserve graph names")
    if algorithm == "RGDA1":
        graph = Graph()
        graph += _TripleCanonicalizer(g1).canonical_triples(stats=stats)
    else:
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
    stats: Stats | None = None,
) -> Iterator[_OptionalIdentifiedQuadType]:
    # Store queries may assign new blank node identifiers on every read.
    start = datetime.now()
    quads = list(_quads(graph))
    labels = _RDFC("sha256", max_work).bnode_map(quads)
    if stats is not None:
        stats["triple_count"] = len(quads)
        stats["blank_node_count"] = len(labels)
        stats["canonicalize_triples_runtime"] = _total_seconds(datetime.now() - start)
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
    Dataset inputs yield three Datasets. RGDA1 retains the legacy graph diff.
    """
    _check_algorithm(algorithm, g1)
    _check_algorithm(algorithm, g2)
    if algorithm == "RGDA1":
        cg1 = to_canonical_graph(g1, algorithm=algorithm)
        cg2 = to_canonical_graph(g2, algorithm=algorithm)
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
