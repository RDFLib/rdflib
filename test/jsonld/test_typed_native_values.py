"""
Object to RDF Conversion (JSON-LD 1.1 Processing Algorithms and API, section
8.2.2) turns a native JSON value into a string before it applies a datatype: a
boolean into ``true`` or ``false`` (step 9); a number with a non-zero
fractional part or an absolute value of 10^21 or more, or any number under
``xsd:double``, into an ``xsd:double`` (step 10); and any other number into an
``xsd:integer`` (step 11). A double is written in the canonical form of section
8.6, such as ``2.5E0``, with the mantissa rounded to 15 digits after the
decimal point.

The parser built the literal from the Python value instead, so the value did
not follow the datatype: ``1`` under ``xsd:float`` was a literal ``"1"^^xsd:float``
whose value is the integer 1, and ``true`` under ``xsd:string`` held the Python
``True``. Such a literal differs from the same literal read from N-Triples or
Turtle, and code that relies on the value, such as pySHACL's ``sh:datatype``
check, rejects it.

The expected literals are those pyld 3.3.0 produces for the same documents,
read with rdflib's N-Triples parser.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from rdflib import XSD, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

NS = Namespace("http://example.org/ns/")
UNIT = "http://example.org/unit"

# (JSON value, datatype, the object pyld writes in N-Triples, type of the value)
TYPED_NATIVE_VALUES = [
    pytest.param(1, XSD.float, f'"1"^^<{XSD.float}>', float, id="integer-as-float"),
    pytest.param(
        2.5, XSD.float, f'"2.5E0"^^<{XSD.float}>', float, id="double-as-float"
    ),
    pytest.param(
        1, XSD.double, f'"1.0E0"^^<{XSD.double}>', float, id="integer-as-double"
    ),
    pytest.param(
        1.0, XSD.double, f'"1.0E0"^^<{XSD.double}>', float, id="whole-double-as-double"
    ),
    # Under xsd:double a whole number is still written as a double (step 10),
    # which keeps the sign of negative zero.
    pytest.param(
        -0.0,
        XSD.double,
        f'"-0.0E0"^^<{XSD.double}>',
        float,
        id="negative-zero-as-double",
    ),
    pytest.param(
        1, XSD.decimal, f'"1"^^<{XSD.decimal}>', Decimal, id="integer-as-decimal"
    ),
    pytest.param(True, XSD.string, f'"true"^^<{XSD.string}>', str, id="true-as-string"),
    pytest.param(
        False, XSD.string, f'"false"^^<{XSD.string}>', str, id="false-as-string"
    ),
    pytest.param(
        1, UNIT, f'"1"^^<{UNIT}>', type(None), id="integer-as-unknown-datatype"
    ),
    # Guards: these already had a value of the right type.
    pytest.param(1, XSD.integer, f'"1"^^<{XSD.integer}>', int, id="integer-as-integer"),
    pytest.param(
        1.0, XSD.integer, f'"1"^^<{XSD.integer}>', int, id="whole-double-as-integer"
    ),
    pytest.param(
        7,
        XSD.nonNegativeInteger,
        f'"7"^^<{XSD.nonNegativeInteger}>',
        int,
        id="integer-as-nonNegativeInteger",
    ),
    pytest.param(
        True, XSD.boolean, f'"true"^^<{XSD.boolean}>', bool, id="true-as-boolean"
    ),
    pytest.param("1", XSD.float, f'"1"^^<{XSD.float}>', float, id="string-as-float"),
    # Under a datatype whose value is not a double, the canonical form of the
    # double shows (section 8.6).
    pytest.param(
        1.5, XSD.string, f'"1.5E0"^^<{XSD.string}>', str, id="double-as-string"
    ),
    pytest.param(
        0.1, XSD.string, f'"1.0E-1"^^<{XSD.string}>', str, id="small-double-as-string"
    ),
    pytest.param(
        123456.789,
        XSD.string,
        f'"1.23456789E5"^^<{XSD.string}>',
        str,
        id="large-double-as-string",
    ),
    pytest.param(
        -2.5e-7, XSD.string, f'"-2.5E-7"^^<{XSD.string}>', str, id="negative-double"
    ),
    pytest.param(
        2.5, UNIT, f'"2.5E0"^^<{UNIT}>', type(None), id="double-as-unknown-datatype"
    ),
    # W3C toRdf/0035: an ill-typed integer, whose value is None.
    pytest.param(
        9.9,
        XSD.integer,
        f'"9.9E0"^^<{XSD.integer}>',
        type(None),
        id="double-as-integer",
    ),
    # The mantissa is rounded to 15 digits after the decimal point.
    pytest.param(
        0.1 + 0.2,
        XSD.string,
        f'"3.0E-1"^^<{XSD.string}>',
        str,
        id="rounded-double-as-string",
    ),
    pytest.param(
        0.1 + 0.2,
        XSD.double,
        f'"3.0E-1"^^<{XSD.double}>',
        float,
        id="rounded-double-as-double",
    ),
    # Rounded to 15 digits, the largest double is beyond the range of a double.
    pytest.param(
        1.7976931348623157e308,
        XSD.string,
        f'"1.797693134862316E308"^^<{XSD.string}>',
        str,
        id="largest-double-as-string",
    ),
]


def _from_ntriples(obj: str) -> Literal:
    (o,) = Graph().parse(data=f"<{NS.s}> <{NS.p}> {obj} .", format="nt").objects()
    assert isinstance(o, Literal)
    return o


def _parse(doc: dict[str, Any]) -> Graph:
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    return g


def _object(g: Graph) -> Literal:
    (o,) = g.objects(NS.s, NS.p)
    assert isinstance(o, Literal)
    return o


@pytest.mark.parametrize(
    ("value", "datatype", "expected", "python_type"), TYPED_NATIVE_VALUES
)
def test_a_value_under_a_datatype_term_is_the_literal_of_its_lexical_form(
    value: Any, datatype: URIRef, expected: str, python_type: type
) -> None:
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@type": str(datatype)}},
        "@id": str(NS.s),
        "p": value,
    }

    parsed = _object(_parse(doc))

    assert parsed == _from_ntriples(expected)
    assert type(parsed.value) is python_type


@pytest.mark.parametrize(
    ("value", "datatype", "expected", "python_type"), TYPED_NATIVE_VALUES
)
def test_a_typed_value_object_is_the_literal_of_its_lexical_form(
    value: Any, datatype: URIRef, expected: str, python_type: type
) -> None:
    doc = {"@id": str(NS.s), str(NS.p): {"@value": value, "@type": str(datatype)}}

    parsed = _object(_parse(doc))

    assert parsed == _from_ntriples(expected)
    assert type(parsed.value) is python_type


@pytest.mark.parametrize(
    ("value", "datatype", "expected", "python_type"), TYPED_NATIVE_VALUES
)
def test_a_value_in_a_list_under_a_datatype_term_is_the_literal_of_its_lexical_form(
    value: Any, datatype: URIRef, expected: str, python_type: type
) -> None:
    doc = {
        "@context": {
            "p": {"@id": str(NS.p), "@type": str(datatype), "@container": "@list"}
        },
        "@id": str(NS.s),
        "p": [value],
    }
    g = _parse(doc)

    (head,) = g.objects(NS.s, NS.p)
    (parsed,) = Collection(g, head)

    assert isinstance(parsed, Literal)
    assert parsed == _from_ntriples(expected)
    assert type(parsed.value) is python_type


def test_a_number_of_10_to_the_21_or_more_is_written_as_a_double_under_any_datatype() -> (
    None
):
    """Step 10 applies whatever the datatype, so the integer literal is ill-typed, as in pyld."""
    doc = {
        "@context": {"p": {"@id": str(NS.p), "@type": str(XSD.integer)}},
        "@id": str(NS.s),
        "p": 10**21,
    }

    parsed = _object(_parse(doc))

    assert parsed == _from_ntriples(f'"1.0E21"^^<{XSD.integer}>')
    assert parsed.ill_typed


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(5.3, '"5.3E0"', id="double"),  # W3C toRdf/0022
        pytest.param(0.1 + 0.2, '"3.0E-1"', id="rounded"),
        pytest.param(1e21, '"1.0E21"', id="large"),
    ],
)
def test_a_double_without_a_datatype_is_the_literal_it_is_with_xsd_double(
    value: float, expected: str
) -> None:
    """JSON-LD gives a number the same triple with or without ``xsd:double``."""
    untyped = _object(_parse({"@id": str(NS.s), str(NS.p): value}))
    typed = _object(
        _parse(
            {"@id": str(NS.s), str(NS.p): {"@value": value, "@type": str(XSD.double)}}
        )
    )

    assert untyped == typed == _from_ntriples(f"{expected}^^<{XSD.double}>")


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(1.2345678901234567, id="17-digits"),
        pytest.param(0.1 + 0.2, id="sum"),
        pytest.param(2.2250738585072014e-308, id="least-normal"),
        pytest.param(1.7976931348623157e308, id="max"),
        pytest.param(-1.7976931348623157e308, id="min"),
        pytest.param(5e-324, id="least-subnormal"),
        pytest.param(0.1, id="short"),
        pytest.param(1e21, id="large"),
    ],
)
@pytest.mark.parametrize(
    "options",
    [
        pytest.param({"context": {"p": str(NS.p)}}, id="context"),
        pytest.param({"use_native_types": True}, id="native"),
    ],
)
def test_a_written_double_reads_back_as_itself(
    value: float, options: dict[str, Any]
) -> None:
    """The reader rounds a native number to 16 digits, so a double that needs
    17 is written as a string."""
    graph = Graph()
    graph.add((NS.s, NS.p, Literal(value)))

    parsed = _object(_parse(json.loads(graph.serialize(format="json-ld", **options))))

    assert parsed == Literal(value)
