"""
A string that is a keyword, or has the form of one, is not an IRI. IRI
expansion returns a keyword as is and drops a keyword-shaped string (JSON-LD
1.1 API, section 5.2.2, steps 1 and 2), so a ``@type`` value or a value of a
term with ``"@type": "@vocab"`` that is such a string makes no triple. The
parser used to expand it against ``@vocab`` and add, for example,
``<Georgia> rdf:type <vocab#@id>`` (issue #2168).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, Graph, Literal, Namespace, URIRef

BASE = Namespace("https://examples.r.us/")
VOCAB = Namespace("https://examples.r.us/vocab#")
CONTEXT = {"@base": str(BASE), "@vocab": str(VOCAB)}


def _parse(doc: dict[str, Any]) -> set[tuple[Any, Any, Any]]:
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    return set(g)


def test_issue_2168_type_id_on_a_node_object_adds_no_type() -> None:
    doc = {
        "@context": CONTEXT,
        "@id": "Subject",
        "loc": {"@id": "Georgia", "@type": "@id"},
    }
    assert _parse(doc) == {(BASE.Subject, VOCAB.loc, BASE.Georgia)}


@pytest.mark.parametrize("keyword", ["@id", "@context", "@foo"])
def test_keyword_type_value_adds_no_type(keyword: str) -> None:
    doc = {"@context": CONTEXT, "@id": "S", "@type": ["Thing", keyword]}
    assert _parse(doc) == {(BASE.S, RDF.type, VOCAB.Thing)}


def test_keyword_value_of_a_vocab_typed_term_adds_no_triple() -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@type": "@vocab"}},
        "@id": "S",
        "p": ["@id", "Thing"],
    }
    assert _parse(doc) == {(BASE.S, VOCAB.p, VOCAB.Thing)}


@pytest.mark.parametrize("value", ["@", "email@example"])
def test_strings_that_are_not_keyword_shaped_still_expand(value: str) -> None:
    doc = {"@context": CONTEXT, "@id": "S", "@type": value}
    assert _parse(doc) == {(BASE.S, RDF.type, URIRef(VOCAB + value))}


@pytest.mark.parametrize("values", [["a", "@id", "b"], ["a", "b", "@id"]])
def test_vocab_list_skips_keywords_without_adding_cells(values: list[str]) -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@type": "@vocab", "@container": "@list"}},
        "@id": "S",
        "p": values,
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(BASE.S, VOCAB.p)
    assert head is not None
    assert list(graph.items(head)) == [VOCAB.a, VOCAB.b]
    assert len(graph) == 5


def test_vocab_type_map_skips_keyword_values() -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@type": "@vocab", "@container": "@type"}},
        "@id": "S",
        "p": {"Thing": ["@id", "a"]},
    }
    assert _parse(doc) == {(BASE.S, VOCAB.p, VOCAB.a), (VOCAB.a, RDF.type, VOCAB.Thing)}


def test_vocab_property_index_skips_keyword_values() -> None:
    doc = {
        "@context": {
            **CONTEXT,
            "p": {"@type": "@vocab", "@container": "@index", "@index": "name"},
        },
        "@id": "S",
        "p": {"thing": ["@id", str(BASE.a)]},
    }
    assert _parse(doc) == {
        (BASE.S, VOCAB.p, BASE.a),
        (BASE.a, VOCAB.name, Literal("thing")),
    }


def test_jsonld_10_expands_defined_keyword_shaped_type() -> None:
    doc = {
        "@context": {**CONTEXT, "@foo": str(VOCAB.Thing)},
        "@id": "S",
        "@type": "@foo",
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld", version=1.0)
    assert set(graph) == {(BASE.S, RDF.type, VOCAB.Thing)}


def test_jsonld_10_expands_unknown_terms_but_skips_keywords() -> None:
    doc = {"@context": CONTEXT, "@id": "S", "@type": ["@foo", "@id"]}
    graph = Graph().parse(data=json.dumps(doc), format="json-ld", version=1.0)
    assert set(graph) == {(BASE.S, RDF.type, VOCAB["@foo"])}


@pytest.mark.parametrize("local_context", [None, {}])
def test_jsonld_10_preserves_version_when_resetting_context(
    local_context: dict[str, Any] | None,
) -> None:
    doc = {
        "@id": str(BASE.S),
        str(BASE.p): {
            "@context": local_context,
            "@id": str(BASE.T),
            "@type": ["@foo", "@id", "Thing"],
        },
    }
    graph = Graph().parse(
        data=json.dumps(doc), format="json-ld", version=1.0, publicID=str(BASE)
    )
    assert set(graph.objects(BASE.T, RDF.type)) == {BASE["@foo"], BASE.Thing}
