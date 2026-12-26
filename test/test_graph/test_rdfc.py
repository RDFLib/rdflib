"""RDFC-1.0 integration and compatibility with RDFLib's RGDA1 API."""

from hashlib import sha256

import pytest

from rdflib import XSD, BNode, ConjunctiveGraph, Dataset, Graph, Literal, URIRef
from rdflib.compare import (
    CanonicalizationError,
    IsomorphicGraph,
    canonical_bnode_map,
    canonical_nquads,
    graph_diff,
    isomorphic,
    to_canonical_dataset,
    to_canonical_graph,
    to_isomorphic,
)
from rdflib.graph import ModificationException
from rdflib.term import Node

P = URIRef("urn:p")
G = URIRef("urn:g")


def test_graph_algorithms_and_legacy_digest() -> None:
    graph = Graph().add((BNode("anode"), P, Literal("x")))
    stats: dict[str, int | float | str] = {}
    canonical = to_canonical_graph(graph, stats)
    assert (BNode("c14n0"), P, Literal("x")) in canonical
    assert stats["triple_count"] == stats["blank_node_count"] == 1
    with pytest.raises(ModificationException):
        canonical.add((G, P, G))
    assert set(graph) == {(BNode("anode"), P, Literal("x"))}

    default = to_isomorphic(graph)
    legacy = to_isomorphic(graph, algorithm="RGDA1")
    assert default == legacy and legacy == default
    assert to_isomorphic(default) is default
    for wrapper in (default, canonical):
        assert wrapper.serialize(format="nquads", canon=True) == canonical_nquads(graph)
    assert default.internal_hash() == int.from_bytes(
        sha256(b'_:c14n0 <urn:p> "x" .\n').digest(), "big"
    )
    # Captured on main before switching the default.
    old = 65541809592199927627270444896663889706268436416219976285706130043306721059840
    assert legacy.graph_digest() == default.graph_digest(algorithm="RGDA1") == old
    assert legacy.internal_hash(algorithm="RDFC-1.0") == default.graph_digest()
    assert (BNode("cb0"), P, Literal("x")) in to_canonical_graph(
        graph, algorithm="RGDA1"
    )
    both, left, right = graph_diff(graph, graph)
    assert not left and not right
    assert set(both) == set(canonical)
    both, left, right = graph_diff(graph, graph, algorithm="RGDA1")
    assert not left and not right
    assert set(both) == {(BNode("cb0"), P, Literal("x"))}


def _shared_wrappers() -> tuple[Dataset, IsomorphicGraph, IsomorphicGraph]:
    dataset = Dataset()
    a = IsomorphicGraph(store=dataset.store, identifier=URIRef("urn:a"))
    b = IsomorphicGraph(store=dataset.store, identifier=URIRef("urn:b"))
    return dataset, a, b


def test_remove_isomorphic_default_preserves_empty_context() -> None:
    dataset, a, b = _shared_wrappers()
    dataset.default_graph = a
    dataset.add((G, P, G))
    b += [(G, P, P)]

    dataset.remove_graph(a.identifier)
    assert {g.identifier: set(g) for g in dataset.store.contexts()} == {
        a.identifier: set(),
        b.identifier: {(G, P, P)},
    }


@pytest.mark.parametrize("write", ["+=", "add", "addN", "dataset", "default", "graph"])
def test_isomorphic_graphs_share_store_but_keep_named_contexts(write: str) -> None:
    dataset, a, b = _shared_wrappers()
    first, second = (G, P, Literal(1)), (G, P, Literal(2))
    for wrapper, triple in [(a, first), (b, second)]:
        if write == "+=":
            wrapper += [triple]
        elif write == "add":
            wrapper.add(triple)
        elif write == "addN":
            wrapper.addN([(*triple, wrapper)])
        elif write == "dataset":
            dataset.add((*triple, wrapper))
        elif write == "default":
            dataset.default_graph = wrapper
            dataset.add(triple)
        else:
            assert write == "graph"
            graph = Graph(store=dataset.store, identifier=wrapper.identifier)
            graph.addN([(*triple, wrapper)])

    dataset = Dataset(store=dataset.store)

    # The wrappers see the same union, but their store contexts are distinct.
    assert a == b and hash(a) == hash(b)
    assert {g.identifier: set(g) for g in dataset.graphs()} == {
        dataset.default_graph.identifier: set(),
        a.identifier: {first},
        b.identifier: {second},
    }
    expected = {(*first, a.identifier), (*second, b.identifier)}
    assert set(dataset.quads()) == expected
    for fmt in ("nquads", "trig"):
        data = dataset.serialize(format=fmt)
        assert set(Dataset().parse(data=data, format=fmt).quads()) == expected

    assert second in a
    assert (*second, a) not in a
    assert set(a.triples((None, None, None), context=a)) == {first}

    assert {g.identifier: set(g) for g in dataset.graphs(first)} == {
        dataset.default_graph.identifier: set(),
        a.identifier: {first},
    }

    dataset.remove_graph(b)
    assert dataset.get_graph(b.identifier) is None
    assert dataset.get_graph(a.identifier) is not None
    assert set(dataset.quads()) == {(*first, a.identifier)}


