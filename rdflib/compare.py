"""
A collection of utilities for canonicalizing and inspecting graphs.

Among other things, they solve of the problem of deterministic bnode
comparisons.

Warning: the time to canonicalize bnodes may increase exponentially on
degenerate larger graphs. Use with care!

Example of comparing two graphs:

```python
>>> g1 = Graph().parse(format='n3', data='''
...     @prefix : <http://example.org/ns#> .
...     <http://example.org> :rel
...         <http://example.org/same>,
...         [ :label "Same" ],
...         <http://example.org/a>,
...         [ :label "A" ] .
... ''')
>>> g2 = Graph().parse(format='n3', data='''
...     @prefix : <http://example.org/ns#> .
...     <http://example.org> :rel
...         <http://example.org/same>,
...         [ :label "Same" ],
...         <http://example.org/b>,
...         [ :label "B" ] .
... ''')
>>>
>>> iso1 = to_isomorphic(g1)
>>> iso2 = to_isomorphic(g2)

```

These are not isomorphic

```python
>>> iso1 == iso2
False

```

Diff the two graphs:

```python
>>> in_both, in_first, in_second = graph_diff(iso1, iso2)

```

Present in both:

```python
>>> def dump_nt_sorted(g):
...     for l in sorted(g.serialize(format='nt').splitlines()):
...         if l: print(l.decode('ascii'))
>>> dump_nt_sorted(in_both) #doctest: +SKIP
<http://example.org>
    <http://example.org/ns#rel> <http://example.org/same> .
<http://example.org>
    <http://example.org/ns#rel> _:cbcaabaaba17fecbc304a64f8edee4335e .
_:cbcaabaaba17fecbc304a64f8edee4335e
    <http://example.org/ns#label> "Same" .
```

Only in first:

```python
>>> dump_nt_sorted(in_first) #doctest: +SKIP
<http://example.org>
    <http://example.org/ns#rel> <http://example.org/a> .
<http://example.org>
    <http://example.org/ns#rel> _:cb124e4c6da0579f810c0ffe4eff485bd9 .
_:cb124e4c6da0579f810c0ffe4eff485bd9
    <http://example.org/ns#label> "A" .
```

Only in second:

```python
>>> dump_nt_sorted(in_second) #doctest: +SKIP
<http://example.org>
    <http://example.org/ns#rel> <http://example.org/b> .
<http://example.org>
    <http://example.org/ns#rel> _:cb558f30e21ddfc05ca53108348338ade8 .
_:cb558f30e21ddfc05ca53108348338ade8
    <http://example.org/ns#label> "B" .
```
"""

from __future__ import annotations

# TODO:
# - Doesn't handle quads.
# - Add warning and/or safety mechanism before working on large graphs?
# - use this in existing Graph.isomorphic?

__all__ = [
    "IsomorphicGraph",
    "to_isomorphic",
    "isomorphic",
    "to_canonical_graph",
    "graph_diff",
    "similar",
]

from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import datetime
from hashlib import sha256
from typing import (
    TYPE_CHECKING,
    Any,
    Optional,
    Union,
)

from rdflib.graph import ConjunctiveGraph, Graph, ReadOnlyGraphAggregate, _TripleType
from rdflib.term import BNode, IdentifiedNode, Node, URIRef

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


class IsomorphicGraph(ConjunctiveGraph):
    """An implementation of the RGDA1 graph digest algorithm.

    An implementation of RGDA1 (publication below),
    a combination of Sayers & Karp's graph digest algorithm using
    sum and SHA-256 <http://www.hpl.hp.com/techreports/2003/HPL-2003-235R1.pdf>
    and traces <http://pallini.di.uniroma1.it>, an average case
    polynomial time algorithm for graph canonicalization.

    McCusker, J. P. (2015). WebSig: A Digital Signature Framework for the Web.
    Rensselaer Polytechnic Institute, Troy, NY.
    http://gradworks.umi.com/3727015.pdf
    """

    def __init__(self, **kwargs):
        super(IsomorphicGraph, self).__init__(**kwargs)

    def __eq__(self, other):
        """Graph isomorphism testing."""
        if not isinstance(other, IsomorphicGraph):
            return False
        elif len(self) != len(other):
            return False
        return self.internal_hash() == other.internal_hash()

    def __ne__(self, other):
        """Negative graph isomorphism testing."""
        return not self.__eq__(other)

    def __hash__(self):
        return super(IsomorphicGraph, self).__hash__()

    def graph_digest(self, stats=None):
        """Synonym for IsomorphicGraph.internal_hash."""
        return self.internal_hash(stats=stats)

    def internal_hash(self, stats=None):
        """
        This is defined instead of `__hash__` to avoid a circular recursion
        scenario with the Memory store for rdflib which requires a hash lookup
        in order to return a generator of triples.
        """
        return _TripleCanonicalizer(self).to_hash(stats=stats)


