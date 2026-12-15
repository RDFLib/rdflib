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

from rdflib import RDF, Graph, Literal, Namespace, URIRef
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


@pytest.mark.parametrize(
    ("alias", "body", "expected"),
    [
        pytest.param(
            {"@id": "@type"},
            {"@type": ["C", "V"], "kind": "D"},
            {(RDF.type, EX.C), (RDF.type, EX.V), (RDF.type, EX.D)},
            id="expanded-alias-two-types",
        ),
        pytest.param(
            {"@id": "@type"},
            {"@type": "V", "kind": "D"},
            {(RDF.type, EX.V), (RDF.type, EX.D)},
            id="expanded-alias-one-type",
        ),
        pytest.param(
            {"@id": "@type", "@container": "@set"},
            {"kind": "V", "name": "x"},
            {(RDF.type, EX.V), (OTHER.name, Literal("x", lang="en"))},
            id="expanded-alias-selects-a-context",
        ),
        # Not an alias: a property whose IRI is rdf:type, read in the context
        # the types select (Value Expansion, step 2).
        pytest.param(
            {"@id": str(RDF.type), "@type": "@vocab"},
            {"@type": ["C", "V"], "kind": "D"},
            {(RDF.type, EX.C), (RDF.type, EX.V), (RDF.type, OTHER.D)},
            id="rdf-type-property",
        ),
    ],
)
def test_an_expanded_type_alias(
    alias: dict[str, Any], body: dict[str, Any], expected: set[tuple[Node, Node]]
) -> None:
    """A term defined as {"@id": "@type"} is an alias of @type, as "@type" is
    (Create Term Definition, step 8, makes a string the @id of a map): its
    values are read in the context before the type-scoped contexts (step
    13.4.4.4), and select them (step 11)."""
    doc = {
        "@context": {**CONTEXT, "kind": alias},
        "@id": str(EX.s),
        **body,
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.predicate_objects(EX.s)) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param({"@type": "B", "n": {"name": "x"}}, "de", id="typed-node"),
        # A nested @type adds a type, but its scoped context does not apply:
        # pyld 3.3.0 applies it and gives "x"@de for both.
        pytest.param(
            {"@type": "A", "n": {"@type": "B", "name": "x"}}, "fr", id="nested-type"
        ),
        pytest.param({"n": {"@type": "B", "name": "x"}}, "en", id="untyped-node"),
    ],
)
def test_nested_properties_keep_the_type_scoped_contexts(
    body: dict[str, Any], expected: str
) -> None:
    """The values of a nesting key are read in the context of the node (step
    14.2.2 repeats only steps 13 and 14)."""
    doc = {"@context": {**CONTEXT, "n": "@nest"}, "@id": str(EX.s), **body}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert g.value(EX.s, EX.name) == Literal("x", lang=expected)


def test_a_top_level_context_that_does_not_propagate() -> None:
    """The document's context with "@propagate": false applies to the
    top-level node, and a node object inside reverts to the active context
    before it (Context Processing Algorithm, section 4.1.2, step 3), where
    "n" is not a term. main raised AttributeError."""
    doc = {
        "@context": {
            "@vocab": str(EX),
            "@propagate": False,
            "@language": "de",
        },
        "@id": str(EX.s),
        "n": "a",
        "r": {"@id": str(EX.o), "n": "b"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g) == {
        (EX.s, EX.n, Literal("a", lang="de")),
        (EX.s, EX.r, EX.o),
    }


def test_a_top_level_context_that_does_not_propagate_keeps_the_given_context() -> None:
    """The previous context of the document's own context is the context
    given to the parser, which the node objects inside revert to."""
    doc = {
        "@context": {"@propagate": False, "@language": "de"},
        "@id": str(EX.s),
        "n": "a",
        "r": {"@id": str(EX.o), "n": "b"},
    }

    g = Graph().parse(
        data=json.dumps(doc), format="json-ld", context={"@vocab": str(EX)}
    )

    assert set(g) == {
        (EX.s, EX.n, Literal("a", lang="de")),
        (EX.s, EX.r, EX.o),
        (EX.o, EX.n, Literal("b")),
    }


@pytest.mark.parametrize(
    ("context", "value", "expected"),
    [
        pytest.param(
            CONTEXT, {"@list": ["x"]}, [Literal("x", lang="en")], id="list-object"
        ),
        pytest.param(
            CONTEXT,
            {"@list": [{"@list": ["x"]}]},
            [[Literal("x", lang="en")]],
            id="list-object-in-a-list-object",
        ),
        # The list that an @list term makes of its value is not a list object
        # in the document, so it keeps the type-scoped contexts (steps 5.2.2
        # and 13.11).
        pytest.param(
            {**CONTEXT, "p": {"@container": "@list"}},
            ["x"],
            [Literal("x", lang="de")],
            id="list-term-array",
        ),
        pytest.param(
            {**CONTEXT, "p": {"@container": "@list"}},
            "x",
            [Literal("x", lang="de")],
            id="list-term-string",
        ),
        pytest.param(
            {**CONTEXT, "p": {"@container": "@list"}},
            [["x"]],
            [[Literal("x", lang="de")]],
            id="list-term-array-in-an-array",
        ),
        pytest.param(
            {**CONTEXT, "p": {"@container": "@list"}},
            [{"@list": ["x"]}, "y"],
            [[Literal("x", lang="en")], Literal("y", lang="de")],
            id="list-object-in-a-list-term-array",
        ),
    ],
)
def test_a_list_object_inside_reverts(
    context: dict[str, Any], value: Any, expected: list[Any]
) -> None:
    """A list object is read without the type-scoped contexts (step 7)."""
    doc = {"@context": context, "@id": str(EX.s), "@type": "B", "p": value}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    def members(head: Any) -> list[Any]:
        return [
            members(item) if (item, RDF.first, None) in g else item
            for item in g.items(head)
        ]

    assert members(g.value(EX.s, EX.p)) == expected


BASE_CONTEXT = {
    "id": "@id",
    "T": {"@id": str(EX.T), "@context": {"@base": "http://other.org/dir/"}},
}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param({"@id": "rel2"}, OTHER["dir/rel2"], id="reference"),
        pytest.param({"id": "rel2"}, OTHER["dir/rel2"], id="reference-alias"),
        # A node object with another entry reverts.
        pytest.param({"@id": "rel2", str(EX.q): "y"}, EX.rel2, id="node-object"),
        # A list object reverts, so the reference in it is read without T's.
        pytest.param({"@list": [{"@id": "rel2"}]}, EX.rel2, id="reference-in-a-list"),
    ],
)
def test_a_node_reference_keeps_the_type_scoped_contexts(
    value: Any, expected: Node
) -> None:
    """A map whose only entry expands to @id is not reverted (step 7), so a
    type-scoped @base applies to it."""
    doc = {"@context": BASE_CONTEXT, "@id": "rel", "@type": "T", str(EX.p): value}

    g = Graph().parse(data=json.dumps(doc), format="json-ld", base=str(EX))

    obj = g.value(OTHER["dir/rel"], EX.p)
    assert (g.value(obj, RDF.first) if (obj, RDF.first, None) in g else obj) == (
        expected
    )