def test_isomorphic_graph_context_uses_receiving_store() -> None:
    wrapper = IsomorphicGraph()
    triple = (G, P, G)
    wrapper += [triple]
    assert set(wrapper.store.contexts()) == {Graph(identifier=wrapper.identifier)}
    dataset = Dataset()
    graph = dataset.graph(wrapper)
    assert graph.identifier == wrapper.identifier
    assert graph.store is dataset.store
    assert not graph
    source = Dataset()
    assert dataset.graph(source) is source


def test_isomorphic_context_preserves_default_graph_base() -> None:
    dataset = Dataset()
    base = "https://example.com/"
    wrapper = IsomorphicGraph(
        store=dataset.store, identifier=G, default_graph_base=base
    )
    assert dataset.graph(wrapper).base is None
    assert wrapper.default_graph.base == base


def test_isomorphic_context_for_scoped_store_operations() -> None:
    dataset, a, b = _shared_wrappers()
    shared, other = (G, P, G), (G, P, P)
    a += [shared, other]
    b += [shared]

    assert set(dataset.quads((*shared, a))) == {(*shared, a.identifier)}
    choices: list[Node] = [G, P]
    assert set(dataset.triples_choices((G, P, choices), context=b)) == {shared}
    assert {g.identifier: set(g) for g in dataset.store.contexts(shared)} == {
        a.identifier: {shared, other},
        b.identifier: {shared},
    }
    dataset.remove((*shared, a))
    assert set(dataset.quads()) == {(*shared, b.identifier), (*other, a.identifier)}
    assert set(dataset.store.contexts(other)) == {Graph(identifier=a.identifier)}


def test_isomorphic_context_for_foreign_graph_addn() -> None:
    wrapper = IsomorphicGraph(identifier=G)
    receiver = Graph(identifier=wrapper.identifier)
    receiver.addN([(G, P, G, wrapper)])
    assert set(receiver.store.contexts()) == {receiver}
    assert set(receiver) == {(G, P, G)}
    assert not wrapper


def test_graph_isomorphic_checks_blank_node_edges() -> None:
    a, b = BNode("a"), BNode("b")
    left = Graph().add((a, P, Literal("x")))
    right = Graph().add((b, P, Literal("y")))
    # The old approximation skipped every triple involving a blank node.
    assert not left.isomorphic(right)
    assert not left.isomorphic(right, algorithm="RGDA1")
    assert left.isomorphic(Graph().add((b, P, Literal("x"))))
    assert not Graph().add((a, P, b)).isomorphic(Graph().add((a, P, a)))


def test_named_graphs_share_one_mapping() -> None:
    def build(node: BNode) -> Dataset:
        dataset = Dataset()
        dataset.add((node, P, G))
        dataset.graph(node).add((node, P, G))
        return dataset

    original = build(BNode("x"))
    renamed = build(BNode("y"))
    assert original.isomorphic(renamed)
    assert not isomorphic(original, original.default_graph)
    expected = "_:c14n0 <urn:p> <urn:g> .\n_:c14n0 <urn:p> <urn:g> _:c14n0 .\n"
    assert canonical_nquads(original) == expected
    canonical = to_canonical_dataset(original)
    assert set(canonical) == set(build(BNode("c14n0")))
    assert canonical_nquads(canonical) == expected
    renamed.graph(G).add((G, P, G))
    assert not original.isomorphic(renamed)
    both, left, right = graph_diff(original, renamed)
    assert isinstance(both, Dataset) and set(both) == set(canonical)
    assert not left and set(right) == {(G, P, G, G)}
    assert (
        original.serialize(format="nt", canon=True)
        == expected.splitlines(keepends=True)[0]
    )


