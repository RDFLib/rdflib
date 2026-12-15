"""
A string that is a keyword, or has the form of one, is not an IRI. IRI
expansion returns a keyword as is and drops a keyword-shaped string (JSON-LD
1.1 API, section 5.2.2, steps 1 and 2), so such a string used as an ``@id``
makes no node and no triple. The parser used to resolve it against the base
IRI and add, for example, ``<s> <p> <base/@type>``, or ``<s> <p> <base>`` for
``"@foo"``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace, URIRef

BASE = Namespace("http://base.org/")
EX = Namespace("http://ex.org/")
CONTEXT = {"@base": str(BASE), "p": {"@id": str(EX.p)}}
KEYWORDS = ["@type", "@id", "@foo"]


def _parse(doc: dict[str, Any]) -> set[tuple[Any, Any, Any]]:
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    return set(g)


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_object_id_adds_no_triple(keyword: str) -> None:
    doc = {
        "@context": CONTEXT,
        "@id": "s",
        "p": [{"@id": keyword, "p": "v"}, {"@id": "o"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_value_of_an_id_typed_term_adds_no_triple(keyword: str) -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@id": str(EX.p), "@type": "@id"}},
        "@id": "s",
        "p": [keyword, "o"],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_subject_id_adds_no_node(keyword: str) -> None:
    doc = {
        "@context": CONTEXT,
        "@graph": [{"@id": keyword, "p": "v"}, {"@id": "s", "p": "v"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, Literal("v"))}


def test_keyword_key_of_an_id_map_adds_no_node() -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@id": str(EX.p), "@container": "@id"}},
        "@id": "s",
        "p": {"@foo": {"p": "v"}, "o": {"p": "v"}},
    }
    assert _parse(doc) == {
        (BASE.s, EX.p, BASE.o),
        (BASE.o, EX.p, Literal("v")),
    }


@pytest.mark.parametrize("value", ["@", "email@example"])
def test_strings_that_are_not_keyword_shaped_still_resolve(value: str) -> None:
    doc = {"@context": CONTEXT, "@id": "s", "p": {"@id": value}}
    assert _parse(doc) == {(BASE.s, EX.p, URIRef(BASE + value))}


NESTED = {"@id": str(EX.o), "p": "v"}


@pytest.mark.parametrize(
    "dropped",
    [
        pytest.param({"@id": "@foo"}, id="keyword-form"),
        pytest.param(
            {"@context": {"@base": None}, "@id": "rel"}, id="relative-no-base"
        ),
    ],
)
@pytest.mark.parametrize(
    "values",
    [
        pytest.param({"p": NESTED}, id="value"),
        pytest.param({"p": {"@list": [NESTED, "w"]}}, id="list"),
        pytest.param({"@reverse": {"p": NESTED}}, id="reverse"),
    ],
)
def test_dropped_subject_keeps_its_nested_nodes(
    dropped: dict[str, Any], values: dict[str, Any]
) -> None:
    # Node map generation still flattens the nested node; only the triples
    # with the dropped subject, and its list, go.
    doc = {"@context": CONTEXT, "@graph": [{**dropped, **values}]}
    assert _parse(doc) == {(EX.o, EX.p, Literal("v"))}


def test_named_graph_of_a_dropped_node_is_dropped() -> None:
    doc = {"@context": CONTEXT, "@id": "@foo", "@graph": [NESTED]}
    assert _parse(doc) == set()


def test_keyword_list_member_keeps_an_empty_cell() -> None:
    # List to RDF Conversion gives the member a cell and adds rdf:first
    # "unless object is null" (JSON-LD 1.1 API, section 8.3.2, step 3.3).
    doc = {"@context": CONTEXT, "@id": "s", "p": {"@list": ["a", {"@id": "@foo"}, "b"]}}
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    cells = [g.value(BASE.s, EX.p)]
    while cells[-1] != RDF.nil and len(cells) < 5:
        assert len(set(g.objects(cells[-1], RDF.rest))) == 1
        cells.append(g.value(cells[-1], RDF.rest))
    assert [g.value(c, RDF.first) for c in cells[:-1]] == [
        Literal("a"),
        None,
        Literal("b"),
    ]
    assert cells[-1] == RDF.nil


@pytest.mark.parametrize("skolemize", [False, True])
def test_compact_iri_with_blank_node_prefix_shares_blank_node(skolemize: bool) -> None:
    doc = {
        "@context": {
            "b": "_:",
            "p": {"@id": "http://example.org/p", "@type": "@id"},
        },
        "@graph": [
            {"@id": "http://example.org/s", "p": "b:o"},
            {"@id": "_:o", "http://example.org/q": "found"},
        ],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld", skolemize=skolemize)
    (obj,) = g.objects(URIRef("http://example.org/s"), URIRef("http://example.org/p"))
    if not skolemize:
        assert isinstance(obj, BNode)
    assert list(g.objects(obj, URIRef("http://example.org/q"))) == [Literal("found")]
