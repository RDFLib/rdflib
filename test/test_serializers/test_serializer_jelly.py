"""Tests for the Jelly-RDF format, provided by pyjelly."""

from __future__ import annotations

import subprocess
import sys
from collections import Counter
from io import BytesIO
from pathlib import Path

import pytest

import rdflib.plugin
from rdflib import XSD, BNode, Dataset, Graph, Literal, URIRef
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, ConjunctiveGraph
from rdflib.parser import Parser
from rdflib.serializer import Serializer
from rdflib.util import guess_format
from test.utils import GraphHelper
from test.utils.destination import DestinationType

pytest.importorskip("pyjelly")

EG = "http://example.com/"

TRIG_DATA = """
@prefix eg: <http://example.com/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

eg:s0 eg:p0 eg:o0 , "plain" , "English"@en , 42 , "2021-12-03"^^xsd:date ;
    eg:p1 [ eg:p2 "nested" ] ;
    eg:p3 "multi\\nline \\u00e9\\u4e2d" .

eg:g0 {
    eg:s1 eg:p0 eg:o1 , _:b0 .
    _:b0 eg:p1 "in a named graph" .
}

_:g1 {
    eg:s2 eg:p0 eg:o2 .
}
"""


@pytest.fixture
def graph() -> Graph:
    graph = Graph()
    graph.parse(data=TRIG_DATA, format="trig")
    return graph


@pytest.fixture
def dataset() -> Dataset:
    dataset = Dataset()
    dataset.parse(data=TRIG_DATA, format="trig")
    return dataset


@pytest.mark.parametrize(
    ("kind", "names", "class_name"),
    [
        (Parser, ["jelly", "application/x-jelly-rdf"], "RDFLibJellyParser"),
        (Serializer, ["jelly", "application/x-jelly-rdf"], "RDFLibJellySerializer"),
    ],
)
def test_plugins(kind: type, names: list[str], class_name: str) -> None:
    for name in names:
        assert rdflib.plugin.get(name, kind).__name__ == class_name


def test_guess_format() -> None:
    assert guess_format("data.jelly") == "jelly"


def test_import_does_not_load_pyjelly() -> None:
    """pyjelly and protobuf are only imported when the format is used."""
    code = (
        "import sys, rdflib;"
        "print('pyjelly' in sys.modules, 'google.protobuf' in sys.modules)"
    )
    output = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert output.stdout.strip() == "False False"


def test_graph_roundtrip(graph: Graph) -> None:
    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Graph().parse(data=data, format="jelly")
    GraphHelper.assert_isomorphic(graph, parsed)


def _bnode_named_graphs(dataset: Dataset) -> Counter[frozenset]:
    """Graphs named by blank nodes, which `assert_cgraph_isomorphic` skips."""
    return Counter(
        frozenset(graph)
        for graph in dataset.graphs()
        if isinstance(graph.identifier, BNode)
    )


def test_dataset_roundtrip(dataset: Dataset) -> None:
    data = dataset.serialize(format="jelly", encoding="utf-8")
    parsed = Dataset().parse(data=data, format="jelly")
    GraphHelper.assert_cgraph_isomorphic(dataset, parsed, exclude_bnodes=True)
    assert _bnode_named_graphs(parsed) == _bnode_named_graphs(dataset)
    assert len(parsed.graph(DATASET_DEFAULT_GRAPH_ID)) == len(
        dataset.graph(DATASET_DEFAULT_GRAPH_ID)
    )
    assert len(parsed.graph(URIRef(f"{EG}g0"))) == 3


def test_triples_into_dataset(graph: Graph) -> None:
    """A stream of triples goes into the default graph of a Dataset."""
    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Dataset().parse(data=data, format="jelly")
    GraphHelper.assert_isomorphic(graph, parsed.graph(DATASET_DEFAULT_GRAPH_ID))


def test_quads_into_graph(dataset: Dataset) -> None:
    """
    A plain Graph gets the default graph of a stream of quads, the same as with
    N-Quads.
    """
    data = dataset.serialize(format="jelly", encoding="utf-8")
    parsed = Graph().parse(data=data, format="jelly")
    expected = Graph().parse(data=dataset.serialize(format="nquads"), format="nquads")
    assert len(parsed) == 8
    GraphHelper.assert_isomorphic(expected, parsed)


