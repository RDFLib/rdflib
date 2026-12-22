"""
A string that is a keyword, or has the form of one, is not an IRI. IRI
expansion returns a keyword as is and drops a keyword-shaped string (JSON-LD
1.1 API, section 5.2.2, steps 1 and 2), so such a string used as an ``@id``
makes no node and no triple. The parser used to resolve it against the base
IRI and add, for example, ``<s> <p> <base/@type>``, or ``<s> <p> <base>`` for
``"@foo"``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.plugins.parsers.jsonld import to_rdf

BASE = Namespace("http://base.org/")
EX = Namespace("http://ex.org/")
CONTEXT = {"@base": str(BASE), "p": {"@id": str(EX.p)}}
KEYWORDS = ["@type", "@id", "@foo"]


def _parse(doc: dict[str, Any]) -> set[tuple[Any, Any, Any]]:
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    return set(g)


def _parse_dataset(doc: dict[str, Any]) -> set[tuple[Any, Any, Any, Any]]:
    ds = Dataset()
    ds.parse(data=json.dumps(doc), format="json-ld")
    return set(ds.quads((None, None, None, None)))


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_object_id_adds_no_triple(keyword: str) -> None:
    doc = {
        "@context": CONTEXT,
        "@id": "s",
        "p": [{"@id": keyword, "p": "v"}, {"@id": "o"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_value_of_an_id_typed_term_adds_no_triple(keyword: str) -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@id": str(EX.p), "@type": "@id"}},
        "@id": "s",
        "p": [keyword, "o"],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_subject_id_adds_no_node(keyword: str) -> None:
    doc = {
        "@context": CONTEXT,
        "@graph": [{"@id": keyword, "p": "v"}, {"@id": "s", "p": "v"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, Literal("v"))}


def test_keyword_key_of_an_id_map_adds_no_node() -> None:
    doc = {
        "@context": {**CONTEXT, "p": {"@id": str(EX.p), "@container": "@id"}},
        "@id": "s",
        "p": {"@foo": {"p": "v"}, "o": {"p": "v"}},
    }
    assert _parse(doc) == {
        (BASE.s, EX.p, BASE.o),
        (BASE.o, EX.p, Literal("v")),
    }


@pytest.mark.parametrize("value", ["@", "email@example"])
def test_strings_that_are_not_keyword_shaped_still_resolve(value: str) -> None:
    doc = {"@context": CONTEXT, "@id": "s", "p": {"@id": value}}
    assert _parse(doc) == {(BASE.s, EX.p, URIRef(BASE + value))}


NESTED = {"@id": str(EX.o), "p": "v"}


@pytest.mark.parametrize(
    "dropped",
    [
        pytest.param({"@id": "@foo"}, id="keyword-form"),
        pytest.param(
            {"@context": {"@base": None}, "@id": "rel"}, id="relative-no-base"
        ),
    ],
)
@pytest.mark.parametrize(
    "values",
    [
        pytest.param({"p": NESTED}, id="value"),
        pytest.param({"p": {"@list": [NESTED, "w"]}}, id="list"),
        pytest.param({"p": {"@list": [{"@set": [NESTED]}]}}, id="list-set-node"),
        pytest.param(
            {"p": {"@list": [{"@set": {"@list": [NESTED]}}]}},
            id="list-set-list-node",
        ),
        pytest.param(
            {"p": {"@list": [{"@set": [[NESTED]]}]}},
            id="list-set-array-node",
        ),
        pytest.param({"@reverse": {"p": NESTED}}, id="reverse"),
    ],
)
def test_dropped_subject_keeps_its_nested_nodes(
    dropped: dict[str, Any], values: dict[str, Any]
) -> None:
    # Node map generation still flattens the nested node; only the triples
    # with the dropped subject, and its list, go.
    doc = {"@context": CONTEXT, "@graph": [{**dropped, **values}]}
    assert _parse(doc) == {(EX.o, EX.p, Literal("v"))}


@pytest.mark.parametrize(
    ("context", "value"),
    [
        pytest.param(
            {"@base": None, "@vocab": str(EX)},
            {"@list": [{"@set": [{"@list": [1]}]}]},
            id="plain-property-list-set-list",
        ),
        pytest.param(
            {
                "@base": None,
                "@vocab": str(EX),
                "p": {"@id": str(EX.p), "@container": "@list"},
            },
            [{"@set": [{"@list": [1]}]}],
            id="list-term-set-list",
        ),
    ],
)
def test_dropped_subject_list_with_set_of_list_leaves_no_triples(
    context: dict[str, Any], value: Any
) -> None:
    doc = {"@context": context, "@id": "rel", "p": value}
    assert _parse(doc) == set()


def test_dropped_subject_respects_local_context_overriding_list_alias() -> None:
    doc = {
        "@context": {"@base": None, "@vocab": str(EX), "lst": "@list"},
        "@id": "rel",
        "p": {"@context": {"lst": str(EX.q)}, "@id": str(EX.o), "lst": "v"},
    }
    assert _parse(doc) == {(EX.o, EX.q, Literal("v"))}


def test_named_graph_of_a_dropped_node_is_dropped() -> None:
    doc = {"@context": CONTEXT, "@id": "@foo", "@graph": [NESTED]}
    assert _parse(doc) == set()
    assert _parse_dataset(doc) == set()


def test_keyword_form_id_resolves_against_base_in_jsonld_10() -> None:
    doc = {"@id": "@foo", str(EX.p): "v"}
    g = Graph().parse(
        data=json.dumps(doc),
        format="json-ld",
        publicID=str(EX),
        version=1.0,
    )
    assert set(g) == {(URIRef(f"{EX}@foo"), EX.p, Literal("v"))}


def test_keyword_id_still_dropped_in_jsonld_10() -> None:
    doc = {"@id": "@type", str(EX.p): "v"}
    g = Graph().parse(
        data=json.dumps(doc),
        format="json-ld",
        publicID=str(EX),
        version=1.0,
    )
    assert set(g) == set()


INNER_GRAPH = {
    "@id": str(EX.g),
    "@graph": [{"@id": str(EX.s), str(EX.p): "v"}],
}


@pytest.mark.parametrize(
    "dropped_graph",
    [
        pytest.param({"@id": "@foo"}, id="keyword-form"),
        pytest.param(
            {"@context": {"@base": None}, "@id": "rel"}, id="relative-no-base"
        ),
    ],
)
@pytest.mark.parametrize(
    "members",
    [
        pytest.param([INNER_GRAPH], id="direct"),
        pytest.param(
            [{**INNER_GRAPH, str(EX.label): "dropped"}],
            id="with-dropped-outer-property",
        ),
        pytest.param(
            [{"@id": str(EX.a), str(EX.rel): INNER_GRAPH}],
            id="under-property",
        ),
        pytest.param(
            [{"@id": str(EX.a), str(EX.items): {"@list": [INNER_GRAPH]}}],
            id="inside-list",
        ),
        pytest.param(
            [{"@id": "@bar", "@graph": [INNER_GRAPH]}],
            id="inside-second-dropped-graph",
        ),
        pytest.param(
            [{"@id": str(EX.dropped), str(EX.p): "ignored"}, INNER_GRAPH],
            id="alongside-dropped-node",
        ),
    ],
)
def test_dropped_graph_keeps_separately_named_graphs_inside_it(
    dropped_graph: dict[str, Any], members: list[dict[str, Any]]
) -> None:
    doc = {**dropped_graph, "@graph": members}
    assert _parse_dataset(doc) == {(EX.s, EX.p, Literal("v"), EX.g)}


def test_dropped_graph_keeps_blank_node_named_graph_inside_it() -> None:
    doc = {
        "@id": "@foo",
        "@graph": [
            {
                "@id": "_:g",
                str(EX.label): "dropped",
                "@graph": [{"@id": str(EX.s), str(EX.p): "v"}],
            }
        ],
    }
    quads = _parse_dataset(doc)
    assert len(quads) == 1
    (s, p, o, g) = next(iter(quads))
    assert (s, p, o) == (EX.s, EX.p, Literal("v"))
    assert isinstance(g, BNode)


def test_dropped_graph_keeps_named_graph_when_parsing_to_plain_graph() -> None:
    doc = {
        "@id": "@foo",
        "@graph": [
            {"@id": str(EX.dropped), str(EX.p): "ignored"},
            INNER_GRAPH,
        ],
    }
    g = Graph()
    to_rdf(doc, g)
    assert set(g) == {(EX.s, EX.p, Literal("v"))}


def test_keyword_list_member_keeps_an_empty_cell() -> None:
    # List to RDF Conversion gives the member a cell and adds rdf:first
    # "unless object is null" (JSON-LD 1.1 API, section 8.3.2, step 3.3).
    doc = {"@context": CONTEXT, "@id": "s", "p": {"@list": ["a", {"@id": "@foo"}, "b"]}}
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    cells = [g.value(BASE.s, EX.p)]
    while cells[-1] != RDF.nil and len(cells) < 5:
        assert len(set(g.objects(cells[-1], RDF.rest))) == 1
        cells.append(g.value(cells[-1], RDF.rest))
    assert [g.value(c, RDF.first) for c in cells[:-1]] == [
        Literal("a"),
        None,
        Literal("b"),
    ]
    assert cells[-1] == RDF.nil


@pytest.mark.parametrize("skolemize", [False, True])
def test_compact_iri_with_blank_node_prefix_shares_blank_node(skolemize: bool) -> None:
    doc = {
        "@context": {
            "b": "_:",
            "p": {"@id": "http://example.org/p", "@type": "@id"},
        },
        "@graph": [
            {"@id": "http://example.org/s", "p": "b:o"},
            {"@id": "_:o", "http://example.org/q": "found"},
        ],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld", skolemize=skolemize)
    (obj,) = g.objects(URIRef("http://example.org/s"), URIRef("http://example.org/p"))
    if not skolemize:
        assert isinstance(obj, BNode)
    assert list(g.objects(obj, URIRef("http://example.org/q"))) == [Literal("found")]


@pytest.mark.parametrize(
    ("context", "prop", "value"),
    [
        pytest.param(
            {"p": {"@id": "http://example.org/p", "@type": "@vocab"}},
            "p",
            "@foo",
            id="vocab-prop-keyword-form-no-vocab",
        ),
        pytest.param(
            {
                "@vocab": "http://vocab.example/",
                "p": {"@id": "http://example.org/p", "@type": "@vocab"},
            },
            "p",
            "@foo",
            id="vocab-prop-keyword-form-with-vocab",
        ),
        pytest.param(
            {"p": {"@id": "http://example.org/p", "@type": "@vocab"}},
            "p",
            "@type",
            id="vocab-prop-keyword-no-vocab",
        ),
        pytest.param(
            {
                "@vocab": "http://vocab.example/",
                "p": {"@id": "http://example.org/p", "@type": "@vocab"},
            },
            "p",
            "@type",
            id="vocab-prop-keyword-with-vocab",
        ),
        pytest.param(
            {
                "x": None,
                "p": {"@id": "http://example.org/p", "@type": "@vocab"},
            },
            "p",
            "x",
            id="vocab-prop-null-term",
        ),
        pytest.param(
            {"@vocab": "http://vocab.example/", "T": None},
            "@type",
            "T",
            id="node-type-null-term",
        ),
        pytest.param(
            {"@vocab": "http://vocab.example/"},
            "@type",
            "@foo",
            id="node-type-keyword-form",
        ),
        pytest.param(
            {"@vocab": "http://vocab.example/"},
            "@type",
            "@id",
            id="node-type-keyword",
        ),
    ],
)
def test_vocab_coercion_drops_keywords_keyword_forms_and_null_terms(
    context: dict[str, Any], prop: str, value: str
) -> None:
    """JSON-LD 1.1 API 5.3.2 step 2 and 5.2.2 steps 1, 2, 4, 5."""
    doc = {"@context": context, "@id": "http://example.org/s", prop: value}
    g = Graph().parse(
        data=json.dumps(doc), format="json-ld", base="http://example.org/doc"
    )
    assert len(g) == 0


def test_vocab_coercion_resolves_non_keyword_at_string() -> None:
    """'@1' is not keyword-shaped and resolves under @type: @vocab."""
    doc = {
        "@context": {"p": {"@id": "http://example.org/p", "@type": "@vocab"}},
        "@id": "http://example.org/s",
        "p": "@1",
    }
    g = Graph().parse(
        data=json.dumps(doc), format="json-ld", base="http://example.org/doc"
    )
    assert list(g) == [
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            URIRef("http://example.org/@1"),
        )
    ]