def test_dataset_comparison_distinguishes_sharing_and_graph_names() -> None:
    a, b = BNode("a"), BNode("b")
    left = Dataset()
    right = Dataset()
    for dataset in (left, right):
        dataset.add((a, P, G))
    left.graph(G).add((a, P, G))
    right.graph(G).add((b, P, G))
    assert not isomorphic(left, right)
    right.graph(G).remove((b, P, G))
    right.graph(P).add((a, P, G))
    assert not isomorphic(left, right)
    assert isomorphic(left.default_graph, right.default_graph)


def test_literal_representation() -> None:
    graph = Graph().add((G, P, Literal("007", datatype=XSD.integer, normalize=False)))
    graph.add((G, P, Literal("CHAT", lang="fr-CA")))
    graph.add((G, P, Literal("\ufffe\uffff\n\x0b")))
    assert canonical_nquads(graph) == (
        '<urn:g> <urn:p> "007"^^<http://www.w3.org/2001/XMLSchema#integer> .\n'
        '<urn:g> <urn:p> "CHAT"@fr-ca .\n'
        '<urn:g> <urn:p> "\\uFFFE\\uFFFF\\n\\u000B" .\n'
    )
    for tag in ("EN", "en"):
        assert (
            canonical_nquads(Graph().add((BNode(), P, Literal("A", lang=tag))))
            == '_:c14n0 <urn:p> "A"@en .\n'
        )


def test_literal_escapes_and_language_case() -> None:
    # RDFC Appendix A. Check the spelling directly, including consecutive
    # escapes and a literal backslash that must not be escaped twice.
    value = Literal('朝😀\x00\b\t\n\v\f\r\x1f"\\\x7f', lang="en-GB")
    graph = Graph().add((G, P, value))
    prefix = r'<urn:g> <urn:p> "朝😀\u0000\b\t\n\u000B\f\r\u001F\"\\\u007F"@'
    assert canonical_nquads(graph) == prefix + "en-gb .\n"
    assert graph.serialize(format="nt") == prefix + "en-GB .\n"
    assert graph.serialize(format="nt", canon=True, algorithm="RGDA1") == (
        prefix + "en-GB .\n"
    )


def test_repeated_iris_and_blank_node_subclasses() -> None:
    class CustomBlank(BNode):
        pass

    node = CustomBlank("urn:g")
    graph = Graph().add((G, P, URIRef("urn:g")))
    graph.add((G, P, node))
    graph.add((node, P, Literal("urn:g")))
    assert canonical_nquads(graph) == (
        "<urn:g> <urn:p> <urn:g> .\n"
        "<urn:g> <urn:p> _:c14n0 .\n"
        '_:c14n0 <urn:p> "urn:g" .\n'
    )
    assert canonical_bnode_map(graph) == {node: BNode("c14n0")}


def test_work_limit_and_symmetric_paths() -> None:
    ring = Graph()
    nodes = [BNode(str(i)) for i in range(1500)]
    for i, node in enumerate(nodes):
        ring.add((node, P, nodes[(i + 1) % len(nodes)]))
    with pytest.raises(CanonicalizationError, match="work limit"):
        canonical_nquads(ring, max_work=1499)
    # A single traversal suffices only after verifying the symmetry.
    stepped = canonical_nquads(ring, max_work=1500)
    assert stepped == canonical_nquads(ring, max_work=None)
    assert len(stepped.splitlines()) == len(ring)
    assert isomorphic(ring, Graph().parse(data=stepped, format="nt"))
    assert canonical_bnode_map(Graph(), max_work=0) == {}
    with pytest.raises(ValueError, match="max_work"):
        canonical_bnode_map(ring, max_work=-1)


def test_invalid_options() -> None:
    graph = Graph()
    with pytest.raises(ValueError, match="Unknown canonicalization"):
        graph.isomorphic(graph, algorithm="bad")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="hash algorithm"):
        canonical_nquads(graph, hash_algorithm="bad")
    with pytest.raises(ValueError, match="graphs only"):
        graph_diff(graph, Dataset(), algorithm="RGDA1")
    with pytest.raises(ValueError, match="to_canonical_dataset"):
        to_canonical_graph(Dataset())


