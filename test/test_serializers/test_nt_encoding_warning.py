"""N-Triples is always UTF-8, so a caller that gives no encoding must not warn."""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from rdflib import Graph, Literal, URIRef

TRIPLE = (URIRef("urn:s"), URIRef("urn:p"), Literal("o"))
EXPECTED = b'<urn:s> <urn:p> "o" .\n'


def _graph() -> Graph:
    graph = Graph()
    graph.add(TRIPLE)
    return graph


@pytest.mark.parametrize("encoding", [None, "utf-8", "UTF-8"])
def test_nt_serializer_without_custom_encoding_does_not_warn(
    tmp_path: Path, encoding: str | None
) -> None:
    """`Graph.serialize()` passes `encoding=None` when the caller gives none.

    N-Triples is UTF-8 by definition, so neither that nor naming the same
    encoding is a custom encoding to warn about.
    """
    destination = tmp_path / "graph.nt"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _graph().serialize(destination=destination, format="nt", encoding=encoding)
    assert destination.read_bytes() == EXPECTED


def test_nt_serializer_warns_for_custom_encoding(tmp_path: Path) -> None:
    destination = tmp_path / "graph.nt"
    with pytest.warns(UserWarning, match="NTSerializer always uses UTF-8 encoding"):
        _graph().serialize(destination=destination, format="nt", encoding="utf-16")
    assert destination.read_bytes() == EXPECTED
