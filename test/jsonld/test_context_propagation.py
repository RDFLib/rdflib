"""
A context with ``"@propagate": false`` applies to the node object it is
processed for and is reverted when a node object below it is entered
(JSON-LD 1.1, section 4.1.9). The Expansion Algorithm (JSON-LD 1.1 Processing
Algorithms and API, section 5.1.2) reverts to the previous context when it
enters a node object (step 7), and only then applies the property-scoped
context of the active property (step 8). Context Processing (section 4.1.2,
steps 2 and 3) records the previous context when ``@propagate`` is false, and
type-scoped contexts are processed with propagate set to false (Expansion,
step 11).

The parser reverted a property-scoped context with ``"@propagate": false``
already for the property's value, so the value's own entries were read
without it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rdflib import RDF, Graph, Literal, URIRef

EX = "https://example.org/"
FLOAT = URIRef(EX + "float")
VALUE = URIRef(EX + "value")


def _values(doc: dict[str, Any]) -> dict[URIRef, Literal]:
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    return {s: o for s, o in g.subject_objects(VALUE)}  # type: ignore[misc]


def _scoped(propagate: bool | None) -> dict[str, Any]:
    scoped: dict[str, Any] = {"value": {"@id": "ex:value", "@type": "ex:float"}}
    if propagate is not None:
        scoped["@propagate"] = propagate
    return scoped


def _forms(tmp_path: Path, scoped: dict[str, Any]) -> dict[str, Any]:
    """The ways to give the local context `scoped`: as a map, remote or in an array."""
    remote = tmp_path / "context.jsonld"
    remote.write_text(json.dumps({"@context": scoped}))
    url = remote.as_uri()
    return {"map": scoped, "remote": url, "array": [scoped], "remote array": [url]}


def _context(**terms: Any) -> dict[str, Any]:
    return {
        "@version": 1.1,
        "ex": EX,
        "value": {"@id": "ex:value"},
        "inner": {"@id": "ex:inner"},
        **terms,
    }


def _document(context: dict[str, Any], outer: dict[str, Any]) -> dict[str, Any]:
    outer = {"@id": "ex:outer", "value": "1.5", **outer}
    outer["inner"] = {"@id": "ex:inner-node", "value": "2.5"}
    return {"@context": context, "@id": "ex:top", "reading": outer}


@pytest.mark.parametrize(
    ("propagate", "inner_typed"),
    [(False, False), (True, True), (None, True)],
)
def test_property_scoped_context(propagate: bool | None, inner_typed: bool) -> None:
    context = _context(reading={"@id": "ex:reading", "@context": _scoped(propagate)})
    values = _values(_document(context, {}))
    assert values[URIRef(EX + "outer")] == Literal("1.5", datatype=FLOAT)
    assert values[URIRef(EX + "inner-node")] == (
        Literal("2.5", datatype=FLOAT) if inner_typed else Literal("2.5")
    )


@pytest.mark.parametrize(
    ("propagate", "inner_typed"),
    [(None, False), (False, False), (True, True)],
)
def test_type_scoped_context(propagate: bool | None, inner_typed: bool) -> None:
    context = _context(
        reading={"@id": "ex:reading"},
        Reading={"@id": "ex:Reading", "@context": _scoped(propagate)},
    )
    values = _values(_document(context, {"@type": "Reading"}))
    assert values[URIRef(EX + "outer")] == Literal("1.5", datatype=FLOAT)
    assert values[URIRef(EX + "inner-node")] == (
        Literal("2.5", datatype=FLOAT) if inner_typed else Literal("2.5")
    )


def test_embedded_context() -> None:
    context = _context(reading={"@id": "ex:reading"})
    values = _values(_document(context, {"@context": _scoped(False)}))
    assert values[URIRef(EX + "outer")] == Literal("1.5", datatype=FLOAT)
    assert values[URIRef(EX + "inner-node")] == Literal("2.5")


def test_property_scoped_context_below_a_type_scoped_context() -> None:
    """A type-scoped context is reverted first; the property-scoped one then applies."""
    context = _context(
        reading={"@id": "ex:reading"},
        Reading={
            "@id": "ex:Reading",
            "@context": {
                "inner": {"@id": "ex:inner", "@context": _scoped(False)},
                "value": {"@id": "ex:value", "@language": "en"},
            },
        },
    )
    doc = _document(context, {"@type": "Reading"})
    doc["reading"]["inner"]["inner"] = {"@id": "ex:deepest", "value": "3.5"}
    values = _values(doc)
    assert values[URIRef(EX + "outer")] == Literal("1.5", lang="en")
    assert values[URIRef(EX + "inner-node")] == Literal("2.5", datatype=FLOAT)
    assert values[URIRef(EX + "deepest")] == Literal("3.5")


@pytest.mark.parametrize("form", ["map", "remote", "array", "remote array"])
def test_property_scoped_context_forms(tmp_path: Path, form: str) -> None:
    """@propagate is read from a remote context and from the contexts of an array."""
    local = _forms(tmp_path, _scoped(False))[form]
    context = _context(reading={"@id": "ex:reading", "@context": local})
    values = _values(_document(context, {}))
    assert values[URIRef(EX + "outer")] == Literal("1.5", datatype=FLOAT)
    assert values[URIRef(EX + "inner-node")] == Literal("2.5")


@pytest.mark.parametrize(
    ("form", "inner_typed"),
    [("map", True), ("array", True), ("remote", False), ("remote array", False)],
)
def test_type_scoped_context_forms(
    tmp_path: Path, form: str, inner_typed: bool
) -> None:
    """
    "@propagate": true in a type-scoped context propagates it, but not from a
    remote context: Context Processing sets the previous context (step 3)
    before it processes the remote context (step 5.2.6).
    """
    local = _forms(tmp_path, _scoped(True))[form]
    context = _context(
        reading={"@id": "ex:reading"},
        Reading={"@id": "ex:Reading", "@context": local},
    )
    values = _values(_document(context, {"@type": "Reading"}))
    assert values[URIRef(EX + "outer")] == Literal("1.5", datatype=FLOAT)
    assert values[URIRef(EX + "inner-node")] == (
        Literal("2.5", datatype=FLOAT) if inner_typed else Literal("2.5")
    )


TYPED = {
    "@version": 1.1,
    "@vocab": EX,
    "@language": "en",
    "T": {"@id": "ex:T", "@context": {"@base": "http://typed.org/", "@language": "de"}},
    "ex": EX,
    "items": {"@id": "ex:items"},
    "listed": {"@id": "ex:items", "@container": "@list"},
    "p": {"@id": "ex:p", "@context": {"x": "ex:x"}},
}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # A list object reverts the type-scoped context (step 7), and the
        # reference inside keeps the context of the list.
        pytest.param(
            {"items": {"@list": [{"@id": "ref"}]}}, "https://example.org/ref", id="obj"
        ),
        # An array under an @list term is not a map, so it is not reverted.
        pytest.param({"listed": [{"@id": "ref"}]}, "http://typed.org/ref", id="term"),
    ],
)
def test_a_list_in_a_typed_node(body: dict[str, Any], expected: str) -> None:
    doc = {"@context": TYPED, "@id": "https://example.org/s", "@type": "T", **body}
    g = Graph().parse(data=json.dumps(doc), format="json-ld", base=EX)
    items = g.value(URIRef("https://example.org/s"), URIRef(EX + "items"))
    assert g.value(items, RDF.first) == URIRef(expected)


@pytest.mark.parametrize(
    "value", [{"name": "x"}, {"@list": [{"name": "x"}]}], ids=["node", "list"]
)
def test_a_property_scoped_context_in_a_typed_node(value: dict[str, Any]) -> None:
    """A map under a term with a scoped context reverts the type-scoped
    context before the term's context applies (steps 7 and 8)."""
    doc = {"@context": TYPED, "@id": "https://example.org/s", "@type": "T", "p": value}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(g.objects(None, URIRef(EX + "name"))) == {Literal("x", lang="en")}