@pytest.mark.parametrize("fmt", ["nt", "nt11", "turtle", "longturtle"])
def test_canonical_serializers(fmt: str) -> None:
    node = BNode("source")
    graph = Graph().add((G, P, node)).add((P, P, node))
    default = graph.serialize(format=fmt, canon=True)
    assert default == graph.serialize(format=fmt, canon=True, algorithm="RDFC-1.0")
    legacy = graph.serialize(format=fmt, canon=True, algorithm="RGDA1")
    assert "_:c14n0" in default and "_:cb0" in legacy
    assert graph.isomorphic(Graph().parse(data=default, format="turtle"))
    assert graph.isomorphic(Graph().parse(data=legacy, format="turtle"))
    assert graph.serialize(format=fmt) == graph.serialize(format=fmt, canon=False)
    with pytest.raises(ValueError):
        graph.serialize(format=fmt, canon=True, algorithm="bad")


def test_related_graph_names_and_repeated_nodes() -> None:
    # RDFC §4.7 omits the predicate when hashing a related graph name.
    # One quad mentions n3 in two positions but belongs to its mention set once.
    dataset = Dataset()
    dataset.parse(
        format="nquads",
        data="""\
_:n3 <urn:p0> _:n3 _:n1 .
_:n0 <urn:p0> _:n7 _:n6 .
_:n3 <urn:p0> _:n7 .
_:n6 <urn:p0> _:n1 _:n5 .
_:n6 <urn:p0> _:n5 _:n0 .
""",
    )
    assert (
        canonical_nquads(dataset)
        == """\
_:c14n1 <urn:p0> _:c14n4 _:c14n5 .
_:c14n1 <urn:p0> _:c14n5 _:c14n3 .
_:c14n2 <urn:p0> _:c14n0 .
_:c14n2 <urn:p0> _:c14n2 _:c14n4 .
_:c14n3 <urn:p0> _:c14n0 _:c14n1 .
"""
    )


@pytest.mark.parametrize("fmt", ["nt", "nquads"])
def test_serializer_work_limit(fmt: str) -> None:
    graph = Graph()
    a, b = BNode(), BNode()
    graph.add((a, P, b)).add((b, P, a))
    with pytest.raises(CanonicalizationError):
        graph.serialize(format=fmt, canon=True, max_work=0)
    assert graph.serialize(format=fmt, canon=True, max_work=2) == canonical_nquads(
        graph
    )


def test_canonical_nquads_contexts() -> None:
    with pytest.warns(DeprecationWarning):
        graph = ConjunctiveGraph()
    graph.get_context(G).add((BNode("input"), P, G))
    output = graph.serialize(format="nquads", canon=True)
    assert output == "_:c14n0 <urn:p> <urn:g> <urn:g> .\n"
    reparsed = Dataset()
    reparsed.parse(data=output, format="nquads")
    assert len(reparsed.default_graph) == 0
    assert reparsed.graph(G).isomorphic(graph.get_context(G))
    with pytest.raises(ValueError, match="RDFC-1.0"):
        graph.serialize(format="nquads", canon=True, algorithm="RGDA1")


def test_turtle_canon_preserves_terms() -> None:
    graph = Graph()
    skolem = BNode("example").skolemize()
    graph.add((skolem, P, Literal("007", datatype=XSD.integer, normalize=False)))
    text = graph.serialize(format="turtle", canon=True)
    assert "007" in text and str(skolem) in text


def test_repeated_neighbor_in_many_graphs() -> None:
    dataset = Dataset()
    a, b = BNode(), BNode()
    for i in range(12):
        graph = dataset.graph(URIRef(f"urn:g{i}"))
        graph.add((a, P, b)).add((b, P, a))
    expected = sorted(
        f"_:c14n{j} <urn:p> _:c14n{1 - j} <urn:g{i}> .\n"
        for i in range(12)
        for j in range(2)
    )
    assert canonical_nquads(dataset, max_work=2) == "".join(expected)


def test_repeated_neighbor_affects_hash() -> None:
    # RDFC §4.8.3 step 3.1.2 appends a related node for each occurrence.
    # Deduplicating the list reverses the order of two nodes in this dataset.
    data = Dataset()
    data.parse(
        format="nquads",
        data="""\
_:n1 <urn:p0> _:n4 _:n7 .
_:n1 <urn:p0> _:n7 _:n1 .
_:n2 <urn:p0> _:n0 _:n4 .
""",
    )
    assert (
        canonical_nquads(data)
        == """\
_:c14n1 <urn:p0> _:c14n0 _:c14n4 .
_:c14n2 <urn:p0> _:c14n3 _:c14n2 .
_:c14n2 <urn:p0> _:c14n4 _:c14n3 .
"""
    )


