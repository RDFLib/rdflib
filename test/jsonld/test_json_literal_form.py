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
