from __future__ import annotations

import json

from rdflib import Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import NamespaceManager
from rdflib.plugins.parsers.jsonld import _ContextAwareGraph

EX = Namespace("http://example.org/")
CUSTOM = Namespace("http://custom.example.org/")

SIMPLE_JSONLD = """
{
  "@context": {
    "ex": "http://example.org/"
  },
  "@id": "ex:subject",
  "ex:predicate": "value"
}
"""

VOCAB_JSONLD = """
{
  "@context": {
    "@vocab": "http://example.org/vocab/",
    "ex": "http://example.org/"
  },
  "@id": "ex:subject",
  "title": "Example"
}
"""

NAMED_GRAPH_ID = URIRef("http://example.org/named-graph")
NAMED_GRAPH_JSONLD = """
{
  "@context": {
    "ex": "http://example.org/"
  },
  "@id": "http://example.org/named-graph",
  "@graph": {
    "@id": "ex:subject",
    "ex:predicate": "value"
  }
}
"""


def test_graph_bind_namespaces_none() -> None:
    graph = Graph(bind_namespaces="none")
    assert dict(graph.namespaces()) == {}

    graph.parse(data=SIMPLE_JSONLD, format="json-ld")

    assert dict(graph.namespaces()) == {"ex": URIRef(EX)}
    serialized = json.loads(graph.serialize(format="json-ld", auto_compact=True))
    assert serialized["@context"] == {"ex": str(EX)}


def test_graph_bind_namespaces_none_with_vocab() -> None:
    graph = Graph(bind_namespaces="none")

    graph.parse(data=VOCAB_JSONLD, format="json-ld")

    assert dict(graph.namespaces()) == {
        "": URIRef("http://example.org/vocab/"),
        "ex": URIRef(EX),
    }


def test_graph_bind_namespaces_core() -> None:
    graph = Graph(bind_namespaces="core")
    expected_core = dict(graph.namespaces())
    assert set(expected_core) == {"owl", "rdf", "rdfs", "xsd", "xml"}

    graph.parse(data=SIMPLE_JSONLD, format="json-ld")

    namespaces = dict(graph.namespaces())
    assert namespaces == {**expected_core, "ex": URIRef(EX)}
    assert "brick" not in namespaces
    assert "csvw" not in namespaces
    assert "foaf" not in namespaces


def test_custom_namespace_manager_and_preexisting_bindings_preserved() -> None:
    class TrackingNamespaceManager(NamespaceManager):
        pass

    sink = Graph(bind_namespaces="none")
    custom_nm = TrackingNamespaceManager(sink, bind_namespaces="none")
    custom_nm.bind("custom", CUSTOM)
    sink.namespace_manager = custom_nm

    adapter = _ContextAwareGraph(sink)
    assert adapter.namespace_manager is custom_nm
    assert adapter.default_context.namespace_manager is custom_nm
    assert adapter.get_context(NAMED_GRAPH_ID).namespace_manager is custom_nm

    sink.parse(data=SIMPLE_JSONLD, format="json-ld")
    assert sink.namespace_manager is custom_nm
    assert dict(sink.namespaces()) == {
        "custom": URIRef(CUSTOM),
        "ex": URIRef(EX),
    }

    named_sink = Graph(bind_namespaces="none")
    named_nm = TrackingNamespaceManager(named_sink, bind_namespaces="none")
    named_nm.bind("custom", CUSTOM)
    named_sink.namespace_manager = named_nm

    named_sink.parse(data=NAMED_GRAPH_JSONLD, format="json-ld")
    assert named_sink.namespace_manager is named_nm
    assert dict(named_sink.namespaces()) == {
        "custom": URIRef(CUSTOM),
        "ex": URIRef(EX),
    }
    named_graph = Graph(
        store=named_sink.store,
        identifier=NAMED_GRAPH_ID,
        namespace_manager=named_sink.namespace_manager,
    )
    assert (EX.subject, EX.predicate, Literal("value")) in named_graph
    assert len(named_graph) == 1


def test_dataset_bind_namespaces_none() -> None:
    dataset = Dataset(bind_namespaces="none")
    assert dict(dataset.namespaces()) == {}

    dataset.parse(data=SIMPLE_JSONLD, format="json-ld")

    assert dict(dataset.namespaces()) == {"ex": URIRef(EX)}

    dataset_via_default = Dataset(bind_namespaces="none")
    dataset_via_default.default_graph.parse(data=SIMPLE_JSONLD, format="json-ld")

    assert dict(dataset_via_default.namespaces()) == {"ex": URIRef(EX)}
    assert dict(dataset_via_default.default_graph.namespaces()) == {"ex": URIRef(EX)}
