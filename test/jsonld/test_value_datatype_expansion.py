"""
The Expansion Algorithm (JSON-LD 1.1 Processing Algorithms and API, step
13.4.4.4) IRI-expands the ``@type`` of a value object against ``@vocab`` and,
without one, against the base IRI. IRI Expansion keeps a keyword as it is and
turns any other string of the keyword form into null (section 5.2.2, steps 1
and 2). A value object whose ``@type`` is then not an IRI, such as a keyword
other than ``@json``, is an "invalid typed value" error (Expansion Algorithm,
step 15.5).

Without ``@vocab``, the parser dropped a relative datatype: ``{"@value": "1",
"@type": "x"}`` was the literal ``"1"``, and a number such as ``1.0`` became
an ``xsd:double``. The expected literals and errors are those pyld 3.3.0
gives for the same documents.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.plugins.shared.jsonld import errors
from rdflib.plugins.shared.jsonld.errors import JSONLDException
from rdflib.term import Node

BASE = "http://example.org/base/doc"
S = URIRef("http://example.org/s")
P = URIRef("http://example.org/p")
VOCAB = {"@vocab": "http://example.org/vocab#"}


def _objects(value: dict[str, Any], context: dict[str, Any] | None = None) -> set[Node]:
    data: dict[str, Any] = {"@id": str(S), str(P): value}
    if context is not None:
        data["@context"] = context
    g = Graph().parse(data=json.dumps(data), format="json-ld", base=BASE)
    return set(g.objects(S, P))


@pytest.mark.parametrize(
    ("value", "datatype", "expected"),
    [
        ("1", "x", Literal("1", datatype="http://example.org/base/x")),
        ("1", "/x", Literal("1", datatype="http://example.org/x")),
        ("1", "?q", Literal("1", datatype="http://example.org/base/doc?q")),
        ("1", "#f", Literal("1", datatype="http://example.org/base/doc#f")),
        ("1", "", Literal("1", datatype=BASE)),
        ("1", "@", Literal("1", datatype="http://example.org/base/@")),
        (1, "x", Literal("1", datatype="http://example.org/base/x")),
        (1.5, "x", Literal("1.5E0", datatype="http://example.org/base/x")),
        (True, "x", Literal("true", datatype="http://example.org/base/x")),
    ],
    ids=["x", "/x", "?q", "#f", "empty", "at-sign", "integer", "double", "boolean"],
)
def test_a_relative_datatype_resolves_against_the_base(
    value: Any, datatype: str, expected: Literal
) -> None:
    assert _objects({"@value": value, "@type": datatype}) == {expected}


def test_a_relative_datatype_expands_against_vocab_before_the_base() -> None:
    assert _objects({"@value": "1", "@type": "x"}, VOCAB) == {
        Literal("1", datatype="http://example.org/vocab#x")
    }


@pytest.mark.parametrize("datatype", ["@foo.bar", "@1", "@a-b", "@é"])
@pytest.mark.parametrize(
    "context",
    [VOCAB, {**VOCAB, "@base": None}],
    ids=["vocab", "vocab-without-base"],
)
def test_a_non_keyword_at_datatype_expands_against_vocab_before_the_base(
    datatype: str, context: dict[str, Any]
) -> None:
    assert _objects({"@value": "1", "@type": datatype}, context) == {
        Literal("1", datatype=f"http://example.org/vocab#{datatype}")
    }


@pytest.mark.parametrize("datatype", ["@foo.bar", "@1", "@a-b"])
def test_a_non_keyword_at_datatype_resolves_against_the_base_without_vocab(
    datatype: str,
) -> None:
    assert _objects({"@value": "1", "@type": datatype}) == {
        Literal("1", datatype=f"http://example.org/base/{datatype}")
    }
    with pytest.raises(JSONLDException, match="invalid typed value"):
        _objects({"@value": "1", "@type": datatype}, {"@base": None})


def test_a_non_keyword_at_term_as_datatype_uses_its_definition() -> None:
    assert _objects(
        {"@value": "1", "@type": "@foo.bar"},
        {"@foo.bar": "http://example.org/dt"},
    ) == {Literal("1", datatype="http://example.org/dt")}
    assert _objects(
        {"@value": "1", "@type": "@foo.bar"},
        {**VOCAB, "@foo.bar": None},
    ) == {Literal("1", datatype=XSD.string)}
    assert _objects(
        {"@value": "1", "@type": "@foo.bar:dt"},
        {"@foo.bar": "http://example.org/ns/"},
    ) == {Literal("1", datatype="http://example.org/ns/dt")}


@pytest.mark.parametrize(
    ("value", "datatype"),
    [("a", "nodt"), (1.0, "nodt"), ("a", ""), ("a", "#f:g")],
    ids=["string", "double", "empty", "colon-in-fragment"],
)
def test_a_value_with_a_relative_datatype_and_no_base_is_an_error(
    value: Any, datatype: str
) -> None:
    with pytest.raises(JSONLDException, match="invalid typed value"):
        _objects({"@value": value, "@type": datatype}, {"@base": None})


@pytest.mark.parametrize(
    ("value", "datatype", "context"),
    [
        ("v", "@id", None),
        ("v", "@id", VOCAB),
        ("v", "@vocab", None),
        ("v", "@none", None),
        ("v", "@type", None),
        ("v", "id", {"id": "@id"}),
        (1.0, "@id", None),
        ("v", "_:b", None),
        ("v", ["http://example.org/dt"], None),
    ],
    ids=[
        "id",
        "id-with-vocab",
        "vocab",
        "none",
        "type",
        "alias-of-id",
        "double",
        "blank-node",
        "array",
    ],
)
def test_a_value_whose_datatype_is_no_iri_is_an_error(
    value: Any, datatype: Any, context: dict[str, Any] | None
) -> None:
    with pytest.raises(JSONLDException, match="invalid typed value"):
        _objects({"@value": value, "@type": datatype}, context)


def test_json_is_the_keyword_a_value_may_have_as_datatype() -> None:
    assert _objects({"@value": "v", "@type": "@json"}) == {
        Literal('"v"', datatype=RDF.JSON)
    }


def test_a_null_value_with_a_keyword_datatype_gives_no_triple() -> None:
    # Expansion step 15.3 drops a null @value before step 15.5 checks @type.
    assert _objects({"@value": None, "@type": "@id"}) == set()


@pytest.mark.parametrize(
    ("value", "context", "expected"),
    [
        ("1", None, Literal("1", datatype=XSD.string)),
        (1, None, Literal("1", datatype=XSD.integer)),
        (True, None, Literal("true", datatype=XSD.boolean)),
        (1, VOCAB, Literal("1", datatype=XSD.integer)),
    ],
    ids=["string", "integer", "boolean", "integer-with-vocab"],
)
def test_a_datatype_of_the_keyword_form_is_ignored(
    value: Any, context: dict[str, Any] | None, expected: Literal
) -> None:
    assert _objects({"@value": value, "@type": "@foo"}, context) == {expected}


@pytest.mark.parametrize(
    "context", [{"t": None}, {**VOCAB, "t": None}], ids=["no-vocab", "vocab"]
)
def test_a_term_defined_as_null_as_datatype_is_ignored(
    context: dict[str, Any],
) -> None:
    assert _objects({"@value": 1, "@type": "t"}, context) == {
        Literal("1", datatype=XSD.integer)
    }


def test_a_relative_type_mapping_is_not_resolved_against_the_base() -> None:
    # Create Term Definition expands a type mapping without the base (step
    # 12.2), so pyld rejects it as an invalid type mapping; here the value
    # stays untyped, as before.
    data = {"@context": {"p": {"@id": str(P), "@type": "dt"}}, "@id": str(S), "p": "v"}
    g = Graph().parse(data=json.dumps(data), format="json-ld", base=BASE)
    assert set(g.objects(S, P)) == {Literal("v")}


@pytest.mark.parametrize(
    ("context", "expected_datatype"),
    [
        pytest.param({"@vocab": "http://v/"}, "http://v/@foo", id="vocab-v10"),
        pytest.param({"@foo": "http://ex/T"}, "http://ex/T", id="term-v10"),
    ],
)
def test_v10_keyword_shaped_datatype_keeps_its_iri(
    context: dict[str, Any], expected_datatype: str
) -> None:
    """Keyword-shaped non-keyword strings are only ignored in JSON-LD 1.1."""
    doc = {
        "@context": context,
        "@id": "http://ex/s",
        "http://ex/p": {"@value": "v", "@type": "@foo"},
    }
    g = Graph().parse(
        data=json.dumps(doc), format="json-ld", base="http://ex/", version=1.0
    )
    assert list(g) == [
        (
            URIRef("http://ex/s"),
            URIRef("http://ex/p"),
            Literal("v", datatype=URIRef(expected_datatype)),
        )
    ]


@pytest.mark.parametrize(
    "bad_type",
    [
        pytest.param({"@id": "http://example.org/dt"}, id="map"),
        pytest.param(123, id="int"),
        pytest.param(True, id="true"),
        pytest.param(0, id="zero"),
        pytest.param(False, id="bool"),
        pytest.param(["http://ex/A", 123], id="mixed-list"),
    ],
)
def test_non_string_value_type_raises_invalid_typed_value(bad_type: Any) -> None:
    """JSON-LD 1.1 API 5.1.2 steps 13.4.4.1 & 15.5."""
    doc = {
        "@id": "http://ex/s",
        "http://ex/p": {"@value": "v", "@type": bad_type},
    }
    with pytest.raises(errors.JSONLDException, match="^invalid typed value$"):
        Graph().parse(data=json.dumps(doc), format="json-ld")


def test_invalid_typed_value_errors_do_not_share_tracebacks() -> None:
    doc = {
        "@id": "http://ex/s",
        "http://ex/p": {"@value": "v", "@type": "@id"},
    }
    with pytest.raises(errors.JSONLDException, match="^invalid typed value$") as first:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    with pytest.raises(errors.JSONLDException, match="^invalid typed value$") as second:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    assert first.value is not second.value
