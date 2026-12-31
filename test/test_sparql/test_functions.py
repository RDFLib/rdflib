from __future__ import annotations

import logging
from decimal import Decimal, localcontext

import pytest

from rdflib.graph import Graph
from rdflib.namespace import XSD, Namespace
from rdflib.plugins.sparql.operators import _lang_range_check
from rdflib.term import BNode, Identifier, Literal, URIRef

EG = Namespace("https://example.com/")


@pytest.mark.parametrize(
    ["expression", "expected_result"],
    [
        (r"isIRI('eg:IRI')", Literal(False)),
        (r"isIRI(eg:IRI)", Literal(True)),
        (r"isURI('eg:IRI')", Literal(False)),
        (r"isURI(eg:IRI)", Literal(True)),
        (r"isBLANK(eg:IRI)", Literal(False)),
        (r"isBLANK(BNODE())", Literal(True)),
        (r"isLITERAL(eg:IRI)", Literal(False)),
        (r"isLITERAL('eg:IRI')", Literal(True)),
        (r"isNumeric(eg:IRI)", Literal(False)),
        (r"isNumeric(1)", Literal(True)),
        (r"STR(eg:IRI)", Literal("https://example.com/IRI")),
        (r"STR(1)", Literal("1")),
        (r'LANG("Robert"@en)', Literal("en")),
        (r'LANG("Robert")', Literal("")),
        (r'DATATYPE("Robert")', XSD.string),
        (r'DATATYPE("42"^^xsd:integer)', XSD.integer),
        (r'IRI("http://example/")', URIRef("http://example/")),
        (r'BNODE("example")', BNode),
        (r'STRDT("123", xsd:integer)', Literal("123", datatype=XSD.integer)),
        (r'STRLANG("cats and dogs", "en")', Literal("cats and dogs", lang="en")),
        (r"UUID()", URIRef),
        (r"STRUUID()", Literal),
        (r'STRLEN("chat")', Literal(4)),
        (r'SUBSTR("foobar", 4)', Literal("bar")),
        (r'SUBSTR("foobar", 4, 1)', Literal("b")),
        (r'SUBSTR("foobar", 0)', Literal("foobar")),
        (r'SUBSTR("foobar", -1)', Literal("foobar")),
        (r'SUBSTR("foobar", 0, 2)', Literal("f")),
        (r'SUBSTR("foobar", -1, 3)', Literal("f")),
        (r'SUBSTR("foobar", -3, 2)', Literal("")),
        (r'SUBSTR("foobar", 2, -1)', Literal("")),
        (r'UCASE("foo")', Literal("FOO")),
        (r'LCASE("BAR")', Literal("bar")),
        (r'strStarts("foobar", "foo")', Literal(True)),
        (r'strStarts("foobar", "bar")', Literal(False)),
        (r'strEnds("foobar", "bar")', Literal(True)),
        (r'strEnds("foobar", "foo")', Literal(False)),
        (r'contains("foobar", "bar")', Literal(True)),
        (r'contains("foobar", "barfoo")', Literal(False)),
        (r'strbefore("abc","b")', Literal("a")),
        (r'strbefore("abc","xyz")', Literal("")),
        (r'strafter("abc","b")', Literal("c")),
        (r'strafter("abc","xyz")', Literal("")),
        (r"ENCODE_FOR_URI('this/is/a/test')", Literal("this%2Fis%2Fa%2Ftest")),
        (r"ENCODE_FOR_URI('this is a test')", Literal("this%20is%20a%20test")),
        (
            r"ENCODE_FOR_URI('AAA~~0123456789~~---~~___~~...~~ZZZ')",
            Literal("AAA~~0123456789~~---~~___~~...~~ZZZ"),
        ),
        (r'CONCAT("foo", "bar")', Literal("foobar")),
        (r'langMatches(lang("That Seventies Show"@en), "en")', Literal(True)),
        (
            r'langMatches(lang("Cette Série des Années Soixante-dix"@fr), "en")',
            Literal(False),
        ),
        (
            r'langMatches(lang("Cette Série des Années Septante"@fr-BE), "en")',
            Literal(False),
        ),
        (r'langMatches(lang("Il Buono, il Bruto, il Cattivo"), "en")', Literal(False)),
        (r'langMatches(lang("That Seventies Show"@en), "FR")', Literal(False)),
        (
            r'langMatches(lang("Cette Série des Années Soixante-dix"@fr), "FR")',
            Literal(True),
        ),
        (
            r'langMatches(lang("Cette Série des Années Septante"@fr-BE), "FR")',
            Literal(True),
        ),
        (r'langMatches(lang("Il Buono, il Bruto, il Cattivo"), "FR")', Literal(False)),
        (r'langMatches(lang("That Seventies Show"@en), "*")', Literal(True)),
        (
            r'langMatches(lang("Cette Série des Années Soixante-dix"@fr), "*")',
            Literal(True),
        ),
        (
            r'langMatches(lang("Cette Série des Années Septante"@fr-BE), "*")',
            Literal(True),
        ),
        (r'langMatches(lang("Il Buono, il Bruto, il Cattivo"), "*")', Literal(False)),
        (r'langMatches(lang("abc"@en-gb), "en-GB")', Literal(True)),
        (r'regex("Alice", "^ali", "i")', Literal(True)),
        (r'regex("Bob", "^ali", "i")', Literal(False)),
        (r'replace("abcd", "b", "Z")', Literal("aZcd")),
        (r'replace("abab", "B", "Z", "i")', Literal("aZaZ")),
        (r'replace("abab", "B.", "Z", "i")', Literal("aZb")),
        (r'replace("aaaaaa", "a", "X", "i")', Literal("XXXXXX")),
        (r"abs(-1.5)", Literal("1.5", datatype=XSD.decimal)),
        (r"round(2.4999)", Literal("2", datatype=XSD.decimal)),
        (r"round(2.5)", Literal("3", datatype=XSD.decimal)),
        (r"round(-2.5)", Literal("-2", datatype=XSD.decimal)),
        (r"round(0.1)", Literal("0", datatype=XSD.decimal)),
        (r"round(-0.1)", Literal("0", datatype=XSD.decimal)),
        (r"RAND()", Literal),
        (r"now()", Literal),
        (r'month("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)', Literal(1)),
        (r'day("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)', Literal(10)),
        (r'hours("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)', Literal(14)),
        (r'minutes("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)', Literal(45)),
        (
            r'seconds("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)',
            Literal(Decimal("13.815")),
        ),
        (
            r'timezone("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)',
            Literal("-PT5H", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2011-01-10T14:45:13.815Z"^^xsd:dateTime)',
            Literal("PT0S", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2020-01-01T12:00:00+05:30"^^xsd:dateTime)',
            Literal("PT5H30M", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2020-01-01T12:00:00-03:30"^^xsd:dateTime)',
            Literal("-PT3H30M", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2020-01-01T12:00:00+05:45"^^xsd:dateTime)',
            Literal("PT5H45M", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2020-01-01T12:00:00+00:30"^^xsd:dateTime)',
            Literal("PT30M", datatype=XSD.dayTimeDuration),
        ),
        (
            r'timezone("2020-01-01T12:00:00-00:30"^^xsd:dateTime)',
            Literal("-PT30M", datatype=XSD.dayTimeDuration),
        ),
        (
            r'tz("2011-01-10T14:45:13.815-05:00"^^xsd:dateTime)	',
            Literal("-05:00"),
        ),
        (
            r'tz("2011-01-10T14:45:13.815Z"^^xsd:dateTime)	',
            Literal("Z"),
        ),
        (
            r'tz("2011-01-10T14:45:13.815"^^xsd:dateTime)	',
            Literal(""),
        ),
        (r'REGEX("ab", "a b", "x")', Literal(True)),
        (r'REGEX("AB", " a  b ", "xi")', Literal(True)),
        (r'REGEX("a b", "a[ ]b", "x")', Literal(True)),
        (r'REGEX("ab", "a[ ]b", "x")', Literal(False)),
        (r'REGEX("a[b", "a\\[ b", "x")', Literal(True)),
        (r'REGEX("ab", "a b")', Literal(False)),
        (r'REPLACE("abab", "a b", "Z", "x")', Literal("ZZ")),
        (r'REPLACE("a b", "a[ ]b", "Z", "x")', Literal("Z")),
        # Unlike Python's re.VERBOSE, the x flag keeps "#" as a character.
        (r'REGEX("a#b", "a# b", "x")', Literal(True)),
        (r'REGEX("ab", "a# b", "x")', Literal(False)),
        (r'REPLACE("a#b", "a #b", "Z", "x")', Literal("Z")),
        # Flags that fail to evaluate make the call an error: nothing is bound.
        (r'REGEX("A", "a", STR(1 / 0))', None),
        (r'REPLACE("A", "a", "Z", STR(1 / 0))', None),
        (r'MD5("abc")', Literal("900150983cd24fb0d6963f7d28e17f72")),
        (r'SHA1("abc")', Literal("a9993e364706816aba3e25717850c26c9cd0d89d")),
        (
            r'SHA256("abc")',
            Literal("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        ),
        (
            r'SHA384("abc")',
            Literal(
                "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded1631a8b605a43ff5bed8086072ba1e7cc2358baeca134c825a7"
            ),
        ),
        (
            r'SHA512("abc")',
            Literal(
                "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
            ),
        ),
        (r"xsd:integer(1.9)", Literal(1)),
        (r"xsd:integer(-1.9e0)", Literal(-1)),
        (r"xsd:integer(true)", Literal(1)),
        (r"xsd:decimal(1e3)", Literal(Decimal("1000.0"))),
        (r"xsd:decimal(false)", Literal(Decimal("0"))),
        (r"xsd:double(true)", Literal(1.0, datatype=XSD.double)),
        (r"xsd:float(7)", Literal(7.0, datatype=XSD.float)),
        (r"xsd:boolean(0.0)", Literal(False)),
        (r"xsd:boolean(2)", Literal(True)),
        (r'xsd:boolean("NaN"^^xsd:double)', Literal(False)),
        (r'xsd:integer("INF"^^xsd:double)', None),
    ],
)
def test_function(expression: str, expected_result: Identifier | type) -> None:
    graph = Graph()
    query_string = """
    PREFIX eg: <https://example.com/>
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    CONSTRUCT { eg:subject eg:predicate ?o }
    WHERE {
        BIND(???EXPRESSION_PLACEHOLDER??? AS ?o)
    }
    """.replace("???EXPRESSION_PLACEHOLDER???", expression)
    result = graph.query(query_string)
    assert result.type == "CONSTRUCT"
    assert isinstance(result.graph, Graph)
    logging.debug("result = %s", list(result.graph.triples((None, None, None))))
    actual_result = result.graph.value(EG.subject, EG.predicate, any=False)
    if isinstance(expected_result, type):
        assert isinstance(actual_result, expected_result)
    else:
        assert actual_result == expected_result


@pytest.mark.parametrize("datatype", [XSD.float, XSD.double])
@pytest.mark.parametrize(
    ["value", "expected"],
    [
        pytest.param(10**400, "INF", id="positive"),
        pytest.param(-(10**400), "-INF", id="negative"),
    ],
)
def test_cast_large_integer(datatype: URIRef, value: int, expected: str) -> None:
    result = Graph().query(
        f"SELECT ({datatype.n3()}(?value) AS ?result) WHERE {{}}",
        initBindings={"value": Literal(value)},
    )
    assert list(result) == [(Literal(expected, datatype=datatype),)]


@pytest.mark.parametrize(
    "datatype", [XSD.integer, XSD.decimal, XSD.float, XSD.double, XSD.boolean]
)
@pytest.mark.parametrize("value", ["NaN", "sNaN", "INF", "-INF"])
def test_cast_non_finite_decimal(datatype: URIRef, value: str) -> None:
    # Non-finite values are outside the xsd:decimal value space.
    result = Graph().query(
        f"""
        PREFIX eg: <https://example.com/>
        CONSTRUCT {{ eg:subject eg:cast ?cast ; eg:fallback ?fallback }}
        WHERE {{
            BIND({datatype.n3()}(?value) AS ?cast)
            BIND(COALESCE({datatype.n3()}(?value), 42) AS ?fallback)
        }}
        """,
        initBindings={"value": Literal(value, datatype=XSD.decimal, normalize=False)},
    )
    assert result.graph is not None
    assert set(result.graph) == {(EG.subject, EG.fallback, Literal(42))}


def test_cast_double_with_exponent_to_decimal() -> None:
    result = Graph().query(
        "SELECT (xsd:decimal(?value) AS ?result) WHERE {}",
        initBindings={"value": Literal("1e3", datatype=XSD.double, normalize=False)},
        initNs={"xsd": XSD},
    )
    assert list(result) == [(Literal(Decimal("1000.0")),)]


def test_round_preserves_decimal_precision() -> None:
    with localcontext() as context:
        context.prec = 3
        result = Graph().query("SELECT (ROUND(999.5) AS ?rounded) WHERE {}")
        assert list(result) == [(Literal("1000", datatype=XSD.decimal),)]
        assert context.prec == 3


@pytest.mark.parametrize(
    ["literal", "range", "expected_result"],
    [
        (Literal("en"), Literal("en"), True),
        (Literal("en"), Literal("EN"), True),
        (Literal("EN"), Literal("en"), True),
        (Literal("EN"), Literal("EN"), True),
        (Literal("en"), Literal("en-US"), False),
        (Literal("en-US"), Literal("en-US"), True),
        (Literal("en-gb"), Literal("en-GB"), True),
    ],
)
def test_lang_range_check(
    literal: Literal, range: Literal, expected_result: bool
) -> None:
    actual_result = _lang_range_check(range, literal)
    assert expected_result == actual_result


def test_cast_normalized_invalid_boolean() -> None:
    with pytest.warns(UserWarning, match="Parsing weird boolean"):
        invalid = Literal("yes", datatype=XSD.boolean, normalize=True)
    assert invalid.ill_typed
    result = Graph().query(
        "SELECT (COALESCE(xsd:integer(?value), 42) AS ?fallback) "
        "(xsd:integer(false) AS ?zero) WHERE {}",
        initBindings={"value": invalid},
        initNs={"xsd": XSD},
    )
    assert list(result) == [(Literal(42), Literal(0))]


@pytest.mark.parametrize(
    "lexical, datatype, expected",
    [
        ("256", XSD.unsignedByte, Literal(42)),
        ("255", XSD.unsignedByte, Literal(True)),
        ("000", XSD.unsignedByte, Literal(False)),
        ("0", XSD.positiveInteger, Literal(42)),
        ("1", XSD.positiveInteger, Literal(True)),
    ],
)
def test_cast_inline_derived_integer(
    lexical: str, datatype: URIRef, expected: Literal
) -> None:
    term = f'"{lexical}"^^{datatype.n3()}'
    result = Graph().query(
        f"SELECT (COALESCE(xsd:boolean({term}), 42) AS ?b) "
        f"(STR({term}) AS ?text) WHERE {{}}",
        initNs={"xsd": XSD},
    )
    assert list(result) == [(expected, Literal(lexical))]


@pytest.mark.parametrize("target", [XSD.integer, XSD.decimal])
def test_cast_decimal_with_exponent(target: URIRef) -> None:
    result = Graph().query(
        f"""
        SELECT (COALESCE({target.n3()}("1e3"^^xsd:decimal), 42) AS ?inline)
               (COALESCE({target.n3()}(?value), 42) AS ?bound)
               ({target.n3()}("1e3"^^xsd:double) AS ?valid)
        WHERE {{}}
        """,
        initBindings={"value": Literal("1E3", datatype=XSD.decimal, normalize=False)},
        initNs={"xsd": XSD},
    )
    valid = Literal(1000) if target == XSD.integer else Literal(Decimal("1000.0"))
    assert list(result) == [(Literal(42), Literal(42), valid)]
