"""
JSON-LD 1.1 type, id and graph id maps whose entry values are arrays of node
objects, see https://github.com/RDFLib/rdflib/issues/3538.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from rdflib import RDF, XSD, BNode, Dataset, Graph, Literal, Namespace
from rdflib.collection import Collection
from rdflib.compare import isomorphic
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID as DEFAULT
from rdflib.plugins.shared.jsonld.context import Context
from rdflib.term import Node

EX = Namespace("http://example.org/")

CONTEXT = {
    "@version": 1.1,
    "ex": "http://example.org/",
    "Person": "ex:Person",
    "name": "ex:name",
    "byType": {"@id": "@graph", "@container": "@type"},
    "members": {"@id": "ex:members", "@container": "@type"},
    "byId": {"@id": "ex:byId", "@container": "@id"},
    "graphsById": {"@id": "ex:graphsById", "@container": ["@graph", "@id"]},
    "graphsByIndex": {"@id": "ex:graphsByIndex", "@container": ["@graph", "@index"]},
}

ALICE = {"@id": "ex:alice", "name": "Alice"}
BOB = {"@id": "ex:bob", "name": "Bob"}


def _parse_jsonld(data: dict[str, Any]) -> Dataset:
    ds = Dataset()
    ds.parse(data=json.dumps({"@context": CONTEXT, **data}), format="json-ld")
    return ds


@pytest.mark.parametrize(
    ["data", "expected"],
    [
        pytest.param(
            {"byType": {"Person": ALICE}},
            {
                (EX.alice, RDF.type, EX.Person, DEFAULT),
                (EX.alice, EX.name, Literal("Alice"), DEFAULT),
            },
            id="type-map-node",
        ),
        pytest.param(
            {"byType": {"Person": [ALICE, BOB]}},
            {
                (EX.alice, RDF.type, EX.Person, DEFAULT),
                (EX.alice, EX.name, Literal("Alice"), DEFAULT),
                (EX.bob, RDF.type, EX.Person, DEFAULT),
                (EX.bob, EX.name, Literal("Bob"), DEFAULT),
            },
            id="type-map-array",
        ),
        pytest.param(
            {"@id": "ex:team", "members": {"Person": [ALICE, "ex:bob"]}},
            {
                (EX.team, EX.members, EX.alice, DEFAULT),
                (EX.team, EX.members, EX.bob, DEFAULT),
                (EX.alice, RDF.type, EX.Person, DEFAULT),
                (EX.alice, EX.name, Literal("Alice"), DEFAULT),
                (EX.bob, RDF.type, EX.Person, DEFAULT),
            },
            id="type-map-array-property",
        ),
        pytest.param(
            {
                "@id": "ex:team",
                "byId": {"ex:carol": [{"name": "Carol"}, {"name": "Caroline"}]},
            },
            {
                (EX.team, EX.byId, EX.carol, DEFAULT),
                (EX.carol, EX.name, Literal("Carol"), DEFAULT),
                (EX.carol, EX.name, Literal("Caroline"), DEFAULT),
            },
            id="id-map-array",
        ),
        pytest.param(
            {"@id": "ex:team", "graphsById": {"ex:g": [ALICE, BOB]}},
            {
                (EX.team, EX.graphsById, EX.g, DEFAULT),
                (EX.alice, EX.name, Literal("Alice"), EX.g),
                (EX.bob, EX.name, Literal("Bob"), EX.g),
            },
            id="graph-id-map-array",
        ),
    ],
)
def test_map_value_array(data: dict[str, Any], expected: set[tuple]) -> None:
    assert set(_parse_jsonld(data).quads()) == expected


@pytest.mark.parametrize(
    ["term", "key"],
    [
        pytest.param("graphsByIndex", "g", id="graph-index"),
        pytest.param("graphsByIndex", "@none", id="graph-index-none"),
        pytest.param("graphsById", "@none", id="graph-id-none"),
    ],
)
@pytest.mark.parametrize(
    "values",
    [
        pytest.param([ALICE], id="node"),
        pytest.param([ALICE, None], id="trailing-null"),
        pytest.param([None, ALICE], id="leading-null"),
        pytest.param([None, ALICE, None], id="surrounding-nulls"),
        pytest.param([None], id="only-null"),
        pytest.param([], id="empty"),
    ],
)
def test_graph_map_null_array_items(
    term: str, key: str, values: list[dict[str, str] | None]
) -> None:
    ds = _parse_jsonld({"@id": "ex:team", term: {key: values}})
    if ALICE not in values:
        assert set(ds.quads()) == set()
        return

    (graph_id,) = ds.default_graph.objects(EX.team, EX[term])
    assert isinstance(graph_id, BNode)
    assert set(ds.quads()) == {
        (EX.team, EX[term], graph_id, DEFAULT),
        (EX.alice, EX.name, Literal("Alice"), graph_id),
    }


@pytest.mark.parametrize("key", ["g", "@none"])
@pytest.mark.parametrize("include_null", [False, True])
def test_graph_index_array_items_have_separate_graphs(
    key: str, include_null: bool
) -> None:
    values = [ALICE, None, BOB] if include_null else [ALICE, BOB]
    ds = _parse_jsonld({"@id": "ex:team", "graphsByIndex": {key: values}})
    (alice_quad,) = ds.quads((EX.alice, EX.name, Literal("Alice"), None))
    (bob_quad,) = ds.quads((EX.bob, EX.name, Literal("Bob"), None))
    alice_graph = alice_quad[3]
    bob_graph = bob_quad[3]
    assert isinstance(alice_graph, BNode)
    assert isinstance(bob_graph, BNode)
    assert alice_graph != bob_graph
    assert set(ds.quads()) == {
        (EX.team, EX.graphsByIndex, alice_graph, DEFAULT),
        (EX.team, EX.graphsByIndex, bob_graph, DEFAULT),
        (EX.alice, EX.name, Literal("Alice"), alice_graph),
        (EX.bob, EX.name, Literal("Bob"), bob_graph),
    }


@pytest.mark.parametrize(
    ["term", "context", "none_key"],
    [
        pytest.param({}, {}, "@none", id="no-language"),
        pytest.param({}, {"@language": "fr"}, "@none", id="default-language"),
        pytest.param({"@language": "fr"}, {}, "@none", id="term-language"),
        pytest.param({}, {"@language": "fr"}, "none", id="aliased-none"),
        pytest.param(
            {"@container": ["@language", "@set"]},
            {"@language": "fr"},
            "@none",
            id="language-set-container",
        ),
        pytest.param({"@type": "@id"}, {}, "@none", id="type-id"),
        pytest.param({"@type": "@vocab"}, {}, "@none", id="type-vocab"),
        pytest.param({"@type": "ex:dt"}, {}, "@none", id="type-datatype"),
    ],
)
def test_language_map_none_entry_has_no_language(
    term: dict[str, Any], context: dict[str, Any], none_key: str
) -> None:
    # JSON-LD 1.1 API, Expansion Algorithm step 13.7.4.2.4: an @none entry of
    # a language map becomes a value object without @language.
    data = {
        "@context": {
            "@version": 1.1,
            "@vocab": "http://example.org/",
            "ex": "http://example.org/",
            "none": "@none",
            "p": {"@id": "ex:p", "@container": "@language", **term},
            **context,
        },
        "@id": "ex:s",
        "p": {none_key: ["x", None], "de": "y"},
    }
    g = Graph().parse(data=json.dumps(data), format="json-ld")
    assert set(g) == {
        (EX.s, EX.p, Literal("x")),
        (EX.s, EX.p, Literal("y", lang="de")),
    }


@pytest.mark.parametrize(
    ["value", "expected"],
    [
        pytest.param({"@id": "ex:o"}, EX.o, id="node-object"),
        pytest.param(
            {"@value": "x", "@language": "en"},
            Literal("x", lang="en"),
            id="value-object",
        ),
        pytest.param([["x"]], Literal("x"), id="nested-array"),
    ],
)
def test_language_map_none_entry_keeps_non_string_items(
    value: Any, expected: Node
) -> None:
    # Such items are invalid (step 13.7.4.2.2) but are not rejected; they keep
    # being expanded as before.
    data = {
        "@context": {
            "@version": 1.1,
            "ex": "http://example.org/",
            "p": {"@id": "ex:p", "@container": "@language"},
        },
        "@id": "ex:s",
        "p": {"@none": value},
    }
    g = Graph().parse(data=json.dumps(data), format="json-ld")
    assert set(g) == {(EX.s, EX.p, expected)}


SER_NS = Namespace("http://example.org/ns/")


def _literal(g: Graph) -> Node:
    return Literal("a")


def _iri(g: Graph) -> Node:
    return SER_NS.o


def _described_bnode(g: Graph) -> Node:
    node = BNode()
    g.add((node, SER_NS.q, Literal("b")))
    return node


def _date(g: Graph) -> Node:
    return Literal("2020-01-01", datatype=XSD.date)


def _english(g: Graph) -> Node:
    return Literal("hi", lang="en")


def _list(g: Graph) -> Node:
    return Collection(g, BNode(), [Literal(1), Literal("a")]).uri


def _serialize(g: Graph, term: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Serialize `g` with the term `p`, and return the data and node `s`."""
    context = {"@version": 1.1, "p": {"@id": str(SER_NS.p), **term}}
    data = g.serialize(format="json-ld", context=context)
    doc = json.loads(data)
    nodes = doc.get("@graph", [doc])
    return data, next(n for n in nodes if n.get("@id") == str(SER_NS.s))


