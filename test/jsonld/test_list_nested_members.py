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
