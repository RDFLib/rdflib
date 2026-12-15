"""
The value of a term with ``"@container": "@list"`` becomes one list.

JSON-LD 1.1 expansion expands the value first and makes a list of it only if
it is not a list object already (step 13.11). A list object is the list, a
set object expands to its value, and under ``"@type": "@json"`` the whole
value is one JSON literal. The parser wrapped a list object or set object in
a second list, and wrote a JSON value without its list.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace
from rdflib.collection import Collection
from rdflib.compare import isomorphic
from rdflib.term import Node

NS = Namespace("http://example.org/ns/")
CONTEXT = {
    "@version": 1.1,
    "list": {"@id": str(NS.p), "@container": "@list"},
    "idList": {"@id": str(NS.p), "@container": "@list", "@type": "@id"},
    "jsonList": {"@id": str(NS.p), "@container": "@list", "@type": "@json"},
    # Keyword aliases defined in the term's own context apply to its value.
    "scoped": {
        "@id": str(NS.p),
        "@container": "@list",
        "@context": {"SL": "@list", "SS": "@set", "SV": "@value"},
    },
}


def _parse(key: str, value: Any) -> Graph:
    doc = {"@context": CONTEXT, "@id": str(NS.s), key: value}
    return Graph().parse(data=json.dumps(doc), format="json-ld")


def _list(graph: Graph, members: tuple[Any, ...]) -> Node:
    """Add the list of ``members`` to ``graph``; a tuple member is a nested list."""
    if not members:
        return RDF.nil
    head = BNode()
    items = [_list(graph, m) if isinstance(m, tuple) else m for m in members]
    Collection(graph, head, items)
    return head


def _expected(*members: Any) -> Graph:
    graph = Graph()
    graph.add((NS.s, NS.p, _list(graph, members)))
    return graph


ONE = Literal(1)
TWO = Literal(2)


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("list", {"@list": [1]}, _expected(ONE)),
        ("list", {"@list": []}, _expected()),
        ("list", {"@list": [1, [2]]}, _expected(ONE, (TWO,))),
        ("list", {"@list": None}, _expected()),
        ("scoped", {"SL": [1]}, _expected(ONE)),
        ("idList", {"@list": [str(NS.a)]}, _expected(NS.a)),
        ("list", {"@set": [1]}, _expected(ONE)),
        ("list", {"@set": 1}, _expected(ONE)),
        ("list", {"@set": []}, _expected()),
        ("list", {"@set": [1, [2]]}, _expected(ONE, (TWO,))),
        ("idList", {"@set": [str(NS.a)]}, _expected(NS.a)),
        ("scoped", {"SS": [1]}, _expected(ONE)),
        ("list", {"@list": {"@set": [1, 2]}}, _expected(ONE, TWO)),
    ],
    ids=[
        "list",
        "empty-list",
        "list-of-lists",
        "null-list",
        "scoped-list-alias",
        "id-list",
        "set",
        "set-of-one",
        "empty-set",
        "set-of-lists",
        "id-set",
        "scoped-set-alias",
        "list-of-set",
    ],
)
def test_a_list_or_set_object_is_the_list(
    key: str, value: Any, expected: Graph
) -> None:
    assert isomorphic(_parse(key, value), expected)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("list", {"@set": None}),
        ("list", {"@set": {"@value": None}}),
        ("list", {"@value": []}),
        ("list", {"@language": "en"}),
        ("scoped", {"SV": None}),
        # Expansion drops the key that expands to no IRI (step 13.3).
        ("list", {"@language": "en", "unmapped": 1}),
    ],
    ids=[
        "null-set",
        "set-of-null-value",
        "empty-value",
        "language-only",
        "scoped",
        "language-and-unmapped-key",
    ],
)
def test_a_value_that_expands_to_null_gives_no_triple(key: str, value: Any) -> None:
    assert len(_parse(key, value)) == 0


@pytest.mark.parametrize(
    ("value", "lexical"),
    [(None, "null"), ([1, 2], "[1,2]"), ({"@list": [1]}, '{"@list":[1]}')],
    ids=["null", "array", "list-object"],
)
def test_a_json_value_is_the_one_member_of_the_list(value: Any, lexical: str) -> None:
    expected = _expected(Literal(lexical, datatype=RDF.JSON))
    assert isomorphic(_parse("jsonList", value), expected)


@pytest.mark.parametrize(
    ("alias", "keyword"),
    [("set", "@set"), ("lst", "@list")],
    ids=["set-alias", "list-alias"],
)
def test_local_context_overrides_outer_alias_under_list_term(
    alias: str, keyword: str
) -> None:
    doc = {
        "@context": {
            alias: keyword,
            "list": {"@id": str(NS.p), "@container": "@list"},
        },
        "@id": str(NS.s),
        "list": {
            "@context": {alias: str(NS.q)},
            "@id": str(NS.o),
            alias: "v",
        },
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = _expected(NS.o)
    expected.add((NS.o, NS.q, Literal("v")))
    assert isomorphic(g, expected)