HashFunc = Callable[[str], int]
ColorItem = tuple[Union[int, str], URIRef, Union[int, str]]
ColorItemTuple = tuple[ColorItem, ...]
HashCache = Optional[dict[Any, Any]]
Stats = dict[str, Union[int, str]]


class Color:
    def __init__(
        self,
        nodes: list[IdentifiedNode],
        hashfunc: HashFunc,
        color: ColorItemTuple | Node = (),
        hash_cache: dict[Any, int] | None = None,
        hash_value: int | None = None,
        hash_str: str | None = None,
        is_bnode: bool = True,
    ):
        if hash_cache is None:
            hash_cache = {}
        self._hash_cache: dict[Any, int] = hash_cache
        self.color = color
        self.nodes = nodes
        self.hashfunc = hashfunc
        self._is_bnode = is_bnode
        if hash_str is not None and hash_value is not None:
            self._hash_value = hash_value
            self._hash_str = hash_str
        elif isinstance(color, Node):
            self._hash_value = 0
            self._hash_str = color.n3()
            self._is_bnode = False
        elif color == ():
            self._hash_value = 0
            self._hash_str = "0"
        else:
            val = self._compute_tuple_hash(color)
            self._hash_value = val
            self._hash_str = "%x" % val

    def _compute_tuple_hash(self, color: ColorItemTuple) -> int:
        value = 0
        for triple in color:
            value += self._item_hash(triple)
        return value

    def _item_hash(self, item: Any) -> int:
        key = ("item", item)
        cached = self._hash_cache.get(key)
        if cached is not None:
            return cached
        if isinstance(item, Node):
            s = item.n3()
        elif isinstance(item, tuple):
            s = " ".join(x.n3() if isinstance(x, Node) else str(x) for x in item)
        else:
            s = str(item)
        val = self.hashfunc(s)
        self._hash_cache[key] = val
        return val

    def __str__(self):
        nodes, color = self.key()
        return "Color %s (%s nodes)" % (color, nodes)

    def key(self):
        return (len(self.nodes), self.hash_color())

    def hash_color(self, color: tuple[ColorItem, ...] | None = None) -> str:
        if color is None:
            return self._hash_str
        if isinstance(color, Node):
            return color.n3()
        return "%x" % self._compute_tuple_hash(color)

    def discrete(self):
        return len(self.nodes) == 1

    def copy(self):
        return Color(
            self.nodes[:],
            self.hashfunc,
            self.color,
            hash_cache=self._hash_cache,
            hash_value=self._hash_value,
            hash_str=self._hash_str,
            is_bnode=self._is_bnode,
        )


_HashT = Callable[[], "HASH"]


