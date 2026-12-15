"""
A JSON-LD ``@json`` value becomes an rdf:JSON literal in the datatype's value
space (JSON-LD 1.1, section 10.2): numbers in the form of ECMAScript's
Number::toString (ECMA-262, section 7.1.12.1), which RFC 8785 also uses, and
keys sorted the way ECMAScript compares strings, by UTF-16 code unit.
"""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from rdflib import RDF, Graph, Literal
from rdflib.plugins.parsers.jsonld import to_rdf

CONTEXT = {"e": {"@id": "http://example.org/e", "@type": "@json"}}


def _json_literal(value: Any) -> Literal:
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    (parsed,) = g.objects()
    assert isinstance(parsed, Literal)
    return parsed


@pytest.mark.parametrize(
    ("number", "lexical"),
    [
        (0.0, "0"),
        (-0.0, "0"),
        (56.0, "56"),
        (-1.5, "-1.5"),
        (1e-5, "0.00001"),
        (1e-6, "0.000001"),
        (1e-7, "1e-7"),
        (-1.5e-10, "-1.5e-10"),
        (5e-324, "5e-324"),
        (1e20, "100000000000000000000"),
        (1e21, "1e+21"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
        (2**53, "9007199254740992"),
        (2**53 + 1, "9007199254740992"),
        (10**21, "1e+21"),
    ],
)
def test_a_number_takes_the_ecmascript_form(number: float, lexical: str) -> None:
    assert _json_literal([number]) == Literal(f"[{lexical}]", datatype=RDF.JSON)


def test_keys_are_sorted_by_utf16_code_unit() -> None:
    # U+1F600 is the surrogate pair D83D DE00, which sorts before U+E000.
    value = {"": 1, "\U0001f600": 2, "b": 3, "a": 4}

    assert _json_literal(value) == Literal(
        '{"a":4,"b":3,"\U0001f600":2,"":1}', datatype=RDF.JSON
    )


def test_a_deeply_nested_value_is_written() -> None:
    depth = 800
    value: Any = []
    for _ in range(depth):
        value = [value]

    assert _json_literal(value) == Literal(
        "[" * (depth + 1) + "]" * (depth + 1), datatype=RDF.JSON
    )


@pytest.mark.parametrize(
    "number",
    [
        pytest.param(10**400, id="integer-beyond-double-range"),
        pytest.param(math.nan, id="nan"),
        pytest.param(math.inf, id="infinity"),
        pytest.param(-math.inf, id="-infinity"),
    ],
)
def test_a_number_json_cant_write_is_rejected(number: float) -> None:
    # JSON has no NaN or Infinity, and JSON.parse reads 10**400 as Infinity.
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": [number]}
    with pytest.raises(ValueError):
        to_rdf(doc, Graph())


def _cyclic_list() -> list[Any]:
    value: list[Any] = [1]
    value.append(value)
    return value


def _cyclic_dict() -> dict[str, Any]:
    value: dict[str, Any] = {"a": 1}
    value["k"] = [value]
    return value


def _cyclic_tuple() -> tuple[Any, ...]:
    items: list[Any] = []
    outer = (items,)
    items.append(outer)
    return outer


def _cyclic_list_through_tuple() -> list[Any]:
    items: list[Any] = []
    items.append((items,))
    return items


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(_cyclic_list(), id="list"),
        pytest.param(_cyclic_dict(), id="dict"),
        pytest.param(_cyclic_tuple(), id="tuple-via-list"),
        pytest.param(_cyclic_list_through_tuple(), id="list-via-tuple"),
    ],
)
def test_a_value_that_contains_itself_is_rejected(value: Any) -> None:
    # Only a Python object can contain itself; json.dumps and pyld reject it.
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    with pytest.raises(ValueError, match="Circular reference"):
        to_rdf(doc, Graph())


@pytest.mark.parametrize("container", [list, tuple])
def test_a_value_used_twice_is_written_twice(container: type[Any]) -> None:
    shared = container([1])
    doc = {
        "@context": CONTEXT,
        "@id": "http://example.org/s",
        "e": container([shared, shared]),
    }
    (parsed,) = to_rdf(doc, Graph()).objects()

    assert parsed == Literal("[[1],[1]]", datatype=RDF.JSON)


def test_a_lone_surrogate_key_is_sorted_by_its_code_unit() -> None:
    # Pass as a Python dict so orjson's strict UTF-8 decoder doesn't reject the
    # lone surrogate before _json_lexical sorts the keys.
    value = {"\ue000": 1, "\ud800": 2, "a": 3}
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (parsed,) = to_rdf(doc, Graph()).objects()

    assert parsed == Literal('{"a":3,"\\ud800":2,"\ue000":1}', datatype=RDF.JSON)


@pytest.mark.parametrize(
    ("value", "lexical"),
    [
        pytest.param((0.0, 1e20), "[0,100000000000000000000]", id="tuple"),
        pytest.param([(0.0, 1e20)], "[[0,100000000000000000000]]", id="nested"),
    ],
)
def test_a_tuple_is_written_as_an_array(value: Any, lexical: str) -> None:
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (parsed,) = to_rdf(doc, Graph()).objects()

    assert parsed == Literal(lexical, datatype=RDF.JSON)


def test_deeply_nested_tuples_are_written() -> None:
    depth = 200
    value: Any = ()
    for _ in range(depth):
        value = (value,)
    expected = Literal("[" * (depth + 1) + "]" * (depth + 1), datatype=RDF.JSON)

    coerced_doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (coerced,) = to_rdf(coerced_doc, Graph()).objects()
    assert coerced == expected

    explicit_doc = {
        "@id": "http://example.org/s",
        "http://example.org/e": {"@value": value, "@type": "@json"},
    }
    (explicit,) = to_rdf(explicit_doc, Graph()).objects()
    assert explicit == expected


def test_direct_python_non_string_json_keys_match_json_dumps() -> None:
    value: dict[Any, Any] = {None: "missing", True: 1, False: 0, "m": 2}
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (parsed,) = to_rdf(doc, Graph()).objects()

    assert parsed == Literal(
        '{"false":0,"m":2,"null":"missing","true":1}', datatype=RDF.JSON
    )


def test_direct_python_unsupported_json_key_raises_type_error() -> None:
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": {(1, 2): "x"}}
    with pytest.raises(TypeError):
        to_rdf(doc, Graph())


def test_python_numeric_keys_use_json_spelling() -> None:
    class Number(int):
        def __str__(self) -> str:
            return "custom"

    value = {Number(2): 1, math.inf: 2, math.nan: 3}
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (parsed,) = to_rdf(doc, Graph()).objects()
    assert parsed == Literal('{"2":1,"Infinity":2,"NaN":3}', datatype=RDF.JSON)


def test_flat_array_escapes_surrogates_and_preserves_unicode() -> None:
    value = [True, None, "\udfff", "\U0001f600", 2**53]
    doc = {"@context": CONTEXT, "@id": "http://example.org/s", "e": value}
    (parsed,) = to_rdf(doc, Graph()).objects()
    assert parsed == Literal(
        '[true,null,"\\udfff","\U0001f600",9007199254740992]', datatype=RDF.JSON
    )


def test_nested_arrays_use_canonical_numbers() -> None:
    value = [[True, False, None, "a", 0], [2**53 + 1, -0.0, 1e-7]]
    assert _json_literal(value) == Literal(
        '[[true,false,null,"a",0],[9007199254740992,0,1e-7]]', datatype=RDF.JSON
    )
