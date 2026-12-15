"""
JSON-LD text reads to the same RDF whether orjson is installed or not.

The parser read JSON with orjson when it was installed, and orjson reads an
integer outside 64 bits as a float. JSON-LD gives a number with no fractional
part and an absolute value below 10^21 the canonical lexical form of an
``xsd:integer`` (JSON-LD 1.1 Processing Algorithms and API, section 8.6), so
the float gave a rounded or wrong value. JSON-LD text is now read with the
json module. ``NaN`` and ``Infinity`` are not JSON (RFC 8259, section 6), and
JSON-LD holds a number as a long or a finite double, so both are rejected,
as is a number beyond the double range.
"""

from __future__ import annotations

import json
from io import StringIO

import pytest

from rdflib import RDF, XSD, Graph, Literal, Namespace
from rdflib.parser import FileInputSource
from rdflib.plugins.parsers import jsonld as jsonld_parser
from rdflib.plugins.shared.jsonld import util

EX = Namespace("http://example.org/")

JSON_WRITERS = [
    pytest.param(
        True,
        id="orjson",
        marks=pytest.mark.skipif(not util._HAS_ORJSON, reason="needs orjson"),
    ),
    pytest.param(False, id="json"),
]


@pytest.fixture(params=JSON_WRITERS)
def json_writer(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write rdf:JSON literals with orjson or with the json module.

    JSON text is always read with the json module, so only this writer
    depends on orjson.
    """
    monkeypatch.setattr(jsonld_parser, "_HAS_ORJSON", request.param)


def _doc(value: str) -> str:
    return '{"@id": "%s", "%s": %s}' % (EX.s, EX.p, value)


def _parse(value: str, as_bytes: bool = False) -> Literal:
    text = _doc(value)
    g = Graph().parse(data=text.encode() if as_bytes else text, format="json-ld")
    (parsed,) = g.objects()
    assert isinstance(parsed, Literal)
    return parsed


@pytest.mark.parametrize("as_bytes", [False, True], ids=["str", "bytes"])
@pytest.mark.parametrize(
    "number",
    [
        pytest.param("999999999999999999999", id="below-10^21"),
        pytest.param("18446744073709551617", id="beyond-unsigned-64-bits"),
        pytest.param("-9223372036854775809", id="beyond-signed-64-bits"),
        pytest.param("-9223372036854775808", id="signed-64-bit-minimum"),
    ],
)
def test_an_integer_keeps_its_digits(number: str, as_bytes: bool) -> None:
    assert _parse(number, as_bytes) == Literal(number, datatype=XSD.integer)


def test_a_large_integer_keeps_its_digits_under_another_datatype() -> None:
    parsed = _parse('{"@value": 999999999999999999999, "@type": "%s"}' % XSD.string)

    assert parsed == Literal("999999999999999999999", datatype=XSD.string)


def test_a_text_stream_is_read() -> None:
    g = Graph().parse(
        source=FileInputSource(StringIO(_doc("999999999999999999999"))),
        format="json-ld",
    )

    assert list(g.objects()) == [Literal(999999999999999999999)]


def test_a_script_element_keeps_a_large_integer() -> None:
    parser = util.HTMLJSONParser()
    parser.feed(
        '<script type="application/ld+json">{"n": 18446744073709551617}</script>'
    )

    assert parser.get_json() == [{"n": 18446744073709551617}]


@pytest.mark.usefixtures("json_writer")
@pytest.mark.parametrize("as_dict", [False, True], ids=["text", "dict"])
def test_a_json_literal_takes_a_large_integer(as_dict: bool) -> None:
    """The JSON value is kept; its canonical form (RFC 8785) is not tested."""
    text = _doc('{"@value": {"n": 18446744073709551617}, "@type": "@json"}')
    g = Graph()
    if as_dict:
        jsonld_parser.to_rdf(json.loads(text), g)
    else:
        g.parse(data=text, format="json-ld")

    (parsed,) = g.objects()
    assert isinstance(parsed, Literal)
    assert parsed.datatype == RDF.JSON
    assert json.loads(str(parsed), parse_int=float) == {"n": 18446744073709551617.0}


@pytest.mark.parametrize("as_bytes", [False, True], ids=["str", "bytes"])
@pytest.mark.parametrize(
    "number",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "1e400",
        pytest.param("1" + "0" * 400, id="integer-beyond-double-range"),
        pytest.param("-1" + "0" * 400, id="-integer-beyond-double-range"),
    ],
)
def test_a_number_json_ld_cant_hold_is_rejected(number: str, as_bytes: bool) -> None:
    with pytest.raises(ValueError):
        _parse(number, as_bytes)


@pytest.mark.usefixtures("json_writer")
@pytest.mark.parametrize(
    "number", ["1e400", "1" + "0" * 400], ids=["double", "integer"]
)
def test_a_number_json_ld_cant_hold_is_rejected_in_a_json_literal(number: str) -> None:
    with pytest.raises(ValueError):
        _parse('{"@value": {"n": %s}, "@type": "@json"}' % number)
