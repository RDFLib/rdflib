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

from rdflib import RDF, BNode, Graph, Literal, Namespace, URIRef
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


def test_non_propagating_id_alias_in_list() -> None:
    # JSON-LD 1.1 Expansion step 7 retains the active context for node references.
    data = {
        "@context": {
            "@propagate": False,
            "i": "@id",
            "p": {"@id": "urn:p", "@container": "@list"},
        },
        "@id": "urn:s",
        "p": [{"i": "urn:o"}],
    }
    graph = Graph().parse(data=json.dumps(data), format="json-ld")
    head = graph.value(URIRef("urn:s"), URIRef("urn:p"))
    assert head is not None
    assert graph.value(head, RDF.first) == URIRef("urn:o")


def test_apply_local_context_once_per_array_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rdflib.plugins.shared.jsonld.context import Context

    calls = 0
    original = Context.subcontext

    def count(self: Context, source: Any, propagate: bool = True) -> Context:
        nonlocal calls
        calls += 1
        return original(self, source, propagate)

    monkeypatch.setattr(Context, "subcontext", count)
    child = {"@context": {"p": "urn:p"}, "p": "v"}
    data = {
        "@id": "urn:s",
        "urn:a": [child],
        "urn:b": {"@list": [child]},
        "@context": {"c": {"@id": "urn:c", "@container": "@list"}},
        "c": child,
    }
    graph = Graph().parse(data=json.dumps(data), format="json-ld")
    assert len(list(graph.subjects(URIRef("urn:p"), Literal("v")))) == 3
    assert calls == 4


