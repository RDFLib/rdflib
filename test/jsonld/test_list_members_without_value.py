"""
A JSON-LD list member that expansion drops gets no cell in the RDF list.

JSON-LD 1.1 expansion turns ``{"@value": null}`` (step 15.3) and a map with
only ``@language`` (step 18) into null and drops it from the array (step 5.2.3),
so the list has one cell per remaining member. The tests guard against
self-links and stray cells without ``rdf:first`` when a member is dropped.

A member that expansion keeps but that gives no RDF term, such as a language tag
with a space or a relative IRI with no base, still gets a cell, without
``rdf:first`` (List to RDF Conversion, 8.3.2 step 3.3).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.compare import isomorphic

NS = Namespace("http://example.org/ns/")
NULL = {"@value": None}
LANGUAGE_ONLY = {"@language": "en"}


def _list_graph(members: list[Any]) -> Graph:
    expected = Graph()
    head = BNode()
    Collection(expected, head, [Literal(m) for m in members])
    expected.add((NS.s, NS.p, head))
    return expected


def _parse_list_object(members: list[Any], context: Any = None) -> Graph:
    doc = {"@id": str(NS.s), str(NS.p): {"@list": members}}
    if context is not None:
        doc["@context"] = context
    return Graph().parse(data=json.dumps(doc), format="json-ld")


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ([1, NULL, 2], [1, 2]),
        ([1, NULL], [1]),
        ([NULL, 1], [1]),
        ([1, NULL, NULL, 2, NULL], [1, 2]),
        ([1, LANGUAGE_ONLY, 2], [1, 2]),
    ],
    ids=["middle", "last", "first", "several", "language-only"],
)
@pytest.mark.parametrize("form", ["list-object", "list-term"])
def test_a_member_without_value_gets_no_list_cell(
    members: list[Any], expected: list[Any], form: str
) -> None:
    if form == "list-object":
        g = _parse_list_object(members)
    else:
        doc = {
            "@context": {"p": {"@id": str(NS.p), "@container": "@list"}},
            "@id": str(NS.s),
            "p": members,
        }
        g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert isomorphic(g, _list_graph(expected))


@pytest.mark.parametrize(
    "members", [[NULL], [LANGUAGE_ONLY], [NULL, LANGUAGE_ONLY]], ids=str
)
def test_a_list_of_dropped_members_is_rdf_nil(members: list[Any]) -> None:
    assert set(_parse_list_object(members)) == {(NS.s, NS.p, RDF.nil)}


IGNORED_KEY_MEMBERS = [
    pytest.param({"ignored": None}, {"@language": "en", "ignored": "x"}, id="null"),
    pytest.param(None, {"@language": "en", "ignored": "x"}, id="undefined"),
    pytest.param(None, {"@language": "en", "@ignoreMe": "x"}, id="keyword-form"),
    pytest.param(
        {"@vocab": str(NS)},
        {"@context": {"ignored": None}, "@language": "en", "ignored": "x"},
        id="local-context",
    ),
]


@pytest.mark.parametrize(("context", "member"), IGNORED_KEY_MEMBERS)
def test_a_member_with_only_language_after_ignored_keys_gets_no_cell(
    context: Any, member: dict[str, Any]
) -> None:
    # Expansion drops keys that expand to no IRI (step 13.3) before step 18.
    assert set(_parse_list_object([member], context)) == {(NS.s, NS.p, RDF.nil)}
    g = _parse_list_object(["a", member, "b"], context)
    assert isomorphic(g, _list_graph(["a", "b"]))


@pytest.mark.parametrize(
    ("members", "context", "first", "last"),
    [
        (
            [1, {"@value": "x", "@language": "en US"}, 2],
            None,
            Literal(1),
            Literal(2),
        ),
        (
            [{"@id": str(NS.a)}, {"@id": "relative"}, {"@id": str(NS.b)}],
            {"@base": None},
            NS.a,
            NS.b,
        ),
    ],
    ids=["language-tag-with-space", "relative-iri-without-base"],
)
def test_a_member_without_rdf_term_keeps_its_cell(
    members: list[Any], context: Any, first: Any, last: Any
) -> None:
    c1, c2, c3 = BNode(), BNode(), BNode()
    expected = Graph()
    for triple in [
        (NS.s, NS.p, c1),
        (c1, RDF.first, first),
        (c1, RDF.rest, c2),
        (c2, RDF.rest, c3),
        (c3, RDF.first, last),
        (c3, RDF.rest, RDF.nil),
    ]:
        expected.add(triple)
    assert isomorphic(_parse_list_object(members, context), expected)


@pytest.mark.parametrize(
    "member",
    [
        {"@language": "en", "@index": "i"},
        {"@language": "en", "@direction": "ltr"},
    ],
    ids=["index", "direction"],
)
def test_a_kept_keyword_keeps_the_member_cell(member: dict[str, Any]) -> None:
    # Step 13.3 keeps every keyword, so step 18 does not make the member null.
    g = _parse_list_object([1, member, 2], {"@version": 1.1})
    cells: list[Any] = []
    cell = g.value(NS.s, NS.p)
    while cell != RDF.nil and len(cells) < 4:
        cells.append(cell)
        assert len(list(g.objects(cell, RDF.rest))) == 1
        cell = g.value(cell, RDF.rest)
    assert len(cells) == 3
    assert g.value(cells[0], RDF.first) == Literal(1)
    assert g.value(cells[2], RDF.first) == Literal(2)


def test_direction_is_dropped_in_json_ld_1_0() -> None:
    # Step 13.4.9.1 drops @direction in JSON-LD 1.0, so the member is null.
    member = {"@language": "en", "@direction": "ltr"}
    doc = {"@id": str(NS.s), str(NS.p): {"@list": [1, member, 2]}}
    g = Graph().parse(data=json.dumps(doc), format="json-ld", version=1.0)
    expected = Graph()
    c1, c2 = BNode(), BNode()
    for triple in [
        (NS.s, NS.p, c1),
        (c1, RDF.first, Literal(1)),
        (c1, RDF.rest, c2),
        (c2, RDF.first, Literal(2)),
        (c2, RDF.rest, RDF.nil),
    ]:
        expected.add(triple)
    assert isomorphic(g, expected)


@pytest.mark.parametrize(
    ("doc", "version"),
    [
        pytest.param(
            {
                "@context": {"ex": "http://example.org/"},
                "@id": "ex:s",
                "ex:p": {"@list": [{"@language": "en", "ex:q": None}, "ok"]},
            },
            None,
            id="null-property-beside-language",
        ),
        pytest.param(
            {
                "@context": {"ex": "http://example.org/", "dir": "@direction"},
                "@id": "ex:s",
                "ex:p": {"@list": [{"@language": "en", "dir": "ltr"}, "ok"]},
            },
            1.0,
            id="direction-alias-in-v10",
        ),
        pytest.param(
            {
                "@context": {"ex": "http://example.org/"},
                "@id": "ex:s",
                "ex:p": {
                    "@list": [
                        {"@context": None, "@language": "en", "@direction": "ltr"},
                        "ok",
                    ]
                },
            },
            1.0,
            id="null-context-preserves-v10",
        ),
        pytest.param(
            {
                "@context": {"ex": "http://example.org/"},
                "@id": "ex:s",
                "ex:p": {
                    "@list": [
                        {"@language": "en", "http://example.org/q": {"@value": None}},
                        "ok",
                    ]
                },
            },
            None,
            id="nested-null-property-in-language-only-member",
        ),
    ],
)
def test_dropped_list_member_edge_cases_create_no_empty_cell(
    doc: dict[str, Any], version: float | None
) -> None:
    kwargs: dict[str, Any] = {"version": version} if version is not None else {}
    g = Graph().parse(data=json.dumps(doc), format="json-ld", **kwargs)
    expected = Graph().parse(
        data='@prefix ex: <http://example.org/> . ex:s ex:p ("ok") .', format="turtle"
    )
    assert isomorphic(g, expected)


@pytest.mark.parametrize("falsy_value", [0, False, ""])
def test_type_scoped_context_overrides_value_alias_for_falsy_values(
    falsy_value: Any,
) -> None:
    """A node's type-scoped context applies before checking @value aliases."""
    doc = {
        "@context": {
            "v": "@value",
            "T": {
                "@id": "http://example.org/T",
                "@context": {"v": "http://example.org/q"},
            },
        },
        "@id": "http://example.org/s",
        "@type": "T",
        "v": falsy_value,
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    expected = Graph()
    ex = Namespace("http://example.org/")
    expected.add((ex.s, RDF.type, ex.T))
    expected.add((ex.s, ex.q, Literal(falsy_value)))
    assert isomorphic(g, expected)


@pytest.mark.parametrize("empty", [False, True])
def test_skolemize_only_emitted_cells(
    monkeypatch: pytest.MonkeyPatch, empty: bool
) -> None:
    """List to RDF, 8.3.2 steps 1–3, creates one node per retained item."""
    from rdflib.plugins.parsers.jsonld import to_rdf

    minted: list[URIRef] = []

    def skolemize(self: BNode) -> URIRef:
        minted.append(URIRef(f"urn:cell:{len(minted)}"))
        return minted[-1]

    monkeypatch.setattr(BNode, "skolemize", skolemize)
    members: list[Any] = [NULL, {"@list": ["disabled"]}]
    if not empty:
        members.extend([0, {"@id": "relative"}, False])
    doc = {"@context": {"@base": None}, "@id": str(NS.s), str(NS.p): {"@list": members}}
    graph = Graph()
    to_rdf(doc, graph, skolemize=True, allow_lists_of_lists=False)
    if empty:
        assert set(graph) == {(NS.s, NS.p, RDF.nil)}
        assert minted == []
    else:
        head, middle, tail = minted
        assert set(graph) == {
            (NS.s, NS.p, head),
            (head, RDF.first, Literal(0)),
            (head, RDF.rest, middle),
            (middle, RDF.rest, tail),
            (tail, RDF.first, Literal(False)),
            (tail, RDF.rest, RDF.nil),
        }


def test_deeply_nested_lists_use_one_conversion_frame_per_level() -> None:
    from rdflib.plugins.parsers.jsonld import to_rdf

    value: Any = 0
    for _ in range(400):
        value = [value]
    graph = Graph()
    to_rdf(
        {
            "@context": {"p": {"@id": str(NS.p), "@container": "@list"}},
            "@id": str(NS.s),
            "p": value,
        },
        graph,
    )
    assert len(graph) == 801
    assert (None, RDF.first, Literal(0)) in graph


def test_plain_value_objects_skip_type_scope_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rdflib.plugins.shared.jsonld.context import Context

    original = Context._type_context_source
    looked_up = []

    def track(self: Context, node: Any) -> Any:
        looked_up.append(node)
        return original(self, node)

    monkeypatch.setattr(Context, "_type_context_source", track)
    graph = _parse_list_object(
        ["plain", {"@value": "explicit"}, {"@value": 0}, NULL, {"@value": False}],
        {"@language": "fr"},
    )
    head = graph.value(NS.s, NS.p)
    assert head is not None
    assert list(graph.items(head)) == [
        Literal("plain", lang="fr"),
        Literal("explicit"),
        Literal(0),
        Literal(False),
    ]
    assert not any(set(node) == {"@value"} for node in looked_up)