@pytest.mark.parametrize(
    "destination_type",
    [
        DestinationType.PATH,
        DestinationType.PURE_PATH,
        DestinationType.STR_PATH,
        DestinationType.FILE_URI,
        DestinationType.BINARY_IO,
    ],
)
def test_serialize_destinations(
    tmp_path: Path, graph: Graph, destination_type: DestinationType
) -> None:
    with destination_type.make_ref(tmp_path) as dest_ref:
        assert dest_ref is not None
        result = graph.serialize(dest_ref.param, format="jelly")  # type: ignore[arg-type]
    assert result is graph
    expected = graph.serialize(format="jelly", encoding="utf-8")
    assert dest_ref.path.read_bytes() == expected


def test_parse_path_without_format(tmp_path: Path, graph: Graph) -> None:
    """The format of a .jelly file is guessed from its suffix."""
    path = tmp_path / "data.jelly"
    graph.serialize(path, format="jelly")
    GraphHelper.assert_isomorphic(graph, Graph().parse(path))


def test_parse_binary_io(graph: Graph) -> None:
    data = graph.serialize(format="jelly", encoding="utf-8")
    GraphHelper.assert_isomorphic(
        graph, Graph().parse(BytesIO(data), format="application/x-jelly-rdf")
    )


def test_serialize_to_str_fails(graph: Graph) -> None:
    """Jelly is binary, so it can't be returned as str."""
    with pytest.raises(ValueError, match="binary"):
        graph.serialize(format="jelly")


def test_namespaces() -> None:
    """Namespace declarations are only written when the options ask for them."""
    from pyjelly.options import StreamParameters
    from pyjelly.serialize.streams import SerializerOptions

    graph = Graph(bind_namespaces="none")
    graph.bind("eg", EG)
    graph.add((URIRef(f"{EG}s"), URIRef(f"{EG}p"), URIRef(f"{EG}o")))

    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Graph(bind_namespaces="none").parse(data=data, format="jelly")
    assert "eg" not in dict(parsed.namespaces())

    options = SerializerOptions(params=StreamParameters(namespace_declarations=True))
    data = graph.serialize(format="jelly", encoding="utf-8", options=options)
    parsed = Graph(bind_namespaces="none").parse(data=data, format="jelly")
    assert dict(parsed.namespaces())["eg"] == URIRef(EG)


def test_xsd_string() -> None:
    """
    In RDF 1.1 "x"^^xsd:string and "x" are the same term, and Jelly writes both as
    "x".
    """
    original = Literal("x", datatype=XSD.string)
    graph = Graph()
    graph.add((URIRef(f"{EG}s"), URIRef(f"{EG}p"), original))
    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Graph().parse(data=data, format="jelly")
    (literal,) = parsed.objects()
    assert literal == original
    assert isinstance(literal, Literal) and literal.datatype == XSD.string


def test_conjunctive_graph(dataset: Dataset) -> None:
    """A ConjunctiveGraph is written as quads, with all its graphs."""
    with pytest.warns(DeprecationWarning):
        graph = ConjunctiveGraph()
    graph.parse(data=TRIG_DATA, format="trig")
    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Dataset().parse(data=data, format="jelly")
    GraphHelper.assert_cgraph_isomorphic(dataset, parsed, exclude_bnodes=True)
    assert _bnode_named_graphs(parsed) == _bnode_named_graphs(dataset)
    assert len(parsed.graph(URIRef(f"{EG}g0"))) == 3


def test_language_tag_case() -> None:
    """
    Language tags that differ only in case are the same in RDF 1.2, and for
    rdflib's Literal.__eq__. Jelly may write either case for both. (The graphs
    are compared as sets, as rdflib.compare compares the tags with case.)
    """
    graph = Graph()
    graph.add((URIRef(f"{EG}s"), URIRef(f"{EG}p"), Literal("x", lang="en")))
    graph.add((URIRef(f"{EG}s"), URIRef(f"{EG}q"), Literal("x", lang="EN")))
    data = graph.serialize(format="jelly", encoding="utf-8")
    parsed = Graph().parse(data=data, format="jelly")
    assert set(parsed) == set(graph)
    assert parsed.value(URIRef(f"{EG}s"), URIRef(f"{EG}q")) == Literal("x", lang="EN")