@pytest.mark.parametrize("size", [3, 4])
def test_equal_paths_with_different_graph_assignments(size: int) -> None:
    # Equal paths in §4.8.3 can place the same edge in different graphs.
    from itertools import permutations

    results = set()
    for permutation in permutations(range(size)):
        nodes = [BNode(str(i)) for i in permutation]
        data = Dataset()
        if size == 3:
            for i in permutation:
                for j in permutation:
                    if i != j:
                        name = G if (i + 1) % 3 == j else P
                        data.graph(name).add((nodes[i], P, nodes[j]))
        else:
            a, b, c, d = nodes
            data.graph(G).add((a, P, b))
            data.graph(a).add((c, P, d))
            data.graph(b).add((d, P, c))
        results.add(canonical_nquads(data))
    assert len(results) == 1


def test_diff_components() -> None:
    def people(*names: str) -> Graph:
        graph = Graph()
        for name in names:
            node = BNode()
            graph.add((node, P, Literal(name))).add((node, G, G))
        return graph

    left = people("B", "B", "C")
    right = people("B", "A")
    both, removed, added = graph_diff(left, right)
    assert both.isomorphic(people("B"))
    assert removed.isomorphic(people("B", "C"))
    assert added.isomorphic(people("A"))
    assert (both + removed).isomorphic(left)
    assert (both + added).isomorphic(right)
    assert tuple(map(set, graph_diff(right, left))) == (
        set(both),
        set(added),
        set(removed),
    )


def test_diff_shared_graph_name() -> None:
    a, b = BNode(), BNode()
    left, right = Dataset(), Dataset()
    left.graph(a).add((P, P, G)).add((G, P, b))
    right.graph(b).add((P, P, G)).add((G, P, a))
    right.graph(G).add((a, P, G))
    common, removed, added = graph_diff(left, right)
    assert not common
    assert removed.isomorphic(left) and added.isomorphic(right)


def test_graph_views() -> None:
    from rdflib.graph import ReadOnlyGraphAggregate

    class Subgraph(ConjunctiveGraph):
        pass

    graph = Subgraph()
    graph.get_context(G).add((BNode(), P, G))
    assert (
        graph.serialize(format="nquads", canon=True)
        == "_:c14n0 <urn:p> <urn:g> <urn:g> .\n"
    )
    assert graph.serialize(format="nt", canon=True) == "_:c14n0 <urn:p> <urn:g> .\n"
    g = graph.get_context(G)
    assert graph.isomorphic(g)
    assert not graph_diff(graph, g)[1]
    aggregate = ReadOnlyGraphAggregate([g, g])
    assert aggregate.isomorphic(g)
    assert canonical_nquads(aggregate) == canonical_nquads(g)


def test_query_scoped_identifiers() -> None:
    class FreshGraph(Graph):
        def __iter__(self):
            yield BNode(), P, G

    assert set(to_canonical_graph(FreshGraph())) == {(BNode("c14n0"), P, G)}


def test_wrapper_equality() -> None:
    from typing import get_type_hints

    assert get_type_hints(Graph.isomorphic)["return"] is bool
    g1 = Graph().add((G, P, Literal("x", lang="en")))
    g2 = Graph().add((G, P, Literal("x", lang="EN")))
    first, second = (to_isomorphic(g, algorithm="RGDA1") for g in (g1, g2))
    other = to_isomorphic(g1)
    assert first == other == second and first == second
    assert len({first, other, second}) == 1


def test_configurable_work_limit() -> None:
    a, b = BNode(), BNode()
    graph = Graph().add((a, P, b)).add((b, P, a))
    for operation in (to_canonical_dataset, to_canonical_graph):
        with pytest.raises(CanonicalizationError):
            operation(graph, max_work=0)
    with pytest.raises(CanonicalizationError):
        graph.isomorphic(Graph(), max_work=0)
    with pytest.raises(CanonicalizationError):
        to_isomorphic(graph).graph_digest(max_work=0)
    with pytest.raises(CanonicalizationError):
        graph.serialize(format="turtle", canon=True, max_work=0)
    c, d = BNode(), BNode()
    graph.add((c, P, d)).add((d, P, c))
    with pytest.raises(CanonicalizationError):
        graph_diff(graph, Graph(), max_work=3)
    assert graph_diff(graph, Graph(), max_work=4)[1].isomorphic(graph)


