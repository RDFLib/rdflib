from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import OWL, RDF, Graph, Literal, Namespace, URIRef
from rdflib.plugins.shared.jsonld.errors import JSONLDException


def _parse_jsonld(doc: object) -> Graph:
    return Graph().parse(data=json.dumps(doc), format="json-ld")


def test_issue_1950_node_object_as_type_rejected() -> None:
    doc = {
        "@context": {
            "kb": "http://example.org/kb/",
            "owl": "http://www.w3.org/2002/07/owl#",
        },
        "@graph": {
            "@id": "kb:individual-a",
            "@type": {
                "@id": "http://example.org/ontology/core/MyClassA",
                "@type": "owl:Class",
            },
        },
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(doc)


@pytest.mark.parametrize(
    "bad_type",
    [
        True,
        123,
        None,
        [{"@id": "http://example.org/A"}],
        ["http://example.org/A", 42],
    ],
)
def test_non_string_node_type_values_rejected(bad_type: Any) -> None:
    doc = {
        "@id": "http://example.org/s",
        "@type": bad_type,
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(doc)


def test_top_level_and_aliased_invalid_type_rejected() -> None:
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld({"@type": True})

    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld({"@value": "abc", "@type": False})

    aliased_doc = {
        "@context": {"type": "@type"},
        "@id": "http://example.org/s",
        "type": {"@id": "http://example.org/ClassA"},
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(aliased_doc)

    expanded_alias_doc = {
        "@context": {"kind": {"@id": "@type"}},
        "@id": "http://example.org/s",
        "kind": False,
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(expanded_alias_doc)

    # Ordinary properties mapped directly to rdf:type remain unrestricted.
    rdf_type_prop_doc = {
        "@context": {"kind": {"@id": str(RDF.type)}},
        "@id": "http://example.org/s",
        "kind": False,
    }
    g = _parse_jsonld(rdf_type_prop_doc)
    assert (URIRef("http://example.org/s"), RDF.type, Literal(False)) in g

    json_alias_doc = {
        "@context": {"type": "@type"},
        "@id": "http://example.org/s",
        "http://example.org/p": {"@value": {}, "type": "@json", "@type": False},
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(json_alias_doc)


@pytest.mark.parametrize(
    "bad_value_type",
    [
        {"@id": "http://example.org/dt"},
        False,
        None,
        ["http://example.org/dt"],
    ],
)
def test_value_object_invalid_type_rejected(bad_value_type: Any) -> None:
    doc = {
        "@id": "http://example.org/s",
        "http://example.org/p": {"@value": "abc", "@type": bad_value_type},
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(doc)


def test_valid_string_and_list_types_and_null_context_coercion() -> None:
    kb = Namespace("http://example.org/kb/")
    doc = {
        "@context": {
            "kb": str(kb),
            "owl": str(OWL),
            "label": {"@id": "http://example.org/label", "@type": None},
        },
        "@graph": [
            {
                "@id": "kb:a",
                "@type": "owl:Class",
                "label": "hello",
            },
            {
                "@id": "kb:b",
                "@type": ["owl:Class", "kb:Thing"],
            },
            {
                "@id": "kb:c",
                "@type": [],
                "label": "empty-type-list",
            },
        ],
    }

    g = _parse_jsonld(doc)
    assert (kb.a, RDF.type, OWL.Class) in g
    assert (kb.a, URIRef("http://example.org/label"), Literal("hello")) in g
    assert (kb.b, RDF.type, OWL.Class) in g
    assert (kb.b, RDF.type, kb.Thing) in g
    assert (kb.c, URIRef("http://example.org/label"), Literal("empty-type-list")) in g


@pytest.mark.parametrize("bad_type", [None, False, 0])
def test_type_map_container_rejects_falsy_non_string_types(bad_type: Any) -> None:
    doc = {
        "@context": {
            "@version": 1.1,
            "ex": "http://example.org/",
            "byType": {"@id": "ex:hasItem", "@container": "@type"},
        },
        "@id": "ex:root",
        "byType": {
            "ex:ExtraType": {"@id": "ex:item1", "@type": bad_type},
        },
    }
    with pytest.raises(JSONLDException, match="invalid type value"):
        _parse_jsonld(doc)


def test_type_map_container_accepts_valid_string_empty_string_and_list_types() -> None:
    doc = {
        "@context": {
            "@version": 1.1,
            "@base": "http://example.org/base",
            "ex": "http://example.org/",
            "byType": {"@id": "ex:hasItem", "@container": "@type"},
        },
        "@id": "ex:root",
        "byType": {
            "ex:ExtraType": [
                {"@id": "ex:item1", "@type": "ex:BaseType"},
                {"@id": "ex:item2", "@type": ["ex:T1", "ex:T2"]},
                {"@id": "ex:item3", "@type": []},
                {"@id": "ex:item4", "@type": ""},
            ],
        },
    }
    g = _parse_jsonld(doc)
    assert (
        URIRef("http://example.org/item1"),
        RDF.type,
        URIRef("http://example.org/BaseType"),
    ) in g
    assert (
        URIRef("http://example.org/item1"),
        RDF.type,
        URIRef("http://example.org/ExtraType"),
    ) in g
    assert (
        URIRef("http://example.org/item2"),
        RDF.type,
        URIRef("http://example.org/T1"),
    ) in g
    assert (
        URIRef("http://example.org/item2"),
        RDF.type,
        URIRef("http://example.org/T2"),
    ) in g
    assert (
        URIRef("http://example.org/item3"),
        RDF.type,
        URIRef("http://example.org/ExtraType"),
    ) in g
    assert (
        URIRef("http://example.org/item4"),
        RDF.type,
        URIRef("http://example.org/base"),
    ) in g
