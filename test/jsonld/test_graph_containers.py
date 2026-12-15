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

from rdflib import BNode, Dataset, Literal, Namespace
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