def test_repeated_walks_preserve_labels_and_work_limit() -> None:
    # Six indistinguishable internal nodes each require six N-degree visits.
    # Reusing the edges must not reuse the temporary labels or skip charges.
    left, right = Graph(), Graph()
    nodes = [BNode(str(i)) for i in range(8)]
    renamed = [BNode(f"other{i}") for i in range(8)]
    for i in range(7):
        left.add((nodes[i], P, nodes[i + 1]))
    for i in reversed(range(7)):
        right.add((renamed[i], P, renamed[i + 1]))

    with pytest.raises(CanonicalizationError):
        left.isomorphic(right, max_work=35)
    assert left.isomorphic(right, max_work=36)
    # Check the labels independently. Reusing an issuer-dependent hash
    # can give both chains the same incorrect labels.
    expected = "".join(
        f"_:c14n{i} <urn:p> _:c14n{(i + 1) % 8} .\n" for i in range(1, 8)
    )
    assert canonical_nquads(left) == expected
    assert canonical_nquads(right) == expected

    # Reverse one interior edge without changing the number of statements.
    right.remove((renamed[3], P, renamed[4]))
    right.add((renamed[4], P, renamed[3]))
    assert not left.isomorphic(right)
    assert canonical_nquads(left) != canonical_nquads(right)


def test_tied_paths_keep_numeric_issuance_order() -> None:
    # RDFC §4.4.3 step 5.3.1. Two cycles force ties between walks whose
    # temporary labels reach _:b10. Sorting the labels puts _:b10 before _:b2.
    expected = "".join(
        sorted(
            f"_:c14n{start + i} <urn:p> _:c14n{start + (i - 1) % 14} .\n"
            for start in (0, 14)
            for i in range(14)
        )
    )
    for reverse in (False, True):
        graph = Graph()
        for prefix in ("left", "right"):
            nodes = [BNode(f"{prefix}{i}") for i in range(14)]
            if reverse:
                nodes.reverse()
            for i, node in enumerate(nodes):
                graph.add((nodes[i - 1], P, node))
        assert canonical_nquads(graph) == expected


def test_multiset_paths() -> None:
    data = Dataset()
    for _ in range(2):
        a, b, c = BNode(), BNode(), BNode()
        for i in range(5):
            graph = data.graph(URIRef(f"urn:g{i}"))
            graph.add((a, P, b)).add((a, P, c))
    # RDFC §4.8.3 step 5.4. Each choice has 252 distinct orders, vs 10!.
    text = canonical_nquads(data)
    assert len(text.splitlines()) == 20
    other = Dataset()
    other.parse(data=text, format="nquads")
    assert other.isomorphic(data)


@pytest.mark.parametrize(
    ("algorithm", "first"),
    [("sha256", "single"), ("sha384", "single"), ("sha512", "multi")],
)
def test_label_order_for_sorted_utf8_lines(algorithm: str, first: str) -> None:
    from rdflib.graph import ReadOnlyGraphAggregate

    # RDFC §4.6. One triple per graph fixes the iteration order. Hashing
    # the three lines in reverse order flips the labels for all three hashes.
    single, multi = BNode("single"), BNode("multi")
    graph = ReadOnlyGraphAggregate(
        [
            Graph().add((single, P, Literal("é"))),
            Graph().add((multi, P, Literal("😀"))),
            Graph().add((multi, P, Literal("é"))),
            Graph().add((multi, P, Literal("a"))),
        ]
    )
    labels = canonical_bnode_map(graph, hash_algorithm=algorithm, max_work=0)
    assert labels[BNode(first)] == BNode("c14n0")
    assert set(labels.values()) == {BNode("c14n0"), BNode("c14n1")}


