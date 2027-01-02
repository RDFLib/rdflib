"""N-Triples and N-Quads require absolute IRIs.

See RDF 1.1 N-Triples and N-Quads, section 2.2, and RDF 1.2 N-Triples and
N-Quads, which likewise prohibit relative IRI references.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

import pytest

from rdflib import BNode, Dataset, Graph, Literal, URIRef
from rdflib.exceptions import ParserError
from rdflib.term import Variable
from rdflib.tools.chunk_serializer import serialize_in_chunks

S = URIRef("http://example.org/s")
P = URIRef("http://example.org/p")
OBJ = URIRef("http://example.org/o")

RELATIVE = [
    "relative/thing",
    "",
    "/absolute/path",
    "#fragment",
    "?query",
    ":missing-scheme",
    "./relative:colon",
    "/path:colon",
    "//example.org:80/path",
    "#fragment:colon",
    "1scheme:value",
    "éxample:value",
]


def _triple(position: str, iri: URIRef) -> tuple[URIRef, URIRef, URIRef | Literal]:
    if position == "subject":
        return (iri, P, OBJ)
    if position == "predicate":
        return (S, iri, OBJ)
    if position == "object":
        return (S, P, iri)
    assert position == "datatype"
    return (S, P, Literal("value", datatype=iri))


@pytest.mark.parametrize("fmt", ["nt", "nt11", "nquads"])
@pytest.mark.parametrize(
    "position, relative",
    [
        (position, relative)
        for position in ["subject", "predicate", "object", "datatype"]
        for relative in RELATIVE
        # The existing serializers omit an empty datatype.
        if position != "datatype" or relative
    ],
)
def test_relative_iri_is_rejected(fmt: str, position: str, relative: str) -> None:
    iri = URIRef(relative)
    triple = _triple(position, iri)
    graph = Graph()
    graph.add(triple)

    message = re.escape(f'Cannot serialize relative IRI "{relative}"')
    stream = BytesIO()
    with pytest.raises(ValueError, match=message):
        graph.serialize(destination=stream, format=fmt)
    assert stream.getvalue() == b""

    if fmt == "nt":
        with pytest.raises(ValueError, match=message):
            graph.serialize(format=fmt, canon=True)

    dataset = Dataset()
    dataset.graph(URIRef("urn:graph")).add(triple)
    if fmt == "nquads":
        with pytest.raises(ValueError, match=message):
            dataset.serialize(format=fmt)


@pytest.mark.parametrize("obj", [OBJ, Literal("value"), Literal(1)])
def test_nquads_rejects_relative_graph_name(obj: URIRef | Literal) -> None:
    dataset = Dataset()
    dataset.graph(URIRef("relative/graph")).add((S, P, obj))
    with pytest.raises(ValueError, match="relative/graph"):
        dataset.serialize(format="nquads")


@pytest.mark.parametrize(
    "relative", ["relative/thing", "", "/absolute/path", "#fragment", "?query"]
)
@pytest.mark.parametrize("position", ["subject", "predicate", "object", "datatype"])
@pytest.mark.parametrize("fmt", ["nt", "nquads"])
def test_parser_still_rejects_relative_iris(
    fmt: str, position: str, relative: str
) -> None:
    s = f"<{relative}>" if position == "subject" else f"<{S}>"
    p = f"<{relative}>" if position == "predicate" else f"<{P}>"
    o = f"<{OBJ}>"
    if position == "object":
        o = f"<{relative}>"
    elif position == "datatype":
        o = f'"value"^^<{relative}>'
    graph = Dataset() if fmt == "nquads" else Graph()
    with pytest.raises(ParserError):
        graph.parse(data=f"{s} {p} {o} .\n", format=fmt)


@pytest.mark.parametrize(
    "iri",
    [
        "http://example.org/a/../b#fragment",
        "HTTPS://example.org/路径",
        "urn:example:thing",
        "mailto:person@example.org",
        "custom+scheme-1.0:value",
        "a:",
    ],
)
def test_absolute_iris_round_trip(iri: str) -> None:
    term = URIRef(iri)
    graph = Graph()
    triples = {
        (term, P, OBJ),
        (S, term, OBJ),
        (S, P, term),
        (S, P, Literal("value", datatype=term)),
    }
    for triple in triples:
        graph.add(triple)

    nt = graph.serialize(format="nt")
    assert set(Graph().parse(data=nt, format="nt")) == triples
    assert (
        set(Graph().parse(data=graph.serialize(format="nt", canon=True), format="nt"))
        == triples
    )

    dataset = Dataset()
    for triple in triples:
        dataset.graph(term).add(triple)
        dataset.add(triple)
    nq = dataset.serialize(format="nquads")
    parsed = Dataset()
    parsed.parse(data=nq, format="nquads")
    assert {
        (s, p, o, None if c == parsed.default_graph.identifier else c)
        for s, p, o, c in parsed.quads()
    } == {
        (s, p, o, None if c == dataset.default_graph.identifier else c)
        for s, p, o, c in dataset.quads()
    }


def test_blank_nodes_and_literal_content_are_unchanged() -> None:
    dataset = Dataset()
    subject = BNode("subject")
    graph_name = BNode("graph")
    literals = [
        Literal("<relative>"),
        Literal('quote " <relative> and backslash \\'),
        Literal("<relative>", lang="en"),
        Literal(42),
    ]
    for literal in literals:
        dataset.graph(graph_name).add((subject, P, literal))
    dataset.graph(graph_name).add((subject, P, BNode("object")))

    nt = dataset.serialize(format="nt")
    assert '"<relative>"' in nt
    assert len(Graph().parse(data=nt, format="nt")) == len(literals) + 1

    nq = dataset.serialize(format="nquads")
    parsed = Dataset()
    parsed.parse(data=nq, format="nquads")
    assert len(parsed) == len(literals) + 1
    assert {o for _, _, o, _ in parsed.quads()} >= set(literals)


def test_unusual_blank_node_labels_do_not_hide_relative_iris() -> None:
    graph = Graph()
    subject = BNode("blank label")
    graph.add((subject, P, OBJ))
    assert graph.serialize(format="nt") == f"_:blank label <{P}> <{OBJ}> .\n"

    graph.add((subject, P, URIRef("relative")))
    with pytest.raises(ValueError, match="relative"):
        graph.serialize(format="nt")


def test_variables_keep_existing_serialization() -> None:
    graph = Graph()
    graph.add((S, P, Variable("v")))
    assert graph.serialize(format="nt") == f"<{S}> <{P}> ?v .\n"


@pytest.mark.parametrize("fmt", ["turtle", "n3", "trig"])
def test_other_formats_still_allow_relative_iris(fmt: str) -> None:
    graph = Graph()
    graph.add((URIRef("relative/thing"), P, Literal("value")))
    output = graph.serialize(format=fmt)
    assert "<relative/thing>" in output
    parsed = Dataset() if fmt == "trig" else Graph()
    parsed.parse(data=output, format=fmt, publicID="http://example.org/base/")
    triples = (
        {(s, p, o) for s, p, o, _ in parsed.quads()}
        if isinstance(parsed, Dataset)
        else set(parsed)
    )
    assert triples == {
        (URIRef("http://example.org/base/relative/thing"), P, Literal("value"))
    }


def test_shared_chunk_and_patch_serializers_reject_relative_iris(
    tmp_path: Path,
) -> None:
    graph = Graph()
    for i in range(2):
        graph.add((URIRef(f"relative/{i}"), P, OBJ))
    with pytest.raises(ValueError, match="relative/"):
        serialize_in_chunks(graph, max_triples=1, output_dir=tmp_path)

    dataset = Dataset()
    dataset.add((URIRef("relative/default"), P, OBJ))
    with pytest.raises(ValueError, match="relative/default"):
        dataset.serialize(format="patch")

    named = Dataset()
    named.graph(URIRef("relative/graph")).add((S, P, OBJ))
    with pytest.raises(ValueError, match="relative/graph"):
        named.serialize(format="patch")