def test_an_embedded_context_that_does_not_propagate() -> None:
    """An embedded context with "@propagate": false applies to its own node,
    its type terms and its @type values (steps 9 to 11), and a node object
    inside reverts to the context before it."""
    doc = {
        "@context": {"@vocab": str(EX)},
        "@id": str(EX.s),
        "p": {
            "@context": {
                "@propagate": False,
                "@vocab": str(OTHER),
                "U": {"@id": str(EX.U), "@context": {"@language": "de"}},
            },
            "@id": str(EX.o),
            "@type": ["U", "D"],
            "name": "x",
            "knows": {"@id": str(EX.o2), "name": "y"},
        },
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.predicate_objects(EX.o)) == {
        (RDF.type, EX.U),
        (RDF.type, OTHER.D),
        (OTHER.name, Literal("x", lang="de")),
        (OTHER.knows, EX.o2),
    }
    assert set(g.predicate_objects(EX.o2)) == {(EX.name, Literal("y"))}


INDEX_CONTEXT = {**CONTEXT, "im": {"@container": "@index"}}


def test_a_list_object_in_an_index_map_keeps_the_type_scoped_contexts() -> None:
    """A value of an @index map is expanded with true for from map (step
    13.8.3.6), so step 7 does not revert it."""
    doc = {
        "@context": INDEX_CONTEXT,
        "@id": str(EX.s),
        "@type": "B",
        "im": {"k": {"@list": ["x"]}},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    head = g.value(EX.s, EX.im)
    assert head is not None
    assert list(g.items(head)) == [Literal("x", lang="de")]


def test_a_node_object_in_an_index_map_keeps_the_type_scoped_contexts() -> None:
    """As a list object, but a node object inside it reverts (step 7)."""
    doc = {
        "@context": INDEX_CONTEXT,
        "@id": str(EX.s),
        "@type": "B",
        "im": {
            "k": {
                "@id": str(EX.o),
                "name": "x",
                "knows": {"@id": str(EX.o2), "name": "y"},
            }
        },
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert g.value(EX.o, EX.name) == Literal("x", lang="de")
    assert g.value(EX.o2, EX.name) == Literal("y", lang="en")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            {"@type": "C", "r": {"@id": str(EX.o), str(EX.n): "b"}},
            {(EX.o, EX.n, Literal("b"))},
            id="typed-node-object",
        ),
        pytest.param(
            {"l": {"@list": ["b"]}}, {(None, RDF.first, Literal("b"))}, id="list"
        ),
    ],
)
def test_a_top_level_context_that_does_not_propagate_reverts(
    body: dict[str, Any], expected: set[tuple[Node | None, Node, Node]]
) -> None:
    """A node object, also in a typed node, and a list object inside the
    top-level node revert to the initial context."""
    doc = {
        "@context": {
            "@vocab": str(EX),
            "@propagate": False,
            "@language": "de",
            "C": {"@id": str(EX.C), "@context": {"x": str(EX.x)}},
        },
        "@id": str(EX.s),
        **body,
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    for s, p, o in expected:
        assert set(g.objects(s, p)) == {o}


def test_a_set_object_inside_reverts() -> None:
    """A set object is a map, so its values are read without the type-scoped
    contexts (step 7), but the values of a @set term are not."""
    context = {
        "@vocab": str(EX),
        "s": {"@id": str(EX.s), "@container": "@set"},
        "T": {
            "@id": str(EX.T),
            "@context": {"@language": "fr", "@base": "http://typed.org/"},
        },
    }
    values: list[Any] = ["a", {"@id": "r"}]
    for body, base, lang in (
        ({"set": {"@set": values}}, "http://doc.org/", None),
        ({"s": values}, "http://typed.org/", "fr"),
    ):
        doc = {"@context": context, "@id": "http://doc.org/n", "@type": "T", **body}
        g = Graph().parse(
            data=json.dumps(doc), format="json-ld", base="http://doc.org/"
        )
        subject = URIRef("http://doc.org/n")
        assert set(g.objects(subject, EX[next(iter(body))])) == {
            Literal("a", lang=lang),
            URIRef(base + "r"),
        }