class _TripleCanonicalizer:
    def __init__(self, graph: Graph, hashfunc: _HashT = sha256):
        self.graph = graph

        def _hashfunc(s: str):
            h = hashfunc()
            h.update(str(s).encode("utf8"))
            return int(h.hexdigest(), 16)

        self._hash_cache: dict[Any, int] = {}
        self.hashfunc = _hashfunc
        self._nbr_to_bnodes: dict[Node, list[tuple[BNode, bool, Node]]] = defaultdict(
            list
        )

    def _discrete(self, coloring: list[Color]) -> bool:
        return len([c for c in coloring if not c.discrete()]) == 0

    def _triple_hash(self, is_out: bool, p: Node, neighbor_hash: str) -> int:
        key = (is_out, p, neighbor_hash)
        cached = self._hash_cache.get(key)
        if cached is not None:
            return cached
        if is_out:
            s = f"1 {p.n3()} {neighbor_hash}"
        else:
            s = f"{neighbor_hash} {p.n3()} 3"
        val = self.hashfunc(s)
        self._hash_cache[key] = val
        return val

    def _initial_color(self) -> list[Color]:
        """Finds an initial color for the graph.

        Finds an initial color of the graph by finding all blank nodes and
        non-blank nodes that are adjacent. Nodes that are not adjacent to blank
        nodes are not included, as they are a) already colored (by URI or literal)
        and b) do not factor into the color of any blank node.
        """
        bnodes: set[BNode] = set()
        others: set[Node] = set()
        self._nbr_to_bnodes = defaultdict(list)
        for s, p, o in self.graph:
            s_is_b = isinstance(s, BNode)
            p_is_b = isinstance(p, BNode)
            o_is_b = isinstance(o, BNode)
            if s_is_b or p_is_b or o_is_b:
                if not s_is_b:
                    others.add(s)
                else:
                    bnodes.add(s)  # type: ignore[arg-type]
                    self._nbr_to_bnodes[o].append((s, True, p))  # type: ignore[arg-type]
                if not p_is_b:
                    others.add(p)
                else:
                    bnodes.add(p)  # type: ignore[arg-type]
                if not o_is_b:
                    others.add(o)
                else:
                    bnodes.add(o)  # type: ignore[arg-type]
                    self._nbr_to_bnodes[s].append((o, False, p))  # type: ignore[arg-type]

        if len(bnodes) > 0:
            return [
                Color(
                    list(bnodes),
                    self.hashfunc,
                    hash_cache=self._hash_cache,
                    is_bnode=True,
                )
            ] + [
                # type error: List item 0 has incompatible type "Union[IdentifiedNode, Literal]"; expected "IdentifiedNode"
                Color(
                    [x],  # type: ignore[list-item]
                    self.hashfunc,
                    x,
                    hash_cache=self._hash_cache,
                    is_bnode=False,
                )
                for x in others
            ]
        else:
            return []

    def _individuate(self, color: Color, individual: IdentifiedNode) -> Color:
        marker_str = str(len(color.nodes))
        marker_key = ("indiv", marker_str)
        marker_hash = self._hash_cache.get(marker_key)
        if marker_hash is None:
            marker_hash = self.hashfunc(marker_str)
            self._hash_cache[marker_key] = marker_hash

        color.nodes.remove(individual)
        new_val = color._hash_value + marker_hash
        return Color(
            [individual],
            self.hashfunc,
            hash_cache=self._hash_cache,
            hash_value=new_val,
            hash_str="%x" % new_val,
            is_bnode=True,
        )

    def _get_candidates(
        self, coloring: list[Color]
    ) -> Iterator[tuple[IdentifiedNode, Color]]:
        for c in [c for c in coloring if not c.discrete()]:
            for node in c.nodes:
                yield node, c

    def _run_worklist(
        self, coloring: list[Color], sequence: list[Color]
    ) -> list[Color]:
        sequence = sorted(sequence, key=lambda x: x.key(), reverse=True)
        in_sequence: set[Color] = set(sequence)
        node_to_color: dict[BNode, Color] = {}
        for c in coloring:
            if c._is_bnode:
                for n in c.nodes:
                    if isinstance(n, BNode):
                        node_to_color[n] = c

        while len(sequence) > 0:
            W = sequence.pop()  # noqa: N806
            in_sequence.discard(W)
            w_hash = W.hash_color()
            deltas: dict[BNode, int] = defaultdict(int)
            for w_node in W.nodes:
                for b_node, is_out, p in self._nbr_to_bnodes.get(w_node, ()):
                    if b_node in node_to_color:
                        deltas[b_node] += self._triple_hash(is_out, p, w_hash)
            if not deltas:
                continue

            affected_set: set[Color] = {node_to_color[b_node] for b_node in deltas}
            affected_colors = [c for c in coloring if c in affected_set]

            for c in affected_colors:
                groups: dict[str, Color] = {}
                for n in c.nodes:
                    d = deltas.get(n, 0) if isinstance(n, BNode) else 0
                    if d == 0:
                        new_val = c._hash_value
                        new_hash = c._hash_str
                    else:
                        new_val = c._hash_value + d
                        new_hash = "%x" % new_val
                    sub = groups.get(new_hash)
                    if sub is None:
                        sub = Color(
                            [],
                            self.hashfunc,
                            hash_cache=self._hash_cache,
                            hash_value=new_val,
                            hash_str=new_hash,
                            is_bnode=True,
                        )
                        groups[new_hash] = sub
                    sub.nodes.append(n)
                    if isinstance(n, BNode):
                        node_to_color[n] = sub
                colors = sorted(
                    groups.values(),
                    key=lambda x: (
                        1 if x._hash_value == 0 else 0,
                        len(x.nodes),
                        x.hash_color(),
                    ),
                    reverse=True,
                )
                coloring.remove(c)
                coloring.extend(colors)
                if c in in_sequence:
                    si = sequence.index(c)
                    in_sequence.remove(c)
                    sequence[si : si + 1] = colors
                    in_sequence.update(colors)
                elif len(colors) > 1:
                    sequence = colors + sequence
                    in_sequence.update(colors)
        return coloring

    def _refine(self, coloring: list[Color], sequence: list[Color]) -> list[Color]:
        if not coloring:
            return []

        refined = self._run_worklist(coloring[:], sequence)

        combined_colors: list[Color] = []
        combined_color_map: dict[str, Color] = {}
        for color in refined:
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
        sorted_colorings = [sorted(col, key=lambda x: x.key()) for col in colorings]
        for group in zip(*sorted_colorings):
            g = set([c.nodes[0] for c in group])
            for node in list(g):
                g |= groupings[node]
            for node in g:
                groupings[node] = g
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
            assert color_copy is not None
            new_color = self._individuate(color_copy, candidate)
            coloring_copy.append(new_color)
            refined_coloring = self._refine(coloring_copy, [new_color])
            color_score = tuple(sorted(c.key() for c in refined_coloring))
            experimental = self._experimental_path(refined_coloring)
            experimental_score = set([c.key() for c in experimental])
            if best_score is None or best_score < color_score:
                best = [refined_coloring]
                best_score = color_score
                best_experimental_score = experimental_score
                last_coloring = experimental
            elif best_score > color_score:
                # prune this branch.
                if stats is not None and isinstance(stats["prunings"], int):
                    stats["prunings"] += 1
            elif experimental_score != best_experimental_score:
                best.append(refined_coloring)
            else:
                if last_coloring is not None:
                    generator = self._create_generator(
                        [last_coloring, experimental], generator
                    )
                last_coloring = experimental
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
                color_score = tuple(sorted(c.key() for c in new_color))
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