@pytest.mark.parametrize("shared_store", [False, True])
def test_read_only_aggregate_exports_only_members(shared_store):
    from rdflib.graph import ReadOnlyGraphAggregate

    dataset = Dataset()
    member = dataset.graph(URIRef("urn:member"))
    other = dataset.graph(URIRef("urn:other"))
    triple = (URIRef("urn:s"), URIRef("urn:p"), Literal("shared"))
    member.add(triple)
    other.add(triple)
    aggregate = ReadOnlyGraphAggregate(
        [member], store=dataset.store if shared_store else "default"
    )
    result = Dataset().parse(
        data=aggregate.serialize(format="jelly", encoding="utf-8"), format="jelly"
    )
    assert set(result.quads()) == {(*triple, member.identifier)}


@pytest.mark.parametrize("builtin_memory", [False, True])
def test_aggregate_writes_before_exhausting_store(builtin_memory):
    from rdflib.graph import ReadOnlyGraphAggregate
    from rdflib.plugins.stores.memory import Memory

    class CustomStore(Memory):
        """A store without pyjelly's direct Memory-index optimization."""

    dest = BytesIO()

    class GeneratedAggregate(ReadOnlyGraphAggregate):
        def quads(self, pattern):
            for index in range(5000):
                yield URIRef(f"urn:s{index}"), URIRef("urn:p"), Literal(index), member
            assert dest.tell() > 0

    member = Graph(identifier=URIRef("urn:member"))
    aggregate = GeneratedAggregate(
        [member], store=Memory() if builtin_memory else CustomStore()
    )
    aggregate.serialize(dest, format="jelly")
    assert len(Dataset().parse(data=dest.getvalue(), format="jelly")) == 5000


def test_grouped_aggregate_reads_only_selected_quads():
    from pyjelly import jelly
    from pyjelly.integrations.rdflib.parse import parse_jelly_grouped
    from pyjelly.serialize.streams import SerializerOptions

    from rdflib.graph import ReadOnlyGraphAggregate

    class FilteredAggregate(ReadOnlyGraphAggregate):
        def quads(self, pattern):
            for quad in super().quads(pattern):
                if quad[0] == URIRef("urn:selected"):
                    yield quad

    graph = Graph(identifier=URIRef("urn:member"))
    selected = (URIRef("urn:selected"), URIRef("urn:p"), Literal(1))
    graph.add(selected)
    graph.add((URIRef("urn:excluded"), URIRef("urn:p"), Literal(2)))
    second = Graph(identifier=graph.identifier)
    another = (URIRef("urn:selected"), URIRef("urn:p"), Literal(3))
    second.add(another)
    aggregate = FilteredAggregate([graph, second])
    options = SerializerOptions(logical_type=jelly.LOGICAL_STREAM_TYPE_GRAPHS)
    data = aggregate.serialize(format="jelly", encoding="utf-8", options=options)
    groups = [set(group) for group in parse_jelly_grouped(BytesIO(data))]
    assert [group for group in groups if group] == [{selected, another}]


@pytest.mark.parametrize("format", ["jelly", "application/x-jelly-rdf"])
def test_utf8_decodable_jelly_still_requires_binary_output(format):
    from pyjelly.options import LookupPreset, StreamParameters
    from pyjelly.serialize.streams import SerializerOptions

    options = SerializerOptions(
        params=StreamParameters(
            version=1, generalized_statements=False, rdf_star=False
        ),
        lookup_preset=LookupPreset(max_names=16, max_prefixes=8, max_datatypes=8),
    )
    graph = Graph()
    data = graph.serialize(format=format, encoding="utf-8", options=options)
    assert data and data.isascii()
    with pytest.raises(ValueError, match="binary"):
        graph.serialize(format=format, options=options)
