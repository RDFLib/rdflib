"""The JSON-LD parser expands a @nest value in the active context of the
containing node, with the nesting term's property-scoped context layered on
top if it has one, as required by JSON-LD 1.1 Expansion step 14 (regression
test for https://github.com/RDFLib/rdflib/issues/3843).
"""

import json

import pytest

from rdflib import Graph, Literal, URIRef

V = "https://example.org/v/"
SUBJECT = URIRef("https://example.org/a")
TYPE = URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
PARCEL = URIRef(V + "Parcel")
NAME = URIRef(V + "name")


def _parse(doc: dict) -> Graph:
    return Graph().parse(data=json.dumps(doc), format="json-ld")


def test_type_scoped_context_applies_through_a_nest_alias():
    """A term defined by a node's type-scoped context is resolved on a
    @nest value of that node.
    """
    doc = {
        "@context": {
            "@version": 1.1,
            "id": "@id",
            "featureType": "@type",
            "properties": "@nest",
            "Parcel": {"@id": V + "Parcel", "@context": {"name": V + "name"}},
        },
        "id": str(SUBJECT),
        "featureType": "Parcel",
        "properties": {"name": "Lot 1"},
    }

    graph = _parse(doc)

    assert (SUBJECT, TYPE, PARCEL) in graph
    assert (SUBJECT, NAME, Literal("Lot 1")) in graph
    assert len(graph) == 2


def test_property_scoped_context_on_the_nest_term_applies():
    """A property-scoped context on the term aliased to @nest applies to the
    nested object's keys.
    """
    doc = {
        "@context": {
            "@version": 1.1,
            "id": "@id",
            "featureType": "@type",
            "Parcel": V + "Parcel",
            "properties": {"@id": "@nest", "@context": {"name": V + "name"}},
        },
        "id": str(SUBJECT),
        "featureType": "Parcel",
        "properties": {"name": "Lot 1"},
    }

    graph = _parse(doc)

    assert (SUBJECT, TYPE, PARCEL) in graph
    assert (SUBJECT, NAME, Literal("Lot 1")) in graph
    assert len(graph) == 2


@pytest.mark.parametrize("identifier", ["ex:a", ""])
def test_nested_id_uses_the_nesting_terms_scoped_context(identifier: str):
    doc = {
        "@context": {
            "@version": 1.1,
            "@base": str(SUBJECT),
            "properties": {
                "@id": "@nest",
                "@context": {
                    "sid": "@id",
                    "name": str(NAME),
                    "ex": "https://example.org/",
                },
            },
        },
        "properties": {"sid": identifier, "name": "Lot 1"},
    }

    assert set(_parse(doc)) == {(SUBJECT, NAME, Literal("Lot 1"))}


def test_nested_reverse_uses_the_nesting_terms_scoped_context():
    doc = {
        "@context": {
            "@version": 1.1,
            "properties": {
                "@id": "@nest",
                "@context": {"r": "@reverse", "p": V + "p"},
            },
        },
        "@id": str(SUBJECT),
        "properties": {"r": {"p": {"@id": V + "other"}}},
    }
    assert set(_parse(doc)) == {(URIRef(V + "other"), URIRef(V + "p"), SUBJECT)}


def test_nested_id_and_properties_share_scoped_context(monkeypatch):
    from rdflib.plugins.shared.jsonld.context import Context

    original = Context.get_context_for_term
    calls = []

    def count(self, term):
        result = original(self, term)
        if result is not self:
            calls.append(term.name)
        return result

    monkeypatch.setattr(Context, "get_context_for_term", count)
    doc = {
        "@context": {
            "properties": {
                "@id": "@nest",
                "@context": {"sid": "@id", "name": str(NAME)},
            },
        },
        "properties": {"sid": str(SUBJECT), "name": "Lot 1"},
    }
    assert set(_parse(doc)) == {(SUBJECT, NAME, Literal("Lot 1"))}
    assert calls == ["properties"]