def to_isomorphic(graph: Graph) -> IsomorphicGraph:
    if isinstance(graph, IsomorphicGraph):
        return graph
    result = IsomorphicGraph()
    if hasattr(graph, "identifier"):
        result = IsomorphicGraph(identifier=graph.identifier)
    result += graph
    return result


def isomorphic(graph1: Graph, graph2: Graph) -> bool:
    """Compare graph for equality.

    Uses an algorithm to compute unique hashes which takes bnodes into account.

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
    gd1 = _TripleCanonicalizer(graph1).to_hash()
    gd2 = _TripleCanonicalizer(graph2).to_hash()
    return gd1 == gd2


def to_canonical_graph(g1: Graph, stats: Stats | None = None) -> ReadOnlyGraphAggregate:
    """Creates a canonical, read-only graph.

    Creates a canonical, read-only graph where all bnode id:s are based on
    deterministical SHA-256 checksums, correlated with the graph contents.
    """
    graph = Graph()
    graph += _TripleCanonicalizer(g1).canonical_triples(stats=stats)
    return ReadOnlyGraphAggregate([graph])


def graph_diff(g1: Graph, g2: Graph) -> tuple[Graph, Graph, Graph]:
    """Returns three sets of triples: "in both", "in first" and "in second"."""
    # bnodes have deterministic values in canonical graphs:
    cg1 = to_canonical_graph(g1)
    cg2 = to_canonical_graph(g2)
    in_both = cg1 * cg2
    in_first = cg1 - cg2
    in_second = cg2 - cg1
    return (in_both, in_first, in_second)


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
