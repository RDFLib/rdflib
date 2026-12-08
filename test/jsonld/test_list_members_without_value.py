"""
A JSON-LD list member that expansion drops gets no cell in the RDF list.

JSON-LD 1.1 expansion turns ``{"@value": null}`` (step 15.3) and a map with
only ``@language`` (step 18) into null and drops it from the array (step 5.2.3),
so the list has one cell per remaining member. The parser used to link a cell
to itself, or end the list with a cell that has no ``rdf:first``, when such a
member came after the first one.

A member that expansion keeps but that gives no RDF term, such as a language tag
with a space or a relative IRI with no base, still gets a cell, without
``rdf:first`` (List to RDF Conversion, 8.3.2 step 3.3).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace
from rdflib.collection import Collection
from rdflib.compare import isomorphic

NS = Namespace("http://example.org/ns/")
NULL = {"@value": None}
LANGUAGE_ONLY = {"@language": "en"}


def _list_graph(members: list[Any]) -> Graph:
    expected = Graph()
    head = BNode()
    Collection(expected, head, [Literal(m) for m in members])
    expected.add((NS.s, NS.p, head))
    return expected


def _parse_list_object(members: list[Any], context: Any = None) -> Graph:
    doc = {"@id": str(NS.s), str(NS.p): {"@list": members}}
    if context is not None:
        doc["@context"] = context
    return Graph().parse(data=json.dumps(doc), format="json-ld")


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ([1, NULL, 2], [1, 2]),
        ([1, NULL], [1]),
        ([NULL, 1], [1]),
        ([1, NULL, NULL, 2, NULL], [1, 2]),
        ([1, LANGUAGE_ONLY, 2], [1, 2]),
    ],
    ids=["middle", "last", "first", "several", "language-only"],
)
@pytest.mark.parametrize("form", ["list-object", "list-term"])
def test_a_member_without_value_gets_no_list_cell(
    members: list[Any], expected: list[Any], form: str
) -> None:
    if form == "list-object":
        g = _parse_list_object(members)
    else:
        doc = {
            "@context": {"p": {"@id": str(NS.p), "@container": "@list"}},
            "@id": str(NS.s),
            "p": members,
        }
        g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, _list_graph(expected))


@pytest.mark.parametrize(
    "members", [[NULL], [LANGUAGE_ONLY], [NULL, LANGUAGE_ONLY]], ids=str
)
def test_a_list_of_dropped_members_is_rdf_nil(members: list[Any]) -> None:
    assert set(_parse_list_object(members)) == {(NS.s, NS.p, RDF.nil)}


@pytest.mark.parametrize(
    ("members", "context"),
    [
        ([1, {"@value": "x", "@language": "en US"}, 2], None),
        (
            [{"@id": str(NS.a)}, {"@id": "relative"}, {"@id": str(NS.b)}],
            {"@base": None},
        ),
    ],
    ids=["language-tag-with-space", "relative-iri-without-base"],
)
def test_a_member_without_rdf_term_keeps_its_cell(
    members: list[Any], context: Any
) -> None:
    g = _parse_list_object(members, context)
    assert len(list(g.objects(None, RDF.first))) == 2
    assert len(list(g.objects(None, RDF.rest))) == 3
    assert len(set(g.subjects(RDF.rest))) == 3
    assert RDF.nil in set(g.objects(None, RDF.rest))
