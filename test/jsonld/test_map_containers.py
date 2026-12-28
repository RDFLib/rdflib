"""
JSON-LD 1.1 type, id and graph id maps whose entry values are arrays of node
objects, see https://github.com/RDFLib/rdflib/issues/3538.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Dataset, Graph, Literal, Namespace
from rdflib.compare import isomorphic
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID as DEFAULT
from rdflib.plugins.shared.jsonld.errors import JSONLDException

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
            {"@id": "ex:team", "members": {"@none": ["ex:bob", ALICE]}},
            {
                (EX.team, EX.members, EX.bob, DEFAULT),
                (EX.team, EX.members, EX.alice, DEFAULT),
                (EX.alice, EX.name, Literal("Alice"), DEFAULT),
            },
            id="type-map-none-string",
        ),
        pytest.param(
            {"@id": "ex:team", "members": "ex:bob"},
            {(EX.team, EX.members, EX.bob, DEFAULT)},
            id="type-map-term-string",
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


@pytest.mark.parametrize("key", ["en", "@none"])
@pytest.mark.parametrize(
    "value",
    [
        pytest.param(5, id="number"),
        pytest.param(True, id="boolean"),
        pytest.param({"@value": "x"}, id="value-object"),
        pytest.param({"@id": "ex:o"}, id="node-object"),
        pytest.param(["x", ["y"]], id="nested-array"),
    ],
)
def test_language_map_rejects_non_string_items(key: str, value: Any) -> None:
    # JSON-LD 1.1 API, Expansion Algorithm step 13.7.4.2.2: "item must be a
    # string, otherwise an invalid language map value error has been detected".
    data = {
        "@context": {
            "ex": "http://example.org/",
            "p": {"@id": "ex:p", "@container": "@language"},
        },
        "@id": "ex:s",
        "p": {key: value},
    }
    with pytest.raises(JSONLDException, match="^invalid language map value$"):
        Graph().parse(data=json.dumps(data), format="json-ld")


def test_language_map_skips_null_items() -> None:
    data = {
        "@context": {"p": {"@id": "http://example.org/p", "@container": "@language"}},
        "@id": "http://example.org/s",
        "p": {"en": [None, "x", None], "de": None},
    }
    g = Graph().parse(data=json.dumps(data), format="json-ld")
    assert set(g) == {(EX.s, EX.p, Literal("x", lang="en"))}


def test_serializer_writes_node_references_under_type_map_term() -> None:
    """A term with an ``@type`` container and no type mapping has the type
    mapping ``@id`` (JSON-LD 1.1 Processing Algorithms and API, section
    4.2.2, step 19.4.1), so a string under it is an IRI, not a literal."""
    g = Graph()
    g.add((EX.team, EX.members, EX.bob))
    g.add((EX.team, EX.members, Literal("Carol")))
    data = g.serialize(format="json-ld", context=CONTEXT)
    team = json.loads(data)
    assert team["members"] == "ex:bob"
    assert team["ex:members"] == "Carol"
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_language_map_errors_do_not_share_tracebacks() -> None:
    data = json.dumps(
        {
            "@context": {"p": {"@id": "urn:p", "@container": "@language"}},
            "@id": "urn:s",
            "p": {"en": 5},
        }
    )
    with pytest.raises(JSONLDException) as first:
        Graph().parse(data=data, format="json-ld")
    with pytest.raises(JSONLDException) as second:
        Graph().parse(data=data, format="json-ld")
    assert first.value is not second.value
