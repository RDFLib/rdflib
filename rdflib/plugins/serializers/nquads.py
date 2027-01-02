from __future__ import annotations

import warnings
from typing import IO, TYPE_CHECKING, Any

from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, ConjunctiveGraph, Graph
from rdflib.plugins.serializers.nt import _check_absolute_iris, _nt_row, _quoteLiteral
from rdflib.serializer import Serializer
from rdflib.term import Literal

__all__ = ["NQuadsSerializer"]


class NQuadsSerializer(Serializer):
    """NQuads RDF graph serializer.

    Context-aware stores (Dataset / ConjunctiveGraph) are written as quads.
    A plain Graph is written as N-Triples-shaped N-Quads (no graph label),
    which is valid N-Quads.

    Serialization raises `ValueError` if a written IRI, including a literal
    datatype or a graph name, is relative.
    """

    def __init__(self, store: Graph):
        super(NQuadsSerializer, self).__init__(store)
        self.store: Graph

    def serialize(
        self,
        stream: IO[bytes],
        base: str | None = None,
        encoding: str | None = None,
        **kwargs: Any,
    ) -> None:
        if base is not None:
            warnings.warn("NQuadsSerializer does not support base.")
        if encoding is not None and encoding.lower() != self.encoding.lower():
            warnings.warn(
                "NQuadsSerializer does not use custom encoding. "
                f"Given encoding was: {encoding}"
            )
        encoding = self.encoding
        if self.store.context_aware:
            store = self.store
            if TYPE_CHECKING:
                assert isinstance(store, ConjunctiveGraph)
            for context in store.graphs():
                for triple in context:
                    stream.write(
                        _nq_row(triple, context.identifier).encode(
                            encoding, "_rdflib_nt_escape"
                        )
                    )
        else:
            for triple in self.store:
                stream.write(_nt_row(triple).encode(encoding, "_rdflib_nt_escape"))
        stream.write("\n".encode("latin-1"))


def _nq_row(triple, context):
    graph_name = (
        context.n3() + " " if context and context != DATASET_DEFAULT_GRAPH_ID else ""
    )
    if isinstance(triple[2], Literal):
        row = f"{triple[0].n3()} {triple[1].n3()} {_quoteLiteral(triple[2])} {graph_name}.\n"
    else:
        row = f"{triple[0].n3()} {triple[1].n3()} {triple[2].n3()} {graph_name}.\n"
    return _check_absolute_iris(row, triple, context if graph_name else None)
