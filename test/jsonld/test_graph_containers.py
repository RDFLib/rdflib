"""
A JSON-LD 1.1 term with ``"@container": "@graph"`` makes each of its values a
graph object (JSON-LD 1.1 Processing Algorithms and API, expansion step
13.12): the nodes of each value go into a new blank-node named graph, and the
property points at that graph.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Dataset, Literal, Namespace, URIRef
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID as DEFAULT

EX = Namespace("http://example.org/")

CONTEXT = {
    "@version": 1.1,
    # A vocabulary turns a misread keyword such as @value into a property.
    "@vocab": "http://example.org/vocab/",
    "ex": "http://example.org/",
    "json": "@json",
    "name": "ex:name",
    "graphs": {"@id": "ex:graphs", "@container": "@graph"},
    "graphSet": {"@id": "ex:graphs", "@container": ["@graph", "@set"]},
    "graphRefs": {"@id": "ex:graphs", "@container": "@graph", "@type": "@id"},
}

ALICE = {"@id": "ex:alice", "name": "Alice"}
BOB = {"@id": "ex:bob", "name": "Bob"}
ALICE_TRIPLE = (EX.alice, EX.name, Literal("Alice"))
BOB_TRIPLE = (EX.bob, EX.name, Literal("Bob"))


def _parse_jsonld(term: str, value: Any) -> Dataset:
    ds = Dataset()
    data = {"@context": CONTEXT, "@id": "ex:team", term: value}
    ds.parse(data=json.dumps(data), format="json-ld")
    return ds


def _graph_contents(ds: Dataset) -> list[list[tuple]]:
    """The triples of each graph ex:team points at, after checking that the
    default graph holds only those links and no other graph holds data."""
    names = list(ds.default_graph.objects(EX.team, EX.graphs))
    assert all(isinstance(name, BNode) for name in names)
    assert set(ds.quads()) == {
        (EX.team, EX.graphs, name, DEFAULT) for name in names
    } | {(*triple, name) for name in names for triple in ds.graph(name)}
    return sorted(sorted(ds.graph(name)) for name in names)


@pytest.mark.parametrize(
    ["term", "value", "expected"],
    [
        pytest.param("graphs", ALICE, [[ALICE_TRIPLE]], id="node"),
        pytest.param("graphs", [ALICE], [[ALICE_TRIPLE]], id="array-of-one"),
        pytest.param(
            "graphs", [ALICE, BOB], [[ALICE_TRIPLE], [BOB_TRIPLE]], id="array"
        ),
        pytest.param(
            "graphSet", [ALICE, BOB], [[ALICE_TRIPLE], [BOB_TRIPLE]], id="set-array"
        ),
        pytest.param(
            "graphs", [None, ALICE, None], [[ALICE_TRIPLE]], id="array-with-nulls"
        ),
        pytest.param("graphs", ["a", "b"], [[], []], id="strings"),
        pytest.param("graphRefs", "ex:alice", [[]], id="node-reference"),
        pytest.param("graphs", {"@value": None}, [], id="null-value"),
        pytest.param(
            "graphs", [{"@value": None}, ALICE], [[ALICE_TRIPLE]], id="array-null-value"
        ),
        pytest.param("graphs", {"@language": "en"}, [], id="only-language"),
        pytest.param(
            "graphs",
            [{"@context": {}, "@language": "en"}],
            [],
            id="only-language-and-context",
        ),
        pytest.param("graphs", [{"@value": 0}], [[]], id="zero-value"),
        pytest.param("graphs", [{"@value": False}], [[]], id="false-value"),
        pytest.param("graphs", [{"@value": ""}], [[]], id="empty-string-value"),
        pytest.param(
            "graphs", {"@value": None, "@type": "json"}, [[]], id="json-alias-null"
        ),
        pytest.param("graphs", [], [], id="empty-array"),
        pytest.param("graphs", None, [], id="null"),
    ],
)
def test_each_value_is_a_named_graph(
    term: str, value: Any, expected: list[list[tuple]]
) -> None:
    assert _graph_contents(_parse_jsonld(term, value)) == expected


def test_a_named_graph_object_is_wrapped_too() -> None:
    """A value that is already a graph object with an @id still gets its own
    blank-node graph around it (note to expansion step 13.12)."""
    ds = _parse_jsonld("graphs", [{"@id": "ex:g", "@graph": ALICE}])
    (name,) = ds.default_graph.objects(EX.team, EX.graphs)
    assert isinstance(name, BNode)
    assert set(ds.quads()) == {
        (EX.team, EX.graphs, name, DEFAULT),
        (*ALICE_TRIPLE, EX.g),
    }


@pytest.mark.parametrize("value", [0, 1])
def test_own_context_comes_before_value_alias(value: int) -> None:
    """A node's own @context applies before its keys are read (expansion
    step 9), so a key that only the outer context makes an alias of @value
    is a property of the node."""
    data = {
        "@context": {"v": "@value"},
        "@graph": [
            {
                "@context": {"v": "http://example.org/v"},
                "@id": "http://example.org/s",
                "v": value,
                "http://example.org/name": "x",
            }
        ],
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert set(ds.quads()) == {
        (EX.s, EX.v, Literal(value), DEFAULT),
        (EX.s, EX.name, Literal("x"), DEFAULT),
    }


def test_graph_value_with_own_context_before_value_alias() -> None:
    """A @graph container value whose own @context redefines an alias of
    @value is a node object, not a null value object."""
    data = {
        "@context": {
            "v": "@value",
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": {
            "@context": {"v": "http://example.org/v"},
            "v": None,
            "http://example.org/name": "Alice",
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    (triples,) = _graph_contents(ds)
    assert [(p, o) for _, p, o in triples] == [(EX.name, Literal("Alice"))]


@pytest.mark.parametrize(
    "entry", [{"@index": "i"}, {"@direction": "ltr"}], ids=["index", "direction"]
)
def test_language_with_index_or_direction_is_a_graph(entry: dict[str, str]) -> None:
    """A map with @language and @index or @direction is not null (expansion
    step 18), so it is a graph object with an empty graph."""
    data = {
        "@context": {
            "@version": 1.1,
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": [{"@language": "en", **entry}],
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert _graph_contents(ds) == [[]]


def test_local_set_alias_splits_graph_container_values() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": {
            "@context": {"items": "@set", "n": "http://example.org/name"},
            "items": [
                {"@id": "http://example.org/alice", "n": "Alice"},
                {"@id": "http://example.org/bob", "n": "Bob"},
            ],
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert _graph_contents(ds) == [[ALICE_TRIPLE], [BOB_TRIPLE]]


def test_local_context_redefining_outer_set_alias_keeps_node() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "items": "@set",
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": {
            "@context": {"items": "http://example.org/items"},
            "@id": "http://example.org/alice",
            "items": [
                {"@id": "http://example.org/bob", "http://example.org/name": "Bob"}
            ],
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert _graph_contents(ds) == [sorted([(EX.alice, EX.items, EX.bob), BOB_TRIPLE])]


def test_local_null_set_alias_drops_graph_container_value() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": {"@context": {"items": "@set"}, "items": None},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert _graph_contents(ds) == []


@pytest.mark.parametrize("value", [0, 1])
def test_type_scoped_context_comes_before_value_alias(value: int) -> None:
    data = {
        "@context": {
            "v": "@value",
            "T": {
                "@id": "http://example.org/T",
                "@context": {"v": "http://example.org/v"},
            },
        },
        "@id": "http://example.org/s",
        "@type": "T",
        "v": value,
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert set(ds.quads()) == {
        (EX.s, RDF.type, EX.T, DEFAULT),
        (EX.s, EX.v, Literal(value), DEFAULT),
    }


def test_type_scoped_context_redefining_value_alias_as_property_object() -> None:
    data = {
        "@context": {
            "v": "@value",
            "T": {
                "@id": "http://example.org/T",
                "@context": {"v": "http://example.org/v"},
            },
        },
        "@id": "http://example.org/outer",
        "http://example.org/rel": {
            "@id": "http://example.org/s",
            "@type": "T",
            "v": 0,
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert set(ds.quads()) == {
        (EX.outer, EX.rel, EX.s, DEFAULT),
        (EX.s, RDF.type, EX.T, DEFAULT),
        (EX.s, EX.v, Literal(0), DEFAULT),
    }


def test_type_scoped_context_redefining_value_alias_with_null_in_graph_container() -> (
    None
):
    data = {
        "@context": {
            "@version": 1.1,
            "v": "@value",
            "T": {
                "@id": "http://example.org/T",
                "@context": {"v": "http://example.org/v"},
            },
            "graphs": {"@id": "http://example.org/graphs", "@container": "@graph"},
        },
        "@id": "http://example.org/team",
        "graphs": {"@id": "http://example.org/s", "@type": "T", "v": None},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert _graph_contents(ds) == [[(EX.s, RDF.type, EX.T)]]


def test_non_propagated_type_context_still_drops_value_object_in_graph() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "@vocab": "http://example.org/",
            "Outer": {"@context": {"val": "@value"}},
        },
        "@id": "http://example.org/g",
        "@type": "Outer",
        "@graph": {"val": 0},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    assert set(ds.quads()) == {(EX.g, RDF.type, EX.Outer, DEFAULT)}


def test_graph_id_map_key_uses_property_scoped_base() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "@base": "http://outer.example/",
            "p": {
                "@id": "http://example.org/p",
                "@container": ["@graph", "@id"],
                "@context": {"@base": "http://scoped.example/"},
            },
        },
        "@id": "http://example.org/s",
        "p": {"g": {"@id": "http://example.org/a", "http://example.org/q": "v"}},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    scoped_g = URIRef("http://scoped.example/g")
    assert set(ds.quads()) == {
        (EX.s, EX.p, scoped_g, DEFAULT),
        (EX.a, EX.q, Literal("v"), scoped_g),
    }


def test_graph_id_map_key_uses_property_scoped_context_before_entry_context() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "@base": "http://outer.example/",
            "ex": "http://outer-ex.example/",
            "p": {
                "@id": "http://example.org/p",
                "@container": ["@graph", "@id"],
                "@context": {
                    "@base": "http://scoped.example/",
                    "ex": "http://scoped-ex.example/",
                },
            },
        },
        "@id": "http://example.org/s",
        "p": {
            "g": {
                "@context": {"@base": "http://entry.example/", "gr": "@graph"},
                "gr": {"@id": "a", "http://example.org/q": "v1"},
            },
            "ex:h": {
                "@context": {"ex": "http://entry-ex.example/", "gr": "@graph"},
                "gr": {"@id": "ex:b", "ex:q": "v2"},
            },
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    scoped_g = URIRef("http://scoped.example/g")
    scoped_h = URIRef("http://scoped-ex.example/h")
    assert set(ds.quads()) == {
        (EX.s, EX.p, scoped_g, DEFAULT),
        (URIRef("http://entry.example/a"), EX.q, Literal("v1"), scoped_g),
        (EX.s, EX.p, scoped_h, DEFAULT),
        (
            URIRef("http://entry-ex.example/b"),
            URIRef("http://entry-ex.example/q"),
            Literal("v2"),
            scoped_h,
        ),
    }


def test_graph_id_map_key_not_reexpanded_by_entry_context() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "@base": "http://outer.example/",
            "p": {
                "@id": "http://example.org/p",
                "@container": ["@graph", "@id"],
                "@context": {"@base": None},
            },
        },
        "@id": "http://example.org/s",
        "p": {
            "rel": {
                "@context": {"@base": "http://entry.example/", "gr": "@graph"},
                "gr": {"@id": "http://example.org/a", "http://example.org/q": "v1"},
            },
            "urn:g": {
                "@context": {"urn": "http://entry.example/", "gr": "@graph"},
                "gr": {"@id": "http://example.org/b", "http://example.org/q": "v2"},
            },
        },
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    urn_g = URIRef("urn:g")
    assert set(ds.quads()) == {
        (EX.s, EX.p, urn_g, DEFAULT),
        (EX.b, EX.q, Literal("v2"), urn_g),
    }


def test_graph_id_map_key_respects_property_scoped_none_alias() -> None:
    data = {
        "@context": {
            "@version": 1.1,
            "@base": "http://outer.example/",
            "p": {
                "@id": "http://example.org/p",
                "@container": ["@graph", "@id"],
                "@context": {"@base": "http://scoped.example/", "no_id": "@none"},
            },
        },
        "@id": "http://example.org/s",
        "p": {"no_id": {"@id": "http://example.org/a", "http://example.org/q": "v"}},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    (name,) = ds.default_graph.objects(EX.s, EX.p)
    assert isinstance(name, BNode)
    assert set(ds.quads()) == {
        (EX.s, EX.p, name, DEFAULT),
        (EX.a, EX.q, Literal("v"), name),
    }


def test_graph_container_preserves_type_scoped_value_alias() -> None:
    """A @graph container value keeps the parent's type-scoped context when it
    is a value object (Expansion step 6.1), instead of resetting that context
    on a synthetic graph wrapper."""
    data = {
        "@context": {
            "@vocab": "urn:",
            "T": {
                "@context": {
                    "v": "@value",
                    "p": {"@container": "@graph"},
                    "p_id": {"@container": ["@graph", "@id"]},
                }
            },
        },
        "@id": "urn:s",
        "@type": "T",
        "p": [{"v": 0}],
        "p_id": {"urn:g": {"v": 0}},
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    urn_s = URIRef("urn:s")
    (g_anon,) = ds.default_graph.objects(urn_s, URIRef("urn:p"))
    assert isinstance(g_anon, BNode)
    assert set(ds.quads()) == {
        (urn_s, RDF.type, URIRef("urn:T"), DEFAULT),
        (urn_s, URIRef("urn:p"), g_anon, DEFAULT),
        (urn_s, URIRef("urn:p_id"), URIRef("urn:g"), DEFAULT),
    }