@pytest.mark.parametrize("empty", [{}, []])
def test_empty_context_keeps_list_aliases(empty: Any) -> None:
    doc = {
        "@context": {"i": "@id"},
        "@id": str(NS.s),
        str(NS.p): {"@list": [{"@context": empty, "i": str(NS.o)}]},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (None, RDF.first, NS.o) in graph


@pytest.mark.parametrize("property_scoped", [False, True])
def test_non_propagating_context_on_list_nodes(property_scoped: bool) -> None:
    # Expansion steps 7–8 revert the enclosing context before applying the property's.
    aliases = {"@propagate": False, "q": str(NS.q)}
    term: dict[str, Any] = {"@id": str(NS.p), "@container": "@list"}
    context: dict[str, Any] = {"p": term}
    if property_scoped:
        term["@context"] = aliases
    else:
        context.update(aliases)
    doc = {"@context": context, "@id": str(NS.s), "p": [{"@id": str(NS.o), "q": "v"}]}
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (None, RDF.first, NS.o) in graph
    assert ((NS.o, NS.q, Literal("v")) in graph) is property_scoped


def test_property_scope_precedes_local_context_on_a_member() -> None:
    doc = {
        "@context": {
            "p": {
                "@id": str(NS.p),
                "@container": "@list",
                "@context": {
                    "@propagate": False,
                    "i": "@id",
                    "s": "@set",
                    "v": "@value",
                },
            },
        },
        "@id": str(NS.s),
        "p": [{"s": None}, {"v": None}, {"@context": {}, "i": str(NS.o)}],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    assert head is not None
    assert list(graph.items(head)) == [NS.o]


@pytest.mark.parametrize("extra", [{"@context": {"l": str(NS.l)}}, {"@type": "T"}])
def test_list_member_scope_survives_local_and_type_contexts(
    extra: dict[str, Any],
) -> None:
    # JSON-LD 1.1 Expansion steps 7–11 and Context Processing steps 1–3.
    doc = {
        "@context": {
            "p": {
                "@id": str(NS.p),
                "@container": "@list",
                "@context": {"@propagate": False, "q": str(NS.q)},
            },
            "T": {"@id": str(NS.T), "@context": {"t": str(NS.t)}},
        },
        "@id": str(NS.s),
        "p": [
            {
                "@id": str(NS.o),
                "q": "v",
                "t": "w",
                str(NS.r): {"@id": str(NS.a), "q": "x"},
                **extra,
            }
        ],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (NS.o, NS.q, Literal("v")) in graph
    assert (NS.o, NS.r, NS.a) in graph
    assert (NS.a, NS.q, None) not in graph
    assert ((NS.o, NS.t, Literal("w")) in graph) is ("@type" in extra)


def test_revert_context_before_type_lookup() -> None:
    doc = {
        "@context": {
            "@propagate": False,
            "p": {"@id": str(NS.p), "@container": "@list"},
            "T": {"@id": str(NS.T), "@context": {"t": str(NS.t)}},
        },
        "@id": str(NS.s),
        "p": [{"@id": str(NS.o), "@type": "T", "t": "v"}],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (None, RDF.first, NS.o) in graph
    assert (NS.o, NS.t, None) not in graph


def test_nested_lists_visit_members_linearly(monkeypatch: pytest.MonkeyPatch) -> None:
    from rdflib.plugins.parsers.jsonld import Parser

    visits = 0
    original = Parser._expands_to_null

    def count(*args: Any) -> bool:
        nonlocal visits
        visits += 1
        return original(*args)

    monkeypatch.setattr(Parser, "_expands_to_null", staticmethod(count))
    depth = 12
    doc: dict[str, Any] = {"@id": str(NS.o)}
    for _ in range(depth):
        doc = {"p": doc}
    doc["@context"] = {"p": {"@id": str(NS.p), "@container": "@list"}}
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert len(graph) == 3 * depth
    assert visits <= 2 * depth


def test_list_property_scope_applies_after_reverting_outer_scope() -> None:
    doc = {
        "@context": {
            "@propagate": False,
            "p": {
                "@id": str(NS.p),
                "@container": "@list",
                "@context": {"q": str(NS.q)},
            },
            "x": str(NS.x),
        },
        "@id": str(NS.s),
        "p": [
            {"@id": str(NS.o), "q": "v", "x": "hidden"},
            {"@id": str(NS.a), "q": "w"},
        ],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (NS.o, NS.q, Literal("v")) in graph
    assert (NS.a, NS.q, Literal("w")) in graph
    assert (NS.o, NS.x, None) not in graph


@pytest.mark.parametrize("container", ["@index", "@id"])
@pytest.mark.parametrize("key", ["@list", "L"])
def test_map_entries_keep_type_scope_for_lists(container: str, key: str) -> None:
    # JSON-LD 1.1 Expansion steps 7 and 13.8.3.5 set from map for entries,
    # but an ordinary child still reverts to the previous context.
    doc = {
        "@context": {
            "T": {
                "@id": str(NS.T),
                "@context": {
                    "@language": "fr",
                    "L": "@list",
                    "p": {"@id": str(NS.p), "@container": container},
                },
            },
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": {"@none": {key: ["a", "b"]}},
        str(NS.q): {"@list": ["c"]},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    other = graph.value(NS.s, NS.q)
    assert head is not None and other is not None
    assert list(graph.items(head)) == [Literal("a", lang="fr"), Literal("b", lang="fr")]
    assert list(graph.items(other)) == [Literal("c")]


@pytest.mark.parametrize("wrapper", ["@list", "@set"])
@pytest.mark.parametrize("outer_type", [None, str(NS.datatype)])
def test_wrapper_uses_active_property_after_context_reversion(
    wrapper: str, outer_type: str | None
) -> None:
    # Expansion 5.2.2 and 13.4 use the wrapper's active context for recursion.
    context: dict[str, Any] = {
        "T": {
            "@id": str(NS.T),
            "@context": {
                "p": {"@id": str(NS.p), "@container": "@list", "@type": "@id"}
            },
        },
    }
    if outer_type:
        context["p"] = {"@id": str(NS.q), "@type": outer_type}
    doc = {
        "@context": context,
        "@id": str(NS.s),
        "@type": "T",
        "p": {wrapper: ["urn:x", ["urn:y"]]},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    assert head is not None
    assert list(graph.items(head)) == [
        Literal("urn:x", datatype=outer_type),
        Literal("urn:y", datatype=outer_type),
    ]


def test_set_member_uses_local_coercion_only_inside_set() -> None:
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@type": "@id"}},
        "@id": str(NS.s),
        "p": [{"@context": {"p": str(NS.q)}, "@set": ["urn:x"]}, "urn:y"],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(graph.objects(NS.s, NS.p)) == {Literal("urn:x"), URIRef("urn:y")}


@pytest.mark.parametrize(
    "scope", [None, {"p": str(NS.q)}, {"p": {"@id": str(NS.q), "@type": "@id"}}]
)
def test_implicit_arrays_keep_container_before_applying_member_scope(
    scope: Any,
) -> None:
    # Expansion 5.2.2 uses the original container for each recursive array.
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@container": "@list", "@context": scope}},
        "@id": str(NS.s),
        "p": [["urn:a"], ["urn:b"]],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    assert head is not None
    members = list(graph.items(head))
    assert len(members) == 2
    value = URIRef if scope and isinstance(scope["p"], dict) else Literal
    assert [list(graph.items(item)) for item in members] == [
        [value("urn:a")],
        [value("urn:b")],
    ]


@pytest.mark.parametrize("wrapper", ["@list", "@set"])
def test_explicit_wrapper_rechecks_container_and_coercion(wrapper: str) -> None:
    doc = {
        "@context": {
            "p": {
                "@id": str(NS.p),
                "@container": "@list",
                "@type": "@id",
                "@context": None,
            }
        },
        "@id": str(NS.s),
        "p": {wrapper: [["urn:a"], ["urn:b"]]},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    assert head is not None
    assert list(graph.items(head)) == [Literal("urn:a"), Literal("urn:b")]


def test_scalar_set_under_type_scoped_list() -> None:
    doc = {
        "@context": {
            "T": {
                "@id": str(NS.T),
                "@context": {
                    "p": {"@id": str(NS.p), "@container": "@list", "@type": "@id"}
                },
            }
        },
        "@id": str(NS.s),
        "@type": "T",
        "p": {"@set": "urn:x"},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (None, RDF.first, Literal("urn:x")) in graph


@pytest.mark.parametrize("inner_vocab", [True, False])
def test_scoped_coercion_applies_before_dropping_list_keywords(
    inner_vocab: bool,
) -> None:
    inner = {"@id": str(NS.q), "@type": "@vocab"} if inner_vocab else str(NS.q)
    doc = {
        "@context": {
            "p": {
                "@id": str(NS.p),
                "@type": "@id" if inner_vocab else "@vocab",
                "@container": "@list",
                "@context": {"p": inner},
            }
        },
        "@id": str(NS.s),
        "p": ["@type", "urn:x"],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    head = graph.value(NS.s, NS.p)
    assert head is not None
    expected = (
        [URIRef("urn:x")] if inner_vocab else [Literal("@type"), Literal("urn:x")]
    )
    assert list(graph.items(head)) == expected
    assert len(graph) == 1 + 2 * len(expected)


@pytest.mark.parametrize("keyword", ["@list", "@set"])
@pytest.mark.parametrize("array", [True, False])
@pytest.mark.parametrize(
    "kind", ["language", "property", "non-propagating", "child-local"]
)
def test_wrapper_reenters_the_active_property_context(
    keyword: str, array: bool, kind: str
) -> None:
    # Expansion 13.4 recurses with the active property, repeating steps 3–9.
    scope: dict[str, Any] = {"q": str(NS.q), "@language": "fr"}
    child: Any = {"@id": str(NS.o), "q": "value"}
    if kind == "non-propagating":
        scope["@propagate"] = False
    elif kind == "language":
        child = "hello"
    elif kind == "child-local":
        child["@context"] = {"q": str(NS.child)}
    wrapper = {"alias": [child] if array else child}
    if kind != "non-propagating":
        wrapper["@context"] = {"q": str(NS.wrong), "@language": "en"}
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@context": scope}, "alias": keyword},
        "@id": str(NS.s),
        "p": wrapper,
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    obj = graph.value(NS.s, NS.p)
    assert obj is not None
    if keyword == "@list":
        obj = graph.value(obj, RDF.first)
    if kind == "language":
        assert obj == Literal("hello", lang="fr")
    else:
        assert obj == NS.o
        pred = NS.child if kind == "child-local" else NS.q
        assert set(graph.predicate_objects(NS.o)) == {
            (pred, Literal("value", lang="fr"))
        }


def test_array_shares_property_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    from rdflib.plugins.shared.jsonld.context import Context

    original = Context.get_context_for_term
    scopes = []

    def count(self: Context, term: Any) -> Context:
        result = original(self, term)
        if result is not self:
            scopes.append(term.name)
        return result

    monkeypatch.setattr(Context, "get_context_for_term", count)
    doc = {
        "@context": {
            "p": {"@id": str(NS.p), "@container": "@list", "@context": {"q": str(NS.q)}}
        },
        "@id": str(NS.s),
        "p": ["v", [{"@id": str(NS.o), "q": "v"}], [[{"@id": str(NS.a), "q": "w"}]]],
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (NS.o, NS.q, Literal("v")) in graph
    assert (NS.a, NS.q, Literal("w")) in graph
    assert scopes == ["p"]


@pytest.mark.parametrize("value", ["@type", {"@set": "@type"}, ["@type"]])
def test_vocab_keyword_leaves_empty_list(value: Any) -> None:
    # Expansion 13.11 wraps the property before node map generation drops
    # the keyword. This differs from a null value dropped during expansion.
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@container": "@list", "@type": "@vocab"}},
        "@id": str(NS.s),
        "p": value,
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(graph) == {(NS.s, NS.p, RDF.nil)}


@pytest.mark.parametrize("explicit_list", [False, True])
def test_local_contexts_released_between_members(
    explicit_list: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc
    from weakref import WeakSet

    from rdflib.plugins.shared.jsonld.context import Context

    live: WeakSet[Context] = WeakSet()
    original = Context.subcontext

    def track(self: Context, source: Any, propagate: bool = True) -> Context:
        context = original(self, source, propagate)
        if source == {"b": str(NS.b)}:
            live.add(context)
            if len(live) > 5:
                gc.collect()
                assert len(live) <= 5
        return context

    monkeypatch.setattr(Context, "subcontext", track)
    members = [{"@context": {"b": str(NS.b)}, "@id": str(NS.o), "b": "hello"}] * 20
    doc = {
        "@id": str(NS.s),
        str(NS.p): {"@list": members} if explicit_list else members,
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert (NS.o, NS.b, Literal("hello")) in graph
    assert len(graph) == (42 if explicit_list else 2)


def test_nested_arrays_flatten_without_recursion() -> None:
    from rdflib.plugins.parsers.jsonld import to_rdf

    value: Any = 1
    for _ in range(600):
        value = [value]
    graph = Graph()
    to_rdf({"@id": str(NS.s), str(NS.p): value}, graph)
    assert set(graph) == {(NS.s, NS.p, Literal(1))}


@pytest.mark.parametrize("outer", ["type-scoped", "property-scoped"])
def test_null_in_a_local_context_array_drops_the_previous_context(outer: str) -> None:
    # Context Processing step 5.1.2: null starts afresh, so step 7 of the
    # nested node has no previous context that could bring p back.
    entry = {"@context": [None, {"q": str(NS.q)}], "q": {"@id": str(NS.o), "p": "x"}}
    doc: dict[str, Any] = {"@id": str(NS.s)}
    if outer == "type-scoped":
        index_map = {"m": {"@id": str(NS.r), "@container": "@index"}}
        doc["@context"] = {
            "p": str(NS.p),
            "T": {"@id": str(NS.T), "@context": index_map},
        }
        doc.update({"@type": "T", "m": {"i": entry}})
    else:
        doc["@context"] = {
            "p": str(NS.p),
            "r": {"@id": str(NS.r), "@context": {"@propagate": False}},
        }
        doc["r"] = entry
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    value = graph.value(NS.s, NS.r)
    assert value is not None
    assert (value, NS.q, NS.o) in graph
    assert (NS.o, None, None) not in graph


@pytest.mark.parametrize("key", ["@type", "type"])
@pytest.mark.parametrize("value", ["T", ["T"]])
def test_type_in_a_set_object_is_an_iri(key: str, value: Any) -> None:
    # The specification rejects a set object here; RDFLib reads its items as types.
    doc = {
        "@context": {"@vocab": str(NS), "type": "@type"},
        "@id": str(NS.s),
        key: {"@set": value},
    }
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(graph) == {(NS.s, RDF.type, NS.T)}
