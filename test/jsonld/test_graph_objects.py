"""
A JSON-LD graph object without ``@id`` names a graph with a new blank node
(JSON-LD 1.1, section 9.4 Graph Objects; Processing Algorithms and API, Node
Map Generation steps 6.2 and 6.10). Only a top-level map whose sole entry is
``@graph`` holds the default graph (expand() step 8.1).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import BNode, Dataset, Graph, Namespace
from rdflib.compare import isomorphic

Q = Namespace("urn:quad:")

ALICE = {"@id": "http://example.org/alice", "http://example.org/name": "Alice"}
ALICE_NQ = '<http://example.org/alice> <http://example.org/name> "Alice"'


def _quads_as_graph(ds: Dataset) -> Graph:
    """Each quad as a blank node, so that isomorphism also matches graph names."""
    g = Graph()
    for s, p, o, c in ds.quads():
        assert c is not None
        q = BNode()
        g += [(q, Q.s, s), (q, Q.p, p), (q, Q.o, o), (q, Q.g, c)]
    return g


@pytest.mark.parametrize(
    ["data", "expected"],
    [
        pytest.param(
            {"@id": "http://example.org/s", "http://example.org/p": {"@graph": ALICE}},
            f"<http://example.org/s> <http://example.org/p> _:g .\n{ALICE_NQ} _:g .",
            id="property-value",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {"@id": "http://example.org/p", "@container": "@graph"},
                },
                "@id": "http://example.org/s",
                "p": {"@graph": ALICE},
            },
            f"<http://example.org/s> <http://example.org/p> _:g1 .\n{ALICE_NQ} _:g2 .",
            id="in-graph-container",
        ),
        pytest.param(
            {"http://example.org/p": "x", "@graph": ALICE},
            f'_:g <http://example.org/p> "x" .\n{ALICE_NQ} _:g .',
            id="top-level-with-property",
        ),
        pytest.param([{"@graph": ALICE}], f"{ALICE_NQ} _:g .", id="top-level-array"),
        pytest.param(
            {"@graph": [{"@graph": ALICE}]}, f"{ALICE_NQ} _:g .", id="nested-graph"
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "j": {"@id": "http://example.org/j", "@type": "@json"},
                },
                "j": {"@context": {}, "@language": "en"},
                "@graph": ALICE,
            },
            '_:g <http://example.org/j> "{\\"@context\\":{},\\"@language\\":\\"en\\"}"'
            "^^<http://www.w3.org/1999/02/22-rdf-syntax-ns#JSON> .\n"
            f"{ALICE_NQ} _:g .",
            id="top-level-with-json-literal",
        ),
        pytest.param({"@graph": ALICE}, f"{ALICE_NQ} .", id="top-level-default"),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "q": {"@id": "http://example.org/q", "@context": {"v": "@value"}},
                },
                "q": {"v": None},
                "@graph": ALICE,
            },
            f"{ALICE_NQ} .",
            id="top-level-null-value-in-scoped-context",
        ),
        pytest.param(
            {"@context": {"@version": 1.1}, "@nest": {"@graph": ALICE}},
            f"{ALICE_NQ} .",
            id="top-level-graph-in-nest",
        ),
        pytest.param(
            {"@context": {"g": "@graph"}, "g": ALICE, "comment": "dropped"},
            f"{ALICE_NQ} .",
            id="top-level-alias-and-dropped-key",
        ),
        pytest.param(
            {"http://example.org/p": None, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-null-property",
        ),
        pytest.param(
            {"@foo": "x", "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-keyword-like-key",
        ),
        pytest.param(
            {"@context": {"@version": 1.1}, "@nest": {}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-empty-nest",
        ),
        pytest.param(
            {"@context": {"@version": 1.1, "n": "@nest"}, "n": {}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-empty-nest-alias",
        ),
        pytest.param(
            {"@reverse": {}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-empty-reverse",
        ),
        pytest.param(
            {"@reverse": {"r": {"@id": "http://example.org/x"}}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-reverse-unmapped",
        ),
        pytest.param(
            {"@reverse": {"http://example.org/r": None}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-reverse-null",
        ),
        pytest.param(
            {
                "@reverse": {"http://example.org/r": {"@id": "http://example.org/x"}},
                "@graph": ALICE,
            },
            f"<http://example.org/x> <http://example.org/r> _:g .\n{ALICE_NQ} _:g .",
            id="top-level-reverse-property",
        ),
        pytest.param(
            {"@index": "i", "@graph": ALICE}, f"{ALICE_NQ} _:g .", id="top-level-index"
        ),
        pytest.param(
            {"@context": {"ix": "@index"}, "ix": "i", "@graph": ALICE},
            f"{ALICE_NQ} _:g .",
            id="top-level-index-alias",
            marks=pytest.mark.xfail(
                reason="Context does not define an alias of @index", strict=True
            ),
        ),
        pytest.param(
            {"@language": "en", "@graph": ALICE},
            f"{ALICE_NQ} _:g .",
            id="top-level-language",
        ),
        pytest.param(
            {"@context": {"@version": 1.1}, "@direction": "ltr", "@graph": ALICE},
            f"{ALICE_NQ} _:g .",
            id="top-level-direction",
        ),
        pytest.param(
            {
                "@context": {"@version": 1.1},
                "@nest": {"http://example.org/p": "x"},
                "@graph": ALICE,
            },
            f'_:g <http://example.org/p> "x" .\n{ALICE_NQ} _:g .',
            id="top-level-nested-property",
        ),
        pytest.param(
            # Expansion keeps an empty @type array (step 13.4.16); pyld drops it.
            {"@type": [], "@graph": ALICE},
            f"{ALICE_NQ} _:g .",
            id="top-level-empty-type",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@index"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {"i": {"@id": "http://example.org/g", "@graph": ALICE}},
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-index-map-own-id",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "http://example.org/k": {
                        "@id": "http://example.org/g",
                        "@graph": ALICE,
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map-own-id",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@index"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {"i": {"@graph": ALICE}},
            },
            f"<http://example.org/s> <http://example.org/p> _:g .\n{ALICE_NQ} _:g .",
            id="graph-index-map",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {"http://example.org/g": {"@graph": ALICE}},
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map",
        ),
        pytest.param(
            {"ignored": {"@context": 42}, "http://example.org/p": "v"},
            '_:s <http://example.org/p> "v" .',
            id="ignored-key-invalid-context",
        ),
        pytest.param(
            {"ignored": {"@context": 42}, "@graph": ALICE},
            f"{ALICE_NQ} .",
            id="top-level-ignored-key-invalid-context",
        ),
        pytest.param(
            {
                "@context": {"@vocab": "http://example.org/", "ignored": None},
                "ignored": {"@context": 42},
                "@graph": ALICE,
            },
            f"{ALICE_NQ} .",
            id="top-level-nulled-term-invalid-context",
        ),
        pytest.param(
            {
                "@context": {"@version": 1.1},
                "@nest": {"ignored": {"@context": 42}},
                "@graph": ALICE,
            },
            f"{ALICE_NQ} .",
            id="top-level-nested-ignored-key-invalid-context",
        ),
        pytest.param(
            {
                "@reverse": {"ignored": {"@context": 42}},
                "@graph": ALICE,
            },
            f"{ALICE_NQ} .",
            id="top-level-reverse-ignored-key-invalid-context",
        ),
        pytest.param(
            {
                "@context": {"@version": 1.1},
                "@nest": {"@language": "en"},
                "@graph": ALICE,
            },
            f"{ALICE_NQ} _:g .",
            id="top-level-nested-language",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "http://example.org/g": {
                        "@context": {"g": "@graph"},
                        "g": ALICE,
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map-local-graph-alias",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@index"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "i": {
                        "@context": {"g": "@graph"},
                        "g": ALICE,
                    }
                },
            },
            f"<http://example.org/s> <http://example.org/p> _:g .\n{ALICE_NQ} _:g .",
            id="graph-index-map-local-graph-alias",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "http://example.org/g": {
                        "@graph": ALICE,
                        "ignored": {"@context": 42},
                        "http://example.org/empty": None,
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map-ignored-and-null-entries",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "http://example.org/k": {
                        "@context": {"g": "@graph", "id": "@id"},
                        "id": "http://example.org/g",
                        "g": ALICE,
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map-local-graph-and-id-alias",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "ex": "http://example.org/",
                    "p": {
                        "@id": "ex:p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "ex:s",
                "p": {
                    "ex:g": {
                        "@context": {
                            "ex": "http://other.example/",
                            "g": "@graph",
                        },
                        "g": {"@id": "ex:a", "ex:q": "x"},
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            '<http://other.example/a> <http://other.example/q> "x" <http://example.org/g> .',
            id="graph-id-map-key-resolved-in-outer-context",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                        "@context": {"g": "@graph"},
                    },
                },
                "@id": "http://example.org/s",
                "p": {"http://example.org/g": {"g": ALICE}},
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            f"{ALICE_NQ} <http://example.org/g> .",
            id="graph-id-map-property-scoped-graph-alias",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@id"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "http://example.org/g": {
                        "@id": "http://example.org/inner",
                        "@graph": ALICE,
                        "http://example.org/meta": "m",
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> <http://example.org/g> .\n"
            '<http://example.org/inner> <http://example.org/meta> "m" <http://example.org/g> .\n'
            f"{ALICE_NQ} <http://example.org/inner> .",
            id="graph-id-map-node-with-graph-property-still-wrapped",
        ),
        pytest.param(
            {"@set": {"@graph": ALICE}},
            f"{ALICE_NQ} .",
            id="top-level-set-default",
        ),
        pytest.param(
            {"@set": {"@set": {"@graph": ALICE}}},
            f"{ALICE_NQ} .",
            id="top-level-nested-set-default",
        ),
        pytest.param(
            {"@context": {"s": "@set"}, "s": {"@graph": ALICE}},
            f"{ALICE_NQ} .",
            id="top-level-set-alias-default",
        ),
        pytest.param(
            {"@set": {"@context": {"g": "@graph"}, "g": ALICE}},
            f"{ALICE_NQ} .",
            id="top-level-set-inner-context-graph-alias",
        ),
        pytest.param(
            {"@set": {"@graph": ALICE}, "@index": "i"},
            f"{ALICE_NQ} .",
            id="top-level-set-with-index-default",
        ),
        pytest.param(
            {"@context": {"@version": 1.1}, "@nest": {"@set": {"@graph": ALICE}}},
            f"{ALICE_NQ} .",
            id="top-level-nested-in-nest-set-default",
        ),
        pytest.param(
            {"@set": [{"@graph": ALICE}]},
            f"{ALICE_NQ} _:g .",
            id="top-level-set-array-named",
        ),
        pytest.param(
            {"@set": {"@id": "http://example.org/g", "@graph": ALICE}},
            f"{ALICE_NQ} <http://example.org/g> .",
            id="top-level-set-named-graph",
        ),
        pytest.param(
            {"@set": {"@graph": ALICE, "http://example.org/p": "x"}},
            f'_:g <http://example.org/p> "x" .\n{ALICE_NQ} _:g .',
            id="top-level-set-graph-with-property",
        ),
        pytest.param(
            {"@graph": {"@set": {"@graph": ALICE}}},
            f"{ALICE_NQ} _:g .",
            id="nested-set-graph-in-default-graph",
        ),
        pytest.param(
            {
                "@context": {
                    "@version": 1.1,
                    "p": {
                        "@id": "http://example.org/p",
                        "@container": ["@graph", "@index"],
                    },
                },
                "@id": "http://example.org/s",
                "p": {
                    "i": {
                        "@context": {"items": "@set"},
                        "items": [
                            ALICE,
                            {
                                "@id": "http://example.org/bob",
                                "http://example.org/name": "Bob",
                            },
                        ],
                    }
                },
            },
            "<http://example.org/s> <http://example.org/p> _:g1 .\n"
            "<http://example.org/s> <http://example.org/p> _:g2 .\n"
            f"{ALICE_NQ} _:g1 .\n"
            '<http://example.org/bob> <http://example.org/name> "Bob" _:g2 .',
            id="graph-index-map-local-set-alias",
        ),
    ],
)
def test_graph_object_graph_name(data: Any, expected: str) -> None:
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    expected_ds = Dataset().parse(data=expected, format="nquads")
    assert isomorphic(_quads_as_graph(ds), _quads_as_graph(expected_ds)), ds.serialize(
        format="nquads"
    )


def test_top_level_set_wrapping_graph_loads_into_plain_graph() -> None:
    data = {"@set": {"@graph": {"@id": "urn:a", "urn:q": "v"}}}
    g = Graph().parse(data=json.dumps(data), format="json-ld")
    expected = Graph().parse(data='<urn:a> <urn:q> "v" .', format="nt")
    assert isomorphic(g, expected), list(g)


def test_ignored_key_does_not_fetch_remote_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import rdflib.plugins.shared.jsonld.context as jsonld_context

    def fail_fetch(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("remote context should not be fetched")

    monkeypatch.setattr(jsonld_context, "source_to_json", fail_fetch)
    data = {
        "ignored": {"@context": "https://example.invalid/context.jsonld"},
        "http://example.org/p": "v",
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    expected_ds = Dataset().parse(
        data='_:s <http://example.org/p> "v" .', format="nquads"
    )
    assert isomorphic(_quads_as_graph(ds), _quads_as_graph(expected_ds))


@pytest.mark.parametrize(
    ["version", "expected"],
    [(1.0, f"{ALICE_NQ} ."), (1.1, f"{ALICE_NQ} _:g .")],
    ids=["1.0", "1.1"],
)
def test_direction_counts_only_in_json_ld_1_1(version: float, expected: str) -> None:
    """JSON-LD 1.0 expansion drops @direction (step 13.4.9.1), so a value with
    only @language and @direction is null there, and the top-level map holds
    the default graph. In JSON-LD 1.1 the value makes the map a node."""
    data = {
        "@context": {"q": "http://example.org/q"},
        "q": {"@language": "en", "@direction": "ltr"},
        "@graph": ALICE,
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld", version=version)
    expected_ds = Dataset().parse(data=expected, format="nquads")
    assert isomorphic(_quads_as_graph(ds), _quads_as_graph(expected_ds))


@pytest.mark.parametrize(
    "entry",
    [{"@direction": "ltr"}, {"@included": [{"@id": "http://example.org/b"}]}],
    ids=["direction", "included"],
)
@pytest.mark.parametrize(
    ["version", "expected"],
    [(1.0, f"{ALICE_NQ} ."), (1.1, f"{ALICE_NQ} _:g .")],
    ids=["1.0", "1.1"],
)
def test_top_level_keyword_counts_only_in_json_ld_1_1(
    entry: dict[str, Any], version: float, expected: str
) -> None:
    """JSON-LD 1.0 expansion drops @direction and @included (steps 13.4.9.1
    and 13.4.6.1), so next to @graph they leave the default graph. In JSON-LD
    1.1 they make the top-level map a node."""
    data = {**entry, "@graph": ALICE}
    ds = Dataset().parse(data=json.dumps(data), format="json-ld", version=version)
    expected_ds = Dataset().parse(data=expected, format="nquads")
    assert isomorphic(_quads_as_graph(ds), _quads_as_graph(expected_ds))


@pytest.mark.parametrize(
    ("container", "map_value", "expected"),
    [
        (
            "@index",
            {"@context": 42},
            '<http://example.org/s> <http://example.org/p> "42"^^<http://www.w3.org/2001/XMLSchema#integer> .',
        ),
        (
            "@id",
            {"@context": {"@id": "http://example.org/o"}},
            "<http://example.org/s> <http://example.org/p> <http://example.org/o> .",
        ),
    ],
    ids=["index", "id"],
)
def test_root_map_container_with_context_key_parses(
    container: str, map_value: dict[str, Any], expected: str
) -> None:
    """Keys of a container map are map labels, not JSON-LD @context directives."""
    data = {
        "@context": {"p": {"@id": "http://example.org/p", "@container": container}},
        "@id": "http://example.org/s",
        "p": map_value,
    }
    ds = Dataset().parse(data=json.dumps(data), format="json-ld")
    expected_ds = Dataset().parse(data=expected, format="nquads")
    assert isomorphic(_quads_as_graph(ds), _quads_as_graph(expected_ds))