def test_sha512_labels() -> None:
    graph = Graph()
    for value in "xyz":
        graph.add((BNode(value), P, Literal(value)))
    expected = "".join(
        f'_:c14n{i} <urn:p> "{value}" .\n' for i, value in enumerate("zxy")
    )
    assert canonical_nquads(graph) != expected
    assert graph.serialize(format="nt", canon=True, hash_algorithm="sha512") == expected
    assert canonical_bnode_map(graph, hash_algorithm="sha512")[BNode("z")] == BNode(
        "c14n0"
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_diff_returns_datasets(reverse: bool) -> None:
    graph = Graph().add((G, P, G)).add((G, G, P))
    data = Dataset()
    data.add((G, P, G))
    data.graph(G).add((G, G, P))
    if reverse:
        common, named, default = graph_diff(data, graph)
    else:
        common, default, named = graph_diff(graph, data)
    assert isinstance(common, Dataset)
    assert isinstance(default, Dataset)
    assert isinstance(named, Dataset)
    assert set(common) == {(G, P, G, common.default_graph.identifier)}
    assert set(default) == {(G, G, P, default.default_graph.identifier)}
    assert set(named) == {(G, G, P, G)}


def test_diff_matches_ground_iris_across_term_classes() -> None:
    from rdflib.term import RDFLibGenid

    name = BNode("skolem").skolemize()
    left, right = Dataset(), Dataset()
    left.graph(RDFLibGenid(name)).add((G, P, G))
    right.graph(name).add((G, P, G))
    assert left.isomorphic(right)
    common, removed, added = graph_diff(left, right)
    assert common.isomorphic(left)
    assert not removed and not added


@pytest.mark.parametrize("subject", [G, BNode("source")])
def test_equivalent_iris_in_one_graph(subject: URIRef | BNode) -> None:
    from rdflib.term import RDFLibGenid

    name = BNode("skolem").skolemize()
    single = Graph().add((subject, P, name))
    both = Graph().add((subject, P, name)).add((subject, P, RDFLibGenid(name)))
    assert canonical_nquads(both) == canonical_nquads(single)
    assert both.isomorphic(single)
    assert len(to_canonical_graph(both)) == 1
    assert tuple(map(len, graph_diff(both, single))) == (1, 0, 0)


def test_default_graph_identifier_as_graph_name() -> None:
    from rdflib.graph import DATASET_DEFAULT_GRAPH_ID

    data = Dataset()
    triple = (P, P, G)
    data.default_graph.add(triple)
    data.default_graph = data.graph(URIRef("urn:new-default"))
    data.default_graph.add(triple)
    data.graph(URIRef(f"{DATASET_DEFAULT_GRAPH_ID}:1")).add(triple)
    for result in (to_canonical_dataset(data), graph_diff(data, data)[0]):
        assert isinstance(result, Dataset)
        assert len(result) == 3
        assert triple in result.default_graph
        assert triple in result.graph(DATASET_DEFAULT_GRAPH_ID)
        assert canonical_nquads(result) == canonical_nquads(data)


def test_legacy_union_with_default_only_query_view() -> None:
    with pytest.warns(DeprecationWarning):
        graph = ConjunctiveGraph()
    graph.default_union = False
    graph.get_context(G).add((P, P, G))
    assert not graph.isomorphic(Graph())
    assert to_isomorphic(graph).isomorphic(graph)
    assert to_canonical_graph(graph).isomorphic(graph)
    assert graph.isomorphic(graph.get_context(G))
    assert canonical_nquads(graph) == "<urn:p> <urn:p> <urn:g> .\n"
    # Triple serializers keep the same view as ordinary output.
    for fmt in ("nt", "turtle", "longturtle"):
        text = graph.serialize(format=fmt, canon=True)
        assert not Graph().parse(data=text, format="turtle")


def test_mixed_blank_node_subclasses_with_repeated_neighbors() -> None:
    from itertools import islice

    from rdflib._rdfc import _orders

    class Left(BNode):
        pass

    class Right(BNode):
        pass

    a, b = Left("a"), Right("b")
    # Guard against an infinite cycle before exercising the public entry point.
    orders = list(islice(_orders([a, a, b]), 4))
    assert len(orders) == 3
    assert set(orders) == {(a, a, b), (a, b, a), (b, a, a)}
    data = Dataset()
    for i in "01":
        for name in (G, P):
            for leaf in (Left("a" + i), Right("b" + i)):
                data.graph(name).add((BNode(i), P, leaf))
    expected = canonical_nquads(data, max_work=100)
    assert len(expected.splitlines()) == 8
    parsed = Dataset()
    parsed.parse(data=expected, format="nquads")
    assert canonical_nquads(parsed, max_work=100) == expected