@pytest.mark.parametrize(
    ("container", "build"),
    [
        *(
            (container, build)
            for container in [
                "@index",
                "@id",
                "@type",
                "@graph",
                ["@graph", "@set"],
                ["@graph", "@id"],
                ["@graph", "@index"],
            ]
            for build in (_iri, _described_bnode, _list)
        ),
        *(
            (container, _literal)
            for container in ["@type", ["@type", "@set"], "@graph", ["@graph", "@set"]]
        ),
    ],
)
def test_serializer_skips_map_container_term(
    container: str | list[str], build: Callable[[Graph], Node]
) -> None:
    """The serializer writes no maps, so it does not choose a map container
    term where expansion would read the value it writes differently: a node
    or value object under ``@index``, ``@id`` or ``@type`` as that map, any
    value under ``@graph`` alone as a graph object, and a string under
    ``@type`` as an IRI (JSON-LD 1.1 Processing Algorithms and API, section
    5.1.2, steps 13.8 and 13.12, and section 4.2.2, step 19.4.1). The value
    goes under the property IRI instead.
    """
    g = Graph()
    g.add((SER_NS.s, SER_NS.p, build(g)))
    data, node = _serialize(g, {"@container": container})
    assert "p" not in node
    assert str(SER_NS.p) in node
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


