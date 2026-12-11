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


@pytest.mark.parametrize(
    ("extra_context", "body", "expected"),
    [
        pytest.param(
            {"kind": "@type"},
            {"kind": "A", "@type": "B"},
            {
                (OTHER.a, Literal("1", lang="fr")),
                (OTHER.b, Literal("2", lang="fr")),
            },
            id="at-type-before-alias-key-order",
        ),
        pytest.param(
            {"kind": "@type"},
            {"kind": "B", "@type": "A"},
            {
                (OTHER.a, Literal("1", lang="de")),
                (OTHER.b, Literal("2", lang="de")),
            },
            id="alias-after-at-type-key-order",
        ),
        pytest.param(
            {"a_type": "@type", "z_type": "@type"},
            {"z_type": "A", "a_type": "B"},
            {
                (OTHER.a, Literal("1", lang="fr")),
                (OTHER.b, Literal("2", lang="fr")),
            },
            id="two-aliases-key-order",
        ),
        pytest.param(
            {"kind": "@type"},
            {"kind": None, "@type": "B"},
            {
                (EX.a, Literal("1", lang="de")),
                (OTHER.b, Literal("2", lang="de")),
            },
            id="null-alias-does-not-hide-at-type",
        ),
    ],
)
def test_type_scoped_contexts_from_multiple_type_keys(
    extra_context: dict[str, Any],
    body: dict[str, Any],
    expected: set[tuple[Node, Node]],
) -> None:
    context = {
        "@vocab": str(EX),
        "@language": "en",
        "A": {"@id": str(EX.A), "@context": {"@language": "fr", "a": str(OTHER.a)}},
        "B": {"@id": str(EX.B), "@context": {"@language": "de", "b": str(OTHER.b)}},
        **extra_context,
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        **body,
        "a": "1",
        "b": "2",
        "knows": {"@id": str(EX.o), "a": "3"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert {
        (p, o) for p, o in g.predicate_objects(EX.s) if p not in (RDF.type, EX.knows)
    } == expected
    assert set(g.predicate_objects(EX.o)) == {(EX.a, Literal("3", lang="en"))}


def test_list_object_alias_redefined_in_type_scope() -> None:
    context = {
        "@vocab": str(EX),
        "items": "@list",
        "T": {
            "@id": str(EX.T),
            "@context": {"items": str(OTHER.items), "@language": "de"},
        },
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": "T",
        "p": {"items": ["a", "b"]},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    head = g.value(EX.s, EX.p)
    assert head is not None
    assert list(g.items(head)) == [Literal("a"), Literal("b")]
    assert URIRef("@list") not in set(g.predicates())


def test_list_object_alias_introduced_in_type_scope_reverts() -> None:
    context = {
        "@vocab": str(EX),
        "items": str(EX.items),
        "im": {"@container": "@index"},
        "T": {"@id": str(EX.T), "@context": {"items": "@list"}},
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": "T",
        "p": {"items": ["a"]},
        "im": {"k": {"items": ["b"]}},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    node = g.value(EX.s, EX.p)
    assert node is not None
    assert set(g.predicate_objects(node)) == {(EX.items, Literal("a"))}

    head = g.value(EX.s, EX.im)
    assert head is not None
    assert list(g.items(head)) == [Literal("b")]


@pytest.mark.parametrize(
    ("type_alias", "value_obj", "expected"),
    [
        pytest.param("@id", {"k": str(EX.o)}, EX.o, id="id-reference"),
        pytest.param(
            "@value",
            {"k": "hello", "@language": "fr"},
            Literal("hello", lang="fr"),
            id="value-object",
        ),
    ],
)
@pytest.mark.parametrize("outer_keyword", ["@list", "@set"])
def test_type_scoped_id_or_value_alias_is_not_reverted_to_outer_keyword(
    outer_keyword: str,
    type_alias: str,
    value_obj: dict[str, Any],
    expected: Node,
) -> None:
    context = {
        "@vocab": str(EX),
        "k": outer_keyword,
        "T": {"@id": str(EX.T), "@context": {"k": type_alias}},
    }
    doc = {"@context": context, "@id": str(EX.s), "@type": "T", "p": value_obj}

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, EX.p)) == {expected}


def test_property_scoped_id_alias_reverts_type_scoped_base() -> None:
    context = {
        "@vocab": str(EX),
        "T": {"@id": str(EX.T), "@context": {"@base": str(OTHER)}},
        "p": {"@id": str(EX.p), "@context": {"i": "@id"}},
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": "T",
        "p": {"i": "rel"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld", base=str(EX))

    assert set(g.objects(EX.s, EX.p)) == {EX.rel}


def test_set_object_alias_uses_reverted_context() -> None:
    outer_set = {
        "@vocab": str(EX),
        "bag": "@set",
        "T": {
            "@id": str(EX.T),
            "@context": {"bag": str(OTHER.bag), "@language": "de"},
        },
    }
    doc1 = {
        "@context": outer_set,
        "@id": str(EX.s),
        "@type": "T",
        "p": {"bag": ["a", "b"]},
    }
    g1 = Graph().parse(data=json.dumps(doc1), format="json-ld")
    assert set(g1.objects(EX.s, EX.p)) == {Literal("a"), Literal("b")}

    type_set = {
        "@vocab": str(EX),
        "bag": str(EX.bag),
        "T": {"@id": str(EX.T), "@context": {"bag": "@set"}},
    }
    doc2 = {"@context": type_set, "@id": str(EX.s), "@type": "T", "p": {"bag": ["a"]}}
    g2 = Graph().parse(data=json.dumps(doc2), format="json-ld")
    node = g2.value(EX.s, EX.p)
    assert node is not None
    assert set(g2.predicate_objects(node)) == {(EX.bag, Literal("a"))}


def test_reverted_value_object_aliases_produce_literals() -> None:
    context = {
        "@vocab": str(EX),
        "v": "@value",
        "l": "@language",
        "t": "@type",
        "j": "@json",
        "dt": str(EX.dt),
        "C": str(EX.C),
        "T": {
            "@id": str(EX.T),
            "@context": {
                "v": str(EX.v),
                "l": str(EX.l),
                "t": str(EX.t),
                "j": str(EX.j),
                "dt": str(OTHER.dt),
            },
        },
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": ["C", "T"],
        "p": {"v": "hello"},
        "p_lang": {"v": "bonjour", "l": "fr"},
        "p_type": {"v": "42", "t": "dt"},
        "p_json": {"v": {"a": 1}, "t": "j"},
        "@graph": {"v": "ignored"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, EX.p)) == {Literal("hello")}
    assert set(g.objects(EX.s, EX.p_lang)) == {Literal("bonjour", lang="fr")}
    assert set(g.objects(EX.s, EX.p_type)) == {Literal("42", datatype=EX.dt)}
    assert set(g.objects(EX.s, EX.p_json)) == {Literal('{"a":1}', datatype=RDF.JSON)}
    assert URIRef("@value") not in set(g.predicates())


def test_property_scoped_value_alias_reverts_type_scoped_datatype() -> None:
    context = {
        "@vocab": str(EX),
        "T": {"@id": str(EX.T), "@context": {"dt": str(OTHER.dt)}},
        "p": {"@id": str(EX.p), "@context": {"v": "@value"}},
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": "T",
        "p": [
            {"v": "hello", "@type": "dt"},
            {"@value": "world", "@type": "dt"},
        ],
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, EX.p)) == {
        Literal("hello", datatype=EX.dt),
        Literal("world", datatype=OTHER.dt),
    }


def test_property_scoped_id_alias_in_list_container_reverts_type_scoped_base() -> None:
    context = {
        "@vocab": str(EX),
        "T": {"@id": str(EX.T), "@context": {"@base": str(OTHER)}},
        "seq": {
            "@id": str(EX.seq),
            "@container": "@list",
            "@context": {"i": "@id"},
        },
    }
    doc = {
        "@context": context,
        "@id": "urn:s",
        "@type": "T",
        "seq": [{"i": "rel"}, {"@id": "rel"}],
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld", base=str(EX))

    head = g.value(URIRef("urn:s"), EX.seq)
    assert head is not None
    assert list(g.items(head)) == [EX.rel, OTHER.rel]


def test_empty_type_scoped_context_sets_previous_context_for_later_propagating_type() -> (
    None
):
    context = {
        "@vocab": str(EX),
        "@language": "en",
        "A": {"@id": str(EX.A), "@context": {}},
        "B": {
            "@id": str(EX.B),
            "@context": {"@propagate": True, "@language": "de"},
        },
    }
    doc = {
        "@context": context,
        "@id": str(EX.s),
        "@type": ["A", "B"],
        "name": "parent",
        "child": {"@id": str(EX.o), "name": "child"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.objects(EX.s, EX.name)) == {Literal("parent", lang="de")}
    assert set(g.objects(EX.o, EX.name)) == {Literal("child", lang="en")}
