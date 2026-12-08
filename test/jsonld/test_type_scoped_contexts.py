"""
The JSON-LD parser applies the scoped context of every type of a node.

Expansion Algorithm (JSON-LD 1.1 Processing Algorithms and API, section
5.1.2), step 11.2: "For each term which is a value of value ordered
lexicographically, if term is a string, and term's term definition in
type-scoped context has a local context, set active context to the result
Context Processing algorithm, [...] and false for propagate." A node object
inside reverts to the context before these contexts (step 7). The expected
values are the ones pyld 3.3.0 gives.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, Graph, Literal, Namespace
from rdflib.term import Node

EX = Namespace("http://example.org/")
OTHER = Namespace("http://other.org/")

CONTEXT = {
    "@vocab": str(EX),
    "@language": "en",
    "A": {"@id": str(EX.A), "@context": {"@language": "fr"}},
    "B": {"@id": str(EX.B), "@context": {"@language": "de"}},
    "C": {"@id": str(EX.C)},
    "V": {"@id": str(EX.V), "@context": {"@vocab": str(OTHER)}},
    "P": {"@id": str(EX.P), "@context": {"@propagate": True, "@language": "de"}},
    "W": {"@id": str(EX.W), "@context": {"@propagate": True, "@vocab": str(OTHER)}},
    # A type-scoped context that drops the term C.
    "N": {"@id": str(EX.N), "@context": {"C": None}},
}


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        pytest.param(["C", "B"], (EX.name, Literal("x", lang="de")), id="after-a-term"),
        pytest.param(
            [str(EX.D), "B"], (EX.name, Literal("x", lang="de")), id="after-an-iri"
        ),
        pytest.param(["A", "B"], (EX.name, Literal("x", lang="de")), id="two"),
        pytest.param(["B", "A"], (EX.name, Literal("x", lang="de")), id="two-reversed"),
        pytest.param(["V", "A"], (OTHER.name, Literal("x", lang="fr")), id="combined"),
    ],
)
def test_every_type_scoped_context_applies(
    types: list[str], expected: tuple[Node, Node]
) -> None:
    doc = {"@context": CONTEXT, "@id": str(EX.s), "@type": types, "name": "x"}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert {(p, o) for p, o in g.predicate_objects(EX.s) if p != RDF.type} == {expected}


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        pytest.param(["B"], (EX.name, Literal("x", lang="en")), id="one"),
        pytest.param(["A", "B"], (EX.name, Literal("x", lang="en")), id="two"),
        # A node object inside reverts to the context before the first type
        # context that does not propagate: after P's, before V's.
        pytest.param(["V", "P"], (EX.name, Literal("x", lang="de")), id="P-then-V"),
        # Before A's, so W's later context, which propagates, is dropped too.
        pytest.param(["W", "A"], (EX.name, Literal("x", lang="en")), id="A-then-W"),
        pytest.param(["P"], (EX.name, Literal("x", lang="de")), id="propagated"),
    ],
)
def test_a_node_object_inside_reverts(
    types: list[str], expected: tuple[Node, Node]
) -> None:
    doc = {
        "@context": CONTEXT,
        "@id": str(EX.s),
        "@type": types,
        "knows": {"@id": str(EX.o), "name": "x"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert {(p, o) for p, o in g.predicate_objects(EX.o)} == {expected}


@pytest.mark.parametrize(
    "types",
    [
        pytest.param(["C", "N"], id="term-dropped"),
        pytest.param(["C", "V", "D"], id="vocab-changed"),
        pytest.param(["V", "D"], id="vocab-changed-after-a-term"),
    ],
)
def test_types_are_read_before_their_contexts(types: list[str]) -> None:
    """The types are IRI expanded in the context before the contexts they
    select (Expansion Algorithm, step 13.4.4.4)."""
    doc = {"@context": CONTEXT, "@id": str(EX.s), "@type": types}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, RDF.type)) == {EX[t] for t in types}


@pytest.mark.parametrize(
    ("context", "body", "expected"),
    [
        pytest.param(
            {
                "@vocab": str(EX),
                "type": "@type",
                "C": {"@id": str(EX.C)},
                "N": {"@id": str(EX.N), "@context": {"type": None}},
            },
            {"type": ["N", "C"]},
            set(),
            id="alias-dropped",
        ),
        pytest.param(
            {
                "@vocab": str(EX),
                "V": {
                    "@id": str(EX.V),
                    "@context": {"@vocab": str(OTHER), "kind": "@type"},
                },
            },
            {"@type": "V", "kind": "D"},
            {EX.V, EX.D},
            id="alias-defined",
        ),
    ],
)
def test_a_type_alias_is_read_after_the_contexts(
    context: dict[str, Any], body: dict[str, Any], expected: set[Node]
) -> None:
    """A key is read in the context the types select (step 13.1); only the
    values of @type are read in the context before it (step 13.4.4.4)."""
    doc = {"@context": context, "@id": str(EX.s), **body}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, RDF.type)) == expected


def test_a_reverse_map_reverts() -> None:
    """A @reverse map is read without the type-scoped contexts (step 7)."""
    doc = {
        "@context": CONTEXT,
        "@id": str(EX.s),
        "@type": ["C", "V"],
        "@reverse": {"rel": {"@id": str(EX.o)}},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.subject_predicates(EX.s)) == {(EX.o, EX.rel)}
