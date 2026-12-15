"""
A ``null`` value under a term with ``"@container": "@list"`` is dropped.

JSON-LD 1.1 expansion ignores a key whose value expands to ``null`` (step
13.10) before it turns the value into a list (step 13.11), so ``"p": null``
gives no triple, and neither does a value object whose ``@value`` is
``null``. The parser read both as an empty list, ``rdf:nil``. An empty
array, or an array of nulls only, is still the empty list.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace
from rdflib.collection import Collection
from rdflib.compare import isomorphic

NS = Namespace("http://example.org/ns/")
CONTEXT = {
    "@vocab": str(NS),
    "list": {"@id": str(NS.p), "@container": "@list"},
    "idList": {"@id": str(NS.p), "@container": "@list", "@type": "@id"},
}


def _parse(key: str, value: Any) -> Graph:
    doc = {"@context": CONTEXT, "@id": str(NS.s), key: value}
    return Graph().parse(data=json.dumps(doc), format="json-ld")


@pytest.mark.parametrize("key", ["list", "idList"])
@pytest.mark.parametrize(
    "value",
    [None, {"@value": None}, {"@value": None, "@language": "en"}],
    ids=["null", "null-value", "null-language-value"],
)
def test_a_null_under_a_list_term_gives_no_triple(key: str, value: Any) -> None:
    assert len(_parse(key, value)) == 0


@pytest.mark.parametrize("value", [[], [None]], ids=["empty", "only-null"])
def test_an_array_without_members_under_a_list_term_is_rdf_nil(value: Any) -> None:
    assert set(_parse("list", value)) == {(NS.s, NS.p, RDF.nil)}


def test_null_members_of_a_list_are_dropped() -> None:
    expected = Graph()
    head = BNode()
    Collection(expected, head, [Literal(1), Literal(2)])
    expected.add((NS.s, NS.p, head))
    assert isomorphic(_parse("list", [1, None, 2]), expected)
