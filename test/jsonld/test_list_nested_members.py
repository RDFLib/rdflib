"""
An array or set object inside a JSON-LD list expands like the expansion
algorithm says.

JSON-LD 1.1 expansion turns a set object into its value (step 17.2), so
``{"@set": null}`` expands to null and is dropped (step 5.2.3). An array member
becomes a list of its own only under a term with ``"@container": "@list"``
(step 5.2.2); otherwise its items join the enclosing list (step 5.2.3). The
parser used to store the text of the array as a string, and to replace a set
object with an empty blank node.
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


def _rdf_list(g: Graph, members: list[Any]) -> Node:
    if not members:
        return RDF.nil
    head = BNode()
    items = [_rdf_list(g, m) if isinstance(m, list) else Literal(m) for m in members]
    Collection(g, head, items)
    return head


def _expected(members: list[Any]) -> Graph:
    g = Graph()
    g.add((NS.s, NS.p, _rdf_list(g, members)))
    return g


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ([1, [2]], [1, 2]),
        ([1, [2, [3]]], [1, 2, 3]),
        ([{"@set": [1]}], [1]),
        ([1, {"@set": [2, 3]}], [1, 2, 3]),
        ([1, None], [1]),
        ([1, []], [1]),
        ([1, {"@set": None}], [1]),
        ([1, {"@set": {"@value": None}}], [1]),
    ],
    ids=[
        "array",
        "deep-array",
        "only-set",
        "set",
        "null",
        "empty-array",
        "set-of-null",
        "set-of-null-value",
    ],
)
def test_list_object_under_plain_property(
    members: list[Any], expected: list[Any]
) -> None:
    doc = {"@id": str(NS.s), str(NS.p): {"@list": members}}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, _expected(expected))


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ([1, {"@set": [2, 3]}], [1, [2, 3]]),
        ([1, {"@set": []}], [1, []]),
        ([1, {"@set": 2}], [1, 2]),
        ([1, {"@set": [2, [3]]}], [1, [2, [3]]]),
        ([1, None], [1]),
        ([1, []], [1, []]),
        ([1, {"@set": None}], [1]),
        ([1, {"@set": {"@value": None}}], [1]),
    ],
    ids=[
        "set",
        "empty-set",
        "set-of-one-value",
        "set-with-array",
        "null",
        "empty-array",
        "set-of-null",
        "set-of-null-value",
    ],
)
def test_set_object_under_list_term(members: list[Any], expected: list[Any]) -> None:
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@container": "@list"}},
        "@id": str(NS.s),
        "p": members,
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, _expected(expected))


@pytest.mark.parametrize(
    ("value", "expected"),
    [({"@set": None}, []), ([1, {"@set": None}], [1])],
    ids=["set-of-null", "set-of-null-in-array"],
)
def test_set_of_null_as_property_value(value: Any, expected: list[Any]) -> None:
    doc = {"@id": str(NS.s), str(NS.p): value}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(g) == {(NS.s, NS.p, Literal(v)) for v in expected}


@pytest.mark.parametrize(
    "member_context",
    [
        pytest.param({"set": str(NS.q)}, id="redefined-iri"),
        pytest.param({"set": None}, id="decoupled-null"),
        pytest.param(None, id="cleared-context"),
    ],
)
@pytest.mark.parametrize("in_list", [True, False], ids=["in-list", "property-value"])
def test_local_context_overrides_outer_set_alias(
    member_context: Any, in_list: bool
) -> None:
    member: dict[str, Any] = {
        "@context": member_context,
        "@id": str(NS.o),
        "set": "v",
    }
    if member_context != {"set": str(NS.q)}:
        member[str(NS.r)] = "w"
    doc = {
        "@context": {"set": "@set", "p": str(NS.p)},
        "@id": str(NS.s),
        "p": {"@list": [member]} if in_list else member,
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    expected = Graph()
    if in_list:
        head = BNode()
        Collection(expected, head, [NS.o])
        expected.add((NS.s, NS.p, head))
    else:
        expected.add((NS.s, NS.p, NS.o))
    if member_context == {"set": str(NS.q)}:
        expected.add((NS.o, NS.q, Literal("v")))
    else:
        expected.add((NS.o, NS.r, Literal("w")))
    assert isomorphic(g, expected)


def test_type_scoped_context_overrides_outer_set_alias_in_list() -> None:
    doc = {
        "@context": {
            "@version": 1.1,
            "set": "@set",
            "p": str(NS.p),
            "T": {"@id": str(NS.T), "@context": {"set": str(NS.q)}},
        },
        "@id": str(NS.s),
        "p": {"@list": [{"@type": "T", "@id": str(NS.o), "set": "v"}]},
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = Graph()
    head = BNode()
    Collection(expected, head, [NS.o])
    expected.add((NS.s, NS.p, head))
    expected.add((NS.o, RDF.type, NS.T))
    expected.add((NS.o, NS.q, Literal("v")))
    assert isomorphic(g, expected)


def test_local_context_on_set_object_applies_to_members() -> None:
    doc = {
        "@id": str(NS.s),
        str(NS.p): {
            "@list": [
                {
                    "@context": {"my_set": "@set", "q": str(NS.q)},
                    "my_set": [{"@id": str(NS.o), "q": "v"}, 2],
                }
            ]
        },
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = Graph()
    head = BNode()
    Collection(expected, head, [NS.o, Literal(2)])
    expected.add((NS.s, NS.p, head))
    expected.add((NS.o, NS.q, Literal("v")))
    assert isomorphic(g, expected)


@pytest.mark.parametrize(
    ("alias", "keyword"),
    [("lst", "@list"), ("val", "@value")],
    ids=["list-alias", "value-alias"],
)
def test_local_context_overrides_outer_list_or_value_alias(
    alias: str, keyword: str
) -> None:
    doc = {
        "@context": {alias: keyword, "p": str(NS.p)},
        "@id": str(NS.s),
        "p": {"@context": {alias: str(NS.q)}, "@id": str(NS.o), alias: "v"},
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(g) == {(NS.s, NS.p, NS.o), (NS.o, NS.q, Literal("v"))}


@pytest.mark.parametrize("falsy_value", [0, False, ""])
def test_top_level_falsy_value_object_is_not_a_node(falsy_value: Any) -> None:
    doc = {"@value": falsy_value, "http://example.org/p": "x"}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert len(g) == 0
