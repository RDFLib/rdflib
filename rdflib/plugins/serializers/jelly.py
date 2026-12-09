"""Jelly-RDF serializer integration."""

from collections.abc import Generator, Iterator
from typing import cast

from pyjelly.integrations.rdflib.serialize import (
    RDFLibJellySerializer as _JellySerializer,
)

from rdflib.graph import (
    Dataset,
    Graph,
    ReadOnlyGraphAggregate,
    _QuadType,
    _TriplePatternType,
    _TripleType,
)
from rdflib.plugins.stores.memory import Memory


class _AggregateStore(Memory):
    """Expose the aggregate's selected statements through the public store API."""

    def __init__(self, aggregate: ReadOnlyGraphAggregate):
        super().__init__()
        self.aggregate = aggregate

    def quads(
        self, triple_pattern: _TriplePatternType, context: Graph | None = None
    ) -> Iterator[_QuadType]:
        return cast(
            Iterator[_QuadType], self.aggregate.quads((*triple_pattern, context))
        )

    def contexts(
        self, triple: _TripleType | None = None
    ) -> Generator[Graph, None, None]:
        # A grouped stream needs one graph per selected name. Keep only the
        # names and let each graph read its statements from the selection.
        seen = set()
        for *_, graph in self.quads(triple or (None, None, None)):
            if graph.identifier not in seen:
                seen.add(graph.identifier)
                yield Graph(store=self, identifier=graph.identifier)

    def triples(
        self, triple_pattern: _TriplePatternType, context: Graph | None = None
    ) -> Generator[tuple[_TripleType, Generator[Graph | None, None, None]], None, None]:
        for s, p, o, graph in self.quads(triple_pattern, context):
            if context is None or graph.identifier == context.identifier:
                yield (s, p, o), (g for g in (graph,))


class RDFLibJellySerializer(_JellySerializer):
    binary = True

    def __init__(self, store: Graph):
        if isinstance(store, ReadOnlyGraphAggregate) and type(store.store) is Memory:
            # pyjelly reads the private indexes of an exact Memory store. A view
            # makes it consume the aggregate's quads as it produces frames.
            dataset = Dataset(store=_AggregateStore(store))
            for prefix, namespace in store.namespaces():
                dataset.bind(prefix, namespace, replace=True)
            store = dataset
        super().__init__(store)