@pytest.mark.parametrize(
    ("term", "build"),
    [
        ({"@container": ["@index", "@set"]}, _iri),
        ({"@container": ["@id", "@set"]}, _literal),
        ({"@container": ["@graph", "@index", "@set"]}, _iri),
        ({"@container": "@index", "@type": "@id"}, _iri),
        ({"@container": "@type", "@type": "@id"}, _described_bnode),
        ({"@container": "@id", "@type": str(XSD.date)}, _date),
        ({"@container": "@index", "@language": "en"}, _english),
        ({"@container": "@index", "@language": None}, _literal),
    ],
)
def test_serializer_uses_map_container_term(
    term: dict[str, Any], build: Callable[[Graph], Node]
) -> None:
    """A map container term still takes a value that expansion reads back
    the same: an array, which the serializer writes under an ``@set``
    container, or the string it writes for an ``@id``, datatype or language
    term."""
    g = Graph()
    g.add((SER_NS.s, SER_NS.p, build(g)))
    data, node = _serialize(g, term)
    assert "p" in node
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_serializer_prefers_plain_term_to_map_container_term() -> None:
    g = Graph()
    g.add((SER_NS.s, SER_NS.p, SER_NS.o))
    context = {
        "@version": 1.1,
        "plain": {"@id": str(SER_NS.p)},
        "indexed": {"@id": str(SER_NS.p), "@container": "@index"},
    }
    data = json.loads(g.serialize(format="json-ld", context=context))
    assert data["plain"] == {"@id": str(SER_NS.o)}
    assert "indexed" not in data


def test_context_to_dict_keeps_plain_and_map_container_terms() -> None:
    p = str(SER_NS.p)
    context = Context(
        {
            "@version": 1.1,
            "plain": p,
            "indexed": {"@id": p, "@container": "@index"},
        }
    )
    assert {"plain", "indexed"} <= context.to_dict().keys()


def test_redefined_map_container_term_does_not_leave_stale_lookup_entry() -> None:
    p = str(SER_NS.p)
    context = Context(
        [
            {"p": p},
            {"p": {"@id": p, "@container": "@index"}},
            {"p": p},
        ]
    )
    assert context.to_dict()["p"] == p
    g = Graph()
    g.add((SER_NS.s, SER_NS.p, SER_NS.o))
    data = g.serialize(format="json-ld", context=context)
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)
