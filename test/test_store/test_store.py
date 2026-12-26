from __future__ import annotations

from collections.abc import Generator
from unittest.mock import Mock

from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.graph import QuotedGraph, _ContextType, _TriplePatternType, _TripleType
from rdflib.namespace import NamespaceManager
from rdflib.plugins.stores.memory import Memory, SimpleMemory
from rdflib.store import NodePickler, Store


def test_graph_and_quads_preserve_custom_triples_override() -> None:
    hidden_predicate = URIRef("urn:hidden")

    class FilteredMemory(Memory):
        def triples(
            self,
            triple_pattern: _TriplePatternType,
            context: _ContextType | None = None,
        ) -> Generator[
            tuple[_TripleType, Generator[_ContextType | None, None, None]], None, None
        ]:
            for triple, contexts in super().triples(triple_pattern, context):
                if triple[1] != hidden_predicate:
                    yield triple, contexts

    store = FilteredMemory()
    dataset = Dataset(store=store)
    named = dataset.graph(URIRef("urn:named"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    dataset.add(triple)
    named.add(triple)
    hidden = (triple[0], hidden_predicate, triple[2])
    named.add(hidden)
    other = (URIRef("urn:other"), triple[1], triple[2])
    named.add(other)

    assert list(dataset.quads(hidden)) == []
    assert list(store.quads(hidden, named)) == []
    assert set(store.quads((None, None, None), named)) == {
        (*triple, named),
        (*other, named),
    }
    assert set(named) == {triple, other}
    assert set(dataset.quads()) == {
        (*triple, dataset.default_graph.identifier),
        (*triple, named.identifier),
        (*other, named.identifier),
    }

    assert set(store.quads((triple[0], None, None))) == {
        (*triple, dataset.default_graph),
        (*triple, named),
    }
    assert set(dataset.quads((triple[0], None, None))) == {
        (*triple, dataset.default_graph.identifier),
        (*triple, named.identifier),
    }


def test_store_triples_for_context() -> None:
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    for store in (SimpleMemory(), Memory()):
        graph = Graph(store=store)
        graph.add(triple)
        assert list(store.triples_for_context(graph)) == [triple]


def test_graph_uses_store_scan_only_for_full_graph() -> None:
    class CustomStore(Store):
        def triples_for_context(self, context: Graph):
            assert context is graph
            yield triple

        def triples(self, triple_pattern, context=None):
            assert context is graph
            assert triple_pattern == (triple[0], None, None)
            yield triple, iter(())

    graph = Graph(store=CustomStore())
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    assert list(graph.triples((None, None, None))) == [triple]
    assert list(graph.triples((triple[0], None, None))) == [triple]


def test_full_graph_scan_respects_filtering_proxy() -> None:
    class FilteredMemory(Memory):
        def __init__(self) -> None:
            self._wrapped = Memory()

        def __getattribute__(self, name: str):
            if name in ("_wrapped", "triples"):
                return object.__getattribute__(self, name)
            return getattr(self._wrapped, name)

        def triples(self, triple_pattern, context=None):
            return iter(())

    graph = Graph(store=FilteredMemory())
    graph.add((URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")))
    assert list(graph) == []


def test_full_graph_scan_falls_back_to_triples() -> None:
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    store = Mock(spec=Memory)
    store.triples.return_value = iter([(triple, iter(()))])
    graph = Graph(store=store)
    assert list(graph.triples((None, None, None))) == [triple]


def test_full_graph_scan_preserves_snapshot() -> None:
    dataset = Dataset()
    first = dataset.graph(URIRef("urn:first"))
    second = dataset.graph(URIRef("urn:second"))
    original = {
        (URIRef(s), URIRef("urn:p"), URIRef("urn:o")) for s in ("urn:a", "urn:b")
    }
    scan = iter(first)
    for triple in original:
        first.add(triple)
        second.add(triple)
    second.add((URIRef("urn:other"), URIRef("urn:p"), URIRef("urn:o")))

    # The first read takes the snapshot, even if the graph is cleared later.
    start = next(scan)
    first.remove((None, None, None))
    assert {start, *scan} == original
    assert list(first) == []
    assert len(second) == 3


def test_partial_quad_patterns_preserve_memberships() -> None:
    dataset = Dataset()
    first = dataset.default_graph
    second = dataset.graph(URIRef("urn:second"))
    s, p, o = URIRef("urn:s"), URIRef("urn:p"), Literal("")
    shared = (s, p, o)
    rows = [
        shared,
        (URIRef("urn:x"), p, o),
        (s, URIRef("urn:q"), o),
        (s, p, Literal(1)),
    ]
    for row in rows:
        first.add(row)
    second.add(shared)

    for pattern in (
        (s, None, None),
        (None, p, None),
        (None, None, o),
        (s, p, None),
        (s, None, o),
        (None, p, o),
    ):
        expected = {
            row
            for row in rows
            if all(t is None or t == value for t, value in zip(pattern, row))
        }
        assert set(first.triples(pattern)) == expected
        assert set(dataset.store.quads(pattern, second)) == {(*shared, second)}
        quads = {(*row, first) for row in expected}
        quads.add((*shared, second))
        assert set(dataset.store.quads(pattern)) == quads


def test_memory_subclass_uses_next_quads_implementation() -> None:
    class FilteredStore(Store):
        def quads(self, triple_pattern, context=None):
            return iter(())

    class FilteredMemory(Memory, FilteredStore):
        pass

    dataset = Dataset(store=FilteredMemory())
    s, p, o = URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")
    dataset.add((s, p, o))
    assert list(dataset.quads((s, p, None))) == []


def test_store_quads_reads_mutable_pattern_on_first_iteration() -> None:
    graph = Graph()
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    graph.add(triple)
    graph.add((URIRef("urn:other"), triple[1], triple[2]))

    # A list also works at runtime, even though the API specifies a tuple.
    pattern: list[URIRef | None] = [None, None, None]
    scan = graph.store.quads(pattern)  # type: ignore[arg-type]
    pattern[0] = triple[0]
    assert list(scan) == [(*triple, graph)]


def test_full_quad_scan_snapshots_memberships_when_each_triple_is_reached() -> None:
    dataset = Dataset()
    first = dataset.default_graph
    second = dataset.graph(URIRef("urn:second"))
    extra = dataset.graph(URIRef("urn:extra"))
    scan = dataset.quads()
    triples = {
        (URIRef(s), URIRef("urn:p"), URIRef("urn:o")) for s in ("urn:a", "urn:b")
    }
    for triple in triples:
        first.add(triple)

    # The union is fixed on first read, but a later triple can gain a graph.
    start = next(scan)
    assert start[3] == first.identifier
    (later,) = triples - {start[:3]}
    second.add(later)
    second.add((URIRef("urn:new"), URIRef("urn:p"), URIRef("urn:o")))

    current = next(scan)
    assert current[:3] == later
    # Both memberships of this triple are now fixed, even if the store changes.
    extra.add(later)
    remaining = second if current[3] == first.identifier else first
    remaining.remove(later)
    assert list(scan) == [(*later, remaining.identifier)]
    assert current[3] in {first.identifier, second.identifier}
    assert {q for q in dataset.quads() if q[:3] == later} == {
        current,
        (*later, extra.identifier),
    }


def test_bound_quad_lookup_reads_memberships_on_first_iteration() -> None:
    dataset = Dataset()
    first = dataset.default_graph
    second = dataset.graph(URIRef("urn:second"))
    extra = dataset.graph(URIRef("urn:extra"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    scan = dataset.store.quads(triple)
    first.add(triple)
    second.add(triple)

    start = next(scan)
    extra.add(triple)
    second.remove(triple)
    assert {start, *scan} == {(*triple, first), (*triple, second)}
    assert set(dataset.quads(triple)) == {
        (*triple, first.identifier),
        (*triple, extra.identifier),
    }
    assert list(dataset.store.quads(triple, second)) == []


def test_selected_graph_quad_scan_snapshots_on_first_iteration() -> None:
    dataset = Dataset()
    graph = dataset.graph(URIRef("urn:g"))
    other = dataset.graph(URIRef("urn:other"))
    pattern = (None, None, None)
    scan = dataset.store.quads(pattern, graph)
    rows = [(URIRef(s), URIRef("urn:p"), Literal(1)) for s in ("urn:a", "urn:b")]
    for row in rows:
        graph.add(row)
        other.add(row)

    first = next(scan)
    graph.remove(pattern)
    second = next(scan)
    assert first[3] is second[3] is graph
    assert {first[:3], second[:3]} == set(rows)
    assert list(scan) == []
    assert list(dataset.store.quads(pattern, graph)) == []


def test_quads_requested_context_does_not_leak_memberships() -> None:
    dataset = Dataset()
    first = dataset.graph(URIRef("urn:first"))
    second = dataset.graph(URIRef("urn:second"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    first.add(triple)
    second.add(triple)

    assert list(dataset.store.quads((None, None, None), first)) == [(*triple, first)]
    assert list(dataset.store.quads(triple, context=first)) == [(*triple, first)]
    assert list(dataset.store.quads(triple, second)) == [(*triple, second)]
    assert list(dataset.quads((*triple, first))) == [(*triple, first.identifier)]


def test_shared_membership_tracks_quoted_and_asserted_triples() -> None:
    store = Memory()
    quoted = QuotedGraph(store, URIRef("urn:quoted"))
    asserted = Graph(store, URIRef("urn:asserted"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), Literal(""))
    s, p, _ = triple
    quoted.add(triple)
    assert list(store.quads(triple)) == []
    assert list(store.quads(triple, quoted)) == [(*triple, quoted)]
    assert list(store.quads((s, p, None))) == []
    assert list(store.quads((s, p, None), quoted)) == [(*triple, quoted)]

    asserted.add(triple)
    assert list(store.quads(triple)) == [(*triple, asserted)]
    assert list(store.quads((s, p, None))) == [(*triple, asserted)]
    asserted.remove(triple)
    assert list(store.quads(triple)) == []
    assert list(store.quads((s, p, None))) == []
    assert list(store.quads(triple, quoted)) == [(*triple, quoted)]


def test_quads_preserves_quoted_graph_selection() -> None:
    store = Memory()
    asserted = Graph(store=store, identifier=URIRef("urn:asserted"))
    quoted = QuotedGraph(store=store, identifier=URIRef("urn:quoted"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    quoted_triple = (URIRef("urn:quoted-subject"), triple[1], triple[2])
    asserted.add(triple)
    quoted.add(quoted_triple)
    quoted.add(triple)

    assert list(store.quads(quoted_triple)) == []
    assert list(store.quads(quoted_triple, quoted)) == [(*quoted_triple, quoted)]
    assert list(store.quads(triple)) == [(*triple, asserted)]
    assert list(asserted) == [triple]
    assert set(quoted) == {quoted_triple, triple}
    assert list(store.quads((None, None, None))) == [(*triple, asserted)]
    assert set(store.quads((None, None, None), context=quoted)) == {
        (*quoted_triple, quoted),
        (*triple, quoted),
    }


def test_quad_count_counts_graph_memberships() -> None:
    dataset = Dataset()
    triple = (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o"))
    dataset.add(triple)
    dataset.graph(URIRef("urn:named")).add(triple)

    assert dataset.store.quad_count() == 2
    assert len(dataset.store) == 1


def test_quad_count_context_unaware_store() -> None:
    graph = Graph(store="SimpleMemory")
    assert graph.store.quad_count() == 0
    graph.add((URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")))

    assert graph.store.quad_count() == 1
    assert len(graph) == 1


def test_namespaces() -> None:
    """
    This tests that Store.namespaces is an empty generator.
    """
    store = Store()
    assert list(store.namespaces()) == []


def test_namespaces_via_manager() -> None:
    """
    This tests that NamespaceManager.namespaces works correctly with an
    abstract Store.
    """
    namespace_manager = NamespaceManager(Graph(store=Store()))
    assert list(namespace_manager.namespaces()) == []


def test_propery_node_pickler() -> None:
    """
    The `node_pickler` property of a `rdflib.store.Store` works correctly.
    """
    store = Store()
    assert isinstance(store.node_pickler, NodePickler)
    # Tested twice as the property is a singleton and will do something
    # different on the first invocation and second.
    assert isinstance(store.node_pickler, NodePickler)
