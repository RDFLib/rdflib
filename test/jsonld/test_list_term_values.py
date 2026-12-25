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


@pytest.mark.parametrize(
    ("value", "members"),
    [
        (["hello"], (Literal("hello", lang="en"),)),
        ("hello", (Literal("hello", lang="en"),)),
        ([["hello"]], ((Literal("hello", lang="en"),),)),
    ],
    ids=["array", "scalar", "nested-array"],
)
def test_implicit_list_keeps_type_scoped_context(
    value: Any, members: tuple[Any, ...]
) -> None:
    doc = {
        "@context": {
            "T": {"@id": str(NS.T), "@context": {"@language": "en"}},
            "p": {"@id": str(NS.p), "@container": "@list"},
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": value,
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = _expected(*members)
    expected.add((NS.s, RDF.type, NS.T))
    assert isomorphic(g, expected)


def test_implicit_list_does_not_propagate_type_scoped_context_to_child_nodes() -> None:
    doc = {
        "@context": {
            "T": {"@id": str(NS.T), "@context": {"@language": "en"}},
            "p": {"@id": str(NS.p), "@container": "@list"},
            "q": str(NS.q),
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": ["hello", {"@id": str(NS.o), "q": "world"}],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = _expected(Literal("hello", lang="en"), NS.o)
    expected.add((NS.s, RDF.type, NS.T))
    expected.add((NS.o, NS.q, Literal("world")))
    assert isomorphic(g, expected)


def test_implicit_list_keeps_type_scoped_vocab_terms() -> None:
    doc = {
        "@context": {
            "T": {"@id": str(NS.T), "@context": {"foo": str(NS.foo)}},
            "p": {"@id": str(NS.p), "@container": "@list", "@type": "@vocab"},
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": ["foo"],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = _expected(NS.foo)
    expected.add((NS.s, RDF.type, NS.T))
    assert isomorphic(g, expected)


def test_explicit_list_object_reverts_non_propagating_type_scoped_context() -> None:
    doc = {
        "@context": {
            "T": {"@id": str(NS.T), "@context": {"@language": "en"}},
            "p": {"@id": str(NS.p), "@container": "@list"},
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": {"@list": ["hello"]},
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = _expected(Literal("hello"))
    expected.add((NS.s, RDF.type, NS.T))
    assert isomorphic(g, expected)


def test_local_non_propagating_context_still_applies_node_type_context() -> None:
    """A node's own @propagate: false context must not skip its @type context."""
    doc = {
        "@context": {
            "T": {"@id": str(NS.T), "@context": {"lst": str(NS.q)}},
            "p": str(NS.p),
        },
        "@id": str(NS.s),
        "p": {
            "@context": {"@propagate": False, "lst": "@list"},
            "@id": str(NS.o),
            "@type": "T",
            "lst": ["a"],
        },
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = Graph()
    expected.add((NS.s, NS.p, NS.o))
    expected.add((NS.o, RDF.type, NS.T))
    expected.add((NS.o, NS.q, Literal("a")))
    assert isomorphic(g, expected)


@pytest.mark.parametrize(
    ("context", "value", "expected"),
    [
        (
            {
                "@version": 1.1,
                "p": {
                    "@id": str(NS.p),
                    "@container": "@list",
                    "@context": {"@propagate": False, "@language": "fr"},
                },
            },
            ["hello"],
            _expected(Literal("hello", lang="fr")),
        ),
        (
            {"@version": 1.1, "p": {"@id": str(NS.p), "@container": "@list"}},
            {
                "@context": {"@propagate": False, "@language": "fr"},
                "@list": ["hello"],
            },
            _expected(Literal("hello", lang="fr")),
        ),
        (
            {"@version": 1.1, "p": {"@id": str(NS.p), "@container": "@list"}},
            [
                {
                    "@context": {"@propagate": False, "@language": "fr"},
                    "@set": ["hello"],
                }
            ],
            _expected((Literal("hello", lang="fr"),)),
        ),
    ],
    ids=[
        "property-scoped-non-propagating",
        "list-object-local-non-propagating",
        "set-object-local-non-propagating",
    ],
)
def test_non_propagating_context_applies_to_list_members(
    context: dict[str, Any], value: Any, expected: Graph
) -> None:
    doc = {"@context": context, "@id": str(NS.s), "p": value}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, expected)


def test_nested_list_with_set_body_does_not_add_extra_list_level() -> None:
    doc = {
        "@context": {
            "p": {"@id": str(NS.p), "@container": "@list"},
        },
        "@id": str(NS.s),
        "p": [{"@list": {"@set": [1, 2]}}],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, _expected((Literal(1), Literal(2))))
