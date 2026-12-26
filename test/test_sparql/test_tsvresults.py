"""Tests for SPARQL TSV result format parsing and serialization.

Parser tests exercise the pyparsing-based TSVResultParser.
Serializer tests exercise the TSVResultSerializer, covering term encoding,
structure, escaping, and round-trip correctness against W3C test data.
"""

from collections.abc import Iterator
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from pyparsing import ParserElement

import rdflib
from rdflib.namespace import XSD
from rdflib.plugins.sparql.parserutils import CompValue
from rdflib.plugins.sparql.results.tsvresults import (
    TSVResultParser,
    TSVResultSerializer,
    _serialize_term,
    _tsv_quote_encode,
)
from rdflib.query import Result, ResultRow
from rdflib.term import BNode, Literal, URIRef, Variable

# ---------------------------------------------------------------------------
# Path to W3C CSV/TSV result test data
# ---------------------------------------------------------------------------
W3C_DATA_DIR = (
    Path(__file__).parent.parent
    / "data"
    / "suites"
    / "w3c"
    / "sparql11"
    / "csv-tsv-res"
)


# ===========================================================================
# Parser tests
# ===========================================================================


def test_noninteger_value_keeps_integer_datatype_on_round_trip() -> None:
    variable = Variable("value")
    result = Result("SELECT")
    result.vars = [variable]
    result.bindings = [{variable: Literal(1.1, datatype=XSD.integer)}]

    buffer = BytesIO()
    result.serialize(destination=buffer, format="tsv")
    buffer.seek(0)
    parsed = Result.parse(buffer, format="tsv")
    assert parsed.bindings[0][variable] == Literal("1.1", datatype=XSD.integer)


@pytest.mark.parametrize("lexical", ["-1E999", "+1E999", "-2.00E+01"])
def test_signed_double_tsv_round_trip(
    lexical: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    variable = Variable("value")
    result = Result("SELECT")
    result.vars = [variable]
    result.bindings = [{variable: Literal(lexical, datatype=XSD.double)}]

    buffer = BytesIO()
    result.serialize(destination=buffer, format="tsv")
    buffer.seek(0)
    assert Result.parse(buffer, format="tsv").bindings == result.bindings


def test_signed_zero_tsv_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    variable = Variable("value")
    result = Result("SELECT")
    result.vars = [variable]
    result.bindings = [
        {variable: Literal("-0.00", datatype=XSD.decimal)},
        {variable: Literal("-0.00E0", datatype=XSD.double)},
    ]

    buffer = BytesIO()
    result.serialize(destination=buffer, format="tsv")
    assert buffer.getvalue().splitlines()[1:] == [
        b"-0.00",
        b'"-0.00E0"^^<http://www.w3.org/2001/XMLSchema#double>',
    ]
    buffer.seek(0)
    assert Result.parse(buffer, format="tsv").bindings == result.bindings


def test_empty_tsvresults_bindings() -> None:
    # check that optional bindings are ordered properly
    source = """?s\t?p\t?o
    \t<urn:p>\t<urn:o>
    <urn:s>\t\t<urn:o>
    <urn:s>\t<urn:p>\t"""

    parser = TSVResultParser()
    source_io = StringIO(source)
    result = parser.parse(source_io)

    for idx, row in enumerate(result):
        assert isinstance(row, ResultRow)
        assert row[idx] is None


def test_dbpedia_style_optional_unbound_var() -> None:
    source = (
        "?person\t?deathDate\n"
        '<http://dbpedia.org/resource/Albert_Einstein>\t"1955-04-18"^^<http://www.w3.org/2001/XMLSchema#date>\n'
        "<http://dbpedia.org/resource/Barack_Obama>\t\n"
    )

    parser = TSVResultParser()
    result = parser.parse(StringIO(source))
    assert result.vars is not None
    person, death_date = result.vars

    assert len(result.bindings) == 2
    assert result.bindings[0][person] == URIRef(
        "http://dbpedia.org/resource/Albert_Einstein"
    )
    assert result.bindings[0][death_date] == Literal(
        "1955-04-18", datatype=URIRef("http://www.w3.org/2001/XMLSchema#date")
    )
    assert result.bindings[1][person] == URIRef(
        "http://dbpedia.org/resource/Barack_Obama"
    )
    assert death_date not in result.bindings[1]


def test_dbpedia_style_all_projected_vars_unbound_row_is_preserved() -> None:
    source = "?x\t?y\n\t\n"

    parser = TSVResultParser()
    result = parser.parse(StringIO(source))

    # Parser should preserve fully-unbound solution rows as empty mappings.
    assert len(result.bindings) == 1
    assert result.bindings[0] == {}


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("\t\t<urn:c>", {"c": URIRef("urn:c")}),
        ("<urn:a>\t \t<urn:c>", {"a": URIRef("urn:a"), "c": URIRef("urn:c")}),
        (" <urn:a> \t\t <urn:c> ", {"a": URIRef("urn:a"), "c": URIRef("urn:c")}),
        (" \t<urn:b>\t ", {"b": URIRef("urn:b")}),
    ],
)
def test_tabs_separate_columns_and_spaces_around_values_are_skipped(
    row: str, expected: dict[str, URIRef]
) -> None:
    result = TSVResultParser().parse(StringIO(f"?a\t?b\t?c\n{row}\n"))

    bindings = {Variable(var): value for var, value in expected.items()}
    assert result.bindings == [bindings]


def test_parse_tsv_from_bytes_keeps_unbound_blank_line() -> None:
    # SPARQL 1.1 TSV §4.1: one line per solution; an empty field is unbound.
    # With a single variable, that empty field is a blank line.
    source = BytesIO(b"?x\n\n<urn:x1>\n")

    parser = TSVResultParser()
    result = parser.parse(source)
    assert result.vars is not None
    var_x = result.vars[0]

    assert result.bindings == [{}, {var_x: URIRef("urn:x1")}]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(b"?x\n\n", [{}], id="single-unbound-row"),
        pytest.param(b"?x\n", [], id="header-only"),
        pytest.param(b"?x", [], id="header-without-newline"),
        pytest.param(b"?x\t?y\n\t\n", [{}], id="two-column-unbound-row"),
        pytest.param(b"?x\t?y\n", [], id="two-column-header-only"),
        pytest.param(b"?x\r\n\r\n", [{}], id="crlf-single-unbound-row"),
        pytest.param(b"?x\r\n", [], id="crlf-header-only"),
        pytest.param(b"?x\n\n\n", [{}, {}], id="two-unbound-rows"),
        pytest.param(
            b"?x\n<urn:x1>\n\n",
            [{Variable("x"): URIRef("urn:x1")}, {}],
            id="bound-row-then-unbound-row",
        ),
        pytest.param(
            b"?x\n<urn:x1>",
            [{Variable("x"): URIRef("urn:x1")}],
            id="bound-row-without-final-newline",
        ),
        pytest.param(b"?x\n \n", [{}], id="spaces-only-unbound-row"),
        pytest.param(
            b"?x\t?y\n\n",
            [{}],
            id="two-column-blank-line-is-unbound-row",
        ),
        pytest.param(
            b"?x\t?y\n<urn:a>\t<urn:b>\n\n",
            [
                {
                    Variable("x"): URIRef("urn:a"),
                    Variable("y"): URIRef("urn:b"),
                },
                {},
            ],
            id="two-column-trailing-blank-line",
        ),
    ],
)
def test_tsv_empty_line_is_unbound_solution_not_eof(
    data: bytes, expected: list[dict[Variable, URIRef]]
) -> None:
    result = Result.parse(BytesIO(data), format="tsv")
    assert result.bindings == expected


def test_single_unbound_variable_tsv_round_trip() -> None:
    original = Result("SELECT")
    original.vars = [Variable("x")]
    original.bindings = [{}]

    buffer = BytesIO()
    original.serialize(destination=buffer, format="tsv")
    assert buffer.getvalue() == b"?x\n\n"
    buffer.seek(0)
    parsed = Result.parse(buffer, format="tsv")
    assert parsed.bindings == [{}]


@pytest.mark.parametrize(
    "cell",
    [
        pytest.param("-2.5", id="short"),
        pytest.param("-1.234567890123456789012345678901234567890", id="40-digits"),
    ],
)
def test_negative_decimal(cell: str) -> None:
    parser = TSVResultParser()
    result = parser.parse(StringIO(f"?a\n{cell}\n"))
    assert result.vars is not None
    var_a = result.vars[0]

    assert result.bindings == [{var_a: Literal(cell, datatype=XSD.decimal)}]


def test_crlf_line_endings() -> None:
    source = "?a\t?b\r\n<urn:a>\t\r\n\r\n\t<urn:b>\r\n"

    result = TSVResultParser().parse(StringIO(source))

    assert result.bindings == [
        {Variable("a"): URIRef("urn:a")},
        {},
        {Variable("b"): URIRef("urn:b")},
    ]


@pytest.fixture
def default_whitespace_without_cr() -> Iterator[None]:
    # Other code in the process can change pyparsing's default whitespace, as
    # `tsvresults` used to.
    default = ParserElement.DEFAULT_WHITE_CHARS
    ParserElement.set_default_whitespace_chars(" \n")
    try:
        yield
    finally:
        ParserElement.set_default_whitespace_chars(default)


def test_crlf_line_endings_do_not_depend_on_default_whitespace(
    default_whitespace_without_cr: None,
) -> None:
    result = TSVResultParser().parse(StringIO("?a\n<urn:a>\r\n"))

    assert result.bindings == [{Variable("a"): URIRef("urn:a")}]


def test_convert_term_rejects_unknown_compvalue_name() -> None:
    parser = TSVResultParser()

    with pytest.raises(Exception, match="I dont know how to handle this"):
        parser.convertTerm(CompValue("unknown", value="x"))


def test_convert_term_rejects_unexpected_type() -> None:
    parser = TSVResultParser()

    with pytest.raises(ValueError, match="Unexpected type"):
        parser.convertTerm("not-a-term")


# ===========================================================================
# Serializer tests: _tsv_quote_encode helper
# ===========================================================================


@pytest.mark.parametrize(
    ("input_str", "expected"),
    [
        pytest.param("hello", '"hello"', id="plain_string"),
        pytest.param("", '""', id="empty_string"),
        pytest.param("a\\b", '"a\\\\b"', id="backslash"),
        pytest.param('say "hi"', '"say \\"hi\\""', id="double_quote"),
        pytest.param("col1\tcol2", '"col1\\tcol2"', id="tab"),
        pytest.param("line1\nline2", '"line1\\nline2"', id="newline"),
        pytest.param("before\rafter", '"before\\rafter"', id="carriage_return"),
        pytest.param('\\\t\n\r"', '"\\\\\\t\\n\\r\\""', id="combined_escapes"),
    ],
)
def test_tsv_quote_encode(input_str: str, expected: str) -> None:
    """Verify TSV string quoting produces correct escape sequences."""
    assert _tsv_quote_encode(input_str) == expected


# ===========================================================================
# Serializer tests: _serialize_term
# ===========================================================================


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        # URIs
        pytest.param(
            URIRef("http://example.org/x"),
            "<http://example.org/x>",
            id="uri",
        ),
        pytest.param(
            URIRef("http://example.org/ns#Thing"),
            "<http://example.org/ns#Thing>",
            id="uri_with_fragment",
        ),
        # Blank nodes
        pytest.param(BNode("b0"), "_:b0", id="bnode"),
        # Unbound (None)
        pytest.param(None, "", id="unbound"),
        # Plain string literals
        pytest.param(Literal("Hello"), '"Hello"', id="plain_string"),
        pytest.param(
            Literal('She said "hi"'),
            '"She said \\"hi\\""',
            id="string_with_double_quote",
        ),
        pytest.param(Literal("col1\tcol2"), '"col1\\tcol2"', id="string_with_tab"),
        pytest.param(
            Literal("line1\nline2"), '"line1\\nline2"', id="string_with_newline"
        ),
        pytest.param(Literal("before\rafter"), '"before\\rafter"', id="string_with_cr"),
        pytest.param(
            Literal("path\\to\\file"),
            '"path\\\\to\\\\file"',
            id="string_with_backslash",
        ),
        # Language-tagged literals
        pytest.param(Literal("chat", lang="fr"), '"chat"@fr', id="lang_tagged"),
        pytest.param(
            Literal("colour", lang="en-GB"),
            '"colour"@en-GB',
            id="lang_tagged_with_region",
        ),
        # Typed literals (non-abbreviated)
        pytest.param(
            Literal("2023-01-01", datatype=XSD.date),
            '"2023-01-01"^^<http://www.w3.org/2001/XMLSchema#date>',
            id="typed_xsd_date",
        ),
        pytest.param(
            # An xsd:string literal is written as a simple literal.
            Literal("foo", datatype=XSD.string),
            '"foo"',
            id="typed_xsd_string",
        ),
        pytest.param(
            Literal("value", datatype=URIRef("http://example.org/myType")),
            '"value"^^<http://example.org/myType>',
            id="typed_custom_datatype",
        ),
        pytest.param(
            Literal("a7", datatype=XSD.hexBinary),
            '"a7"^^<http://www.w3.org/2001/XMLSchema#hexBinary>',
            id="typed_hex_binary",
        ),
        # Abbreviated numeric literals
        pytest.param(Literal(42), "42", id="integer"),
        pytest.param(Literal(-7), "-7", id="negative_integer"),
        pytest.param(Literal(0), "0", id="zero_integer"),
        pytest.param(Literal("5.5", datatype=XSD.decimal), "5.5", id="decimal"),
        pytest.param(
            Literal("3", datatype=XSD.decimal),
            '"3"^^<http://www.w3.org/2001/XMLSchema#decimal>',
            id="decimal_integer_form",
        ),
        # Abbreviated boolean literals
        pytest.param(Literal(True), "true", id="boolean_true"),
        pytest.param(Literal(False), "false", id="boolean_false"),
        # Non-abbreviated integer subtype
        pytest.param(
            Literal("-3", datatype=XSD.negativeInteger),
            '"-3"^^<http://www.w3.org/2001/XMLSchema#negativeInteger>',
            id="negative_integer_subtype",
        ),
    ],
)
def test_serialize_term(term, expected: str) -> None:
    """Verify individual RDF term serialization to TSV format."""
    assert _serialize_term(term) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.5", '"1.5"^^<http://www.w3.org/2001/XMLSchema#double>'),
        ("1.0E6", "1.0E6"),
        ("1.5\n", '"1.5\\n"^^<http://www.w3.org/2001/XMLSchema#double>'),
    ],
)
def test_serialize_term_double_notation(text: str, expected: str) -> None:
    assert (
        _serialize_term(Literal(text, datatype=XSD.double, normalize=False)) == expected
    )


@pytest.mark.parametrize(
    "term",
    [
        pytest.param(Literal(float("inf"), datatype=XSD.double), id="double_inf"),
        pytest.param(Literal(float("nan"), datatype=XSD.double), id="double_nan"),
    ],
)
def test_serialize_term_non_abbreviated_specials(term) -> None:
    """Verify inf/NaN fall back to quoted form with datatype annotation."""
    result = _serialize_term(term)
    assert result.startswith('"')
    assert "^^<" in result
    assert "double" in result


# ===========================================================================
# Serializer tests: full serialization structure
# ===========================================================================


class TestTSVResultSerializer:
    """Tests for the complete TSVResultSerializer output."""

    def _make_result(self, vars, bindings):
        """Helper to build a Result object with given vars and bindings."""
        r = Result("SELECT")
        r.vars = [Variable(v) for v in vars]
        r.bindings = []
        for binding in bindings:
            row = {}
            for var_name, term in binding.items():
                row[Variable(var_name)] = term
            r.bindings.append(row)
        return r

    def _serialize(self, result: Result) -> str:
        """Serialize a Result to a TSV string."""
        buf = BytesIO()
        serializer = TSVResultSerializer(result)
        serializer.serialize(buf)
        return buf.getvalue().decode("utf-8")

    def test_header_row(self) -> None:
        result = self._make_result(["s", "p", "o"], [])
        output = self._serialize(result)
        # Header should be first line, variables prefixed with '?'
        lines = output.split("\n")
        assert lines[0] == "?s\t?p\t?o"

    def test_single_variable(self) -> None:
        result = self._make_result(
            ["x"],
            [{"x": URIRef("http://example.org/a")}],
        )
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert lines[0] == "?x"
        assert lines[1] == "<http://example.org/a>"

    def test_multiple_rows(self) -> None:
        result = self._make_result(
            ["x", "y"],
            [
                {"x": URIRef("http://ex.org/1"), "y": Literal("hello")},
                {"x": URIRef("http://ex.org/2"), "y": Literal("world")},
            ],
        )
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert len(lines) == 3  # header + 2 data rows
        assert lines[1] == '<http://ex.org/1>\t"hello"'
        assert lines[2] == '<http://ex.org/2>\t"world"'

    def test_unbound_variable_middle(self) -> None:
        # Unbound variable in the middle produces an empty field
        result = self._make_result(
            ["s", "p", "o"],
            [{"s": URIRef("urn:s"), "o": URIRef("urn:o")}],  # p is unbound
        )
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert lines[1] == "<urn:s>\t\t<urn:o>"

    def test_unbound_variable_end(self) -> None:
        # Unbound variable at end of row
        result = self._make_result(
            ["s", "p", "o"],
            [{"s": URIRef("urn:s"), "p": URIRef("urn:p")}],  # o is unbound
        )
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert lines[1] == "<urn:s>\t<urn:p>\t"

    def test_fully_unbound_row(self) -> None:
        # All variables unbound -> row is just tabs
        result = self._make_result(["a", "b", "c"], [{}])
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert lines[1] == "\t\t"

    def test_empty_result_set(self) -> None:
        # No bindings -> just the header row
        result = self._make_result(["x", "y"], [])
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert len(lines) == 1
        assert lines[0] == "?x\t?y"

    def test_line_endings_are_lf(self) -> None:
        # TSV spec requires LF, not CRLF
        result = self._make_result(["x"], [{"x": URIRef("urn:a")}])
        output = self._serialize(result)
        assert "\r\n" not in output
        assert "\r" not in output
        assert output.endswith("\n")

    def test_encoding_utf8_default(self) -> None:
        # Verify that non-ASCII characters are encoded correctly
        result = self._make_result(
            ["x"],
            [{"x": Literal("\u00e9l\u00e8ve")}],  # "élève"
        )
        buf = BytesIO()
        serializer = TSVResultSerializer(result)
        serializer.serialize(buf, encoding="utf-8")
        raw = buf.getvalue()
        # Should contain the UTF-8 encoded form, not escaped
        assert "\u00e9l\u00e8ve".encode() in raw

    def test_non_select_raises(self) -> None:
        # ASK results should be rejected
        r = Result("ASK")
        r.askAnswer = True
        with pytest.raises(Exception, match="SELECT"):
            TSVResultSerializer(r)

    def test_serialize_to_text_stream(self) -> None:
        # Verify serialization works with a text stream (StringIO-like)
        result = self._make_result(["x"], [{"x": URIRef("urn:test")}])
        buf = StringIO()
        serializer = TSVResultSerializer(result)
        serializer.serialize(buf)
        output = buf.getvalue()
        assert output == "?x\n<urn:test>\n"

    def test_mixed_term_types(self) -> None:
        # Row with IRI, literal, bnode, integer
        result = self._make_result(
            ["a", "b", "c", "d"],
            [
                {
                    "a": URIRef("http://example.org/x"),
                    "b": Literal("text"),
                    "c": BNode("node1"),
                    "d": Literal(99),
                }
            ],
        )
        output = self._serialize(result)
        lines = output.strip("\n").split("\n")
        assert lines[1] == '<http://example.org/x>\t"text"\t_:node1\t99'


# ===========================================================================
# Serializer tests: round-trip (serialize -> parse)
# ===========================================================================


class TestTSVRoundTrip:
    """Verify that serializing and then parsing produces equivalent bindings."""

    def _round_trip(self, result: Result) -> Result:
        """Serialize then parse a Result, returning the parsed copy."""
        buf = BytesIO()
        serializer = TSVResultSerializer(result)
        serializer.serialize(buf)
        buf.seek(0)
        parser = TSVResultParser()
        return parser.parse(buf)

    def _make_result(self, vars, bindings):
        r = Result("SELECT")
        r.vars = [Variable(v) for v in vars]
        r.bindings = []
        for binding in bindings:
            row = {}
            for var_name, term in binding.items():
                row[Variable(var_name)] = term
            r.bindings.append(row)
        return r

    def test_round_trip_uris(self) -> None:
        original = self._make_result(
            ["x"],
            [
                {"x": URIRef("http://example.org/a")},
                {"x": URIRef("http://example.org/b")},
            ],
        )
        parsed = self._round_trip(original)
        assert parsed.vars == original.vars
        assert len(parsed.bindings) == 2
        x = Variable("x")
        assert parsed.bindings[0][x] == URIRef("http://example.org/a")
        assert parsed.bindings[1][x] == URIRef("http://example.org/b")

    def test_round_trip_literals(self) -> None:
        original = self._make_result(
            ["val"],
            [
                {"val": Literal("plain")},
                {"val": Literal("tagged", lang="en")},
                {"val": Literal("2023-01-01", datatype=XSD.date)},
                {"val": Literal(42)},
                {"val": Literal(True)},
            ],
        )
        parsed = self._round_trip(original)
        val = Variable("val")
        assert parsed.bindings[0][val] == Literal("plain")
        assert parsed.bindings[1][val] == Literal("tagged", lang="en")
        assert parsed.bindings[2][val] == Literal("2023-01-01", datatype=XSD.date)
        assert parsed.bindings[3][val] == Literal(42)
        assert parsed.bindings[4][val] == Literal(True)

    def test_round_trip_unbound_vars(self) -> None:
        original = self._make_result(
            ["a", "b"],
            [
                {"a": URIRef("urn:x")},  # b is unbound
                {"b": Literal("y")},  # a is unbound
                {},  # both unbound
            ],
        )
        parsed = self._round_trip(original)
        a, b = Variable("a"), Variable("b")
        assert parsed.bindings[0][a] == URIRef("urn:x")
        assert b not in parsed.bindings[0]
        assert a not in parsed.bindings[1]
        assert parsed.bindings[1][b] == Literal("y")
        assert parsed.bindings[2] == {}

    def test_round_trip_special_characters_in_literals(self) -> None:
        # Literals with characters that need escaping
        original = self._make_result(
            ["val"],
            [
                {"val": Literal("tab\there")},
                {"val": Literal("new\nline")},
                {"val": Literal("cr\rhere")},
                {"val": Literal('quote"here')},
                {"val": Literal("back\\slash")},
            ],
        )
        parsed = self._round_trip(original)
        val = Variable("val")
        assert parsed.bindings[0][val] == Literal("tab\there")
        assert parsed.bindings[1][val] == Literal("new\nline")
        assert parsed.bindings[2][val] == Literal("cr\rhere")
        assert parsed.bindings[3][val] == Literal('quote"here')
        assert parsed.bindings[4][val] == Literal("back\\slash")

    def test_round_trip_empty_result(self) -> None:
        original = self._make_result(["x", "y"], [])
        parsed = self._round_trip(original)
        assert parsed.vars == original.vars
        assert len(parsed.bindings) == 0


# ===========================================================================
# W3C test data round-trip tests
# ===========================================================================


class TestW3CRoundTrip:
    """Round-trip tests using W3C SPARQL 1.1 TSV expected result files.

    For each .tsv file: parse it, serialize the result back to TSV, parse
    again, and verify the bindings are semantically equivalent.  Blank node
    labels are not compared by identity -- only their structural role matters.
    """

    def _bindings_equivalent(self, bindings_a, bindings_b) -> bool:
        """Check if two binding lists are equivalent modulo blank node labels.

        Builds a positional bnode mapping: bnodes encountered in the same
        structural positions map to sequential canonical IDs independently
        within each binding list.
        """
        if len(bindings_a) != len(bindings_b):
            return False

        bnode_map_a = {}  # bnode_label_a -> canonical id
        bnode_map_b = {}  # bnode_label_b -> canonical id
        next_id_a = [0]
        next_id_b = [0]

        def canonical_a(term):
            if isinstance(term, BNode):
                label = str(term)
                if label not in bnode_map_a:
                    bnode_map_a[label] = next_id_a[0]
                    next_id_a[0] += 1
                return ("BNODE", bnode_map_a[label])
            return term

        def canonical_b(term):
            if isinstance(term, BNode):
                label = str(term)
                if label not in bnode_map_b:
                    bnode_map_b[label] = next_id_b[0]
                    next_id_b[0] += 1
                return ("BNODE", bnode_map_b[label])
            return term

        for row_a, row_b in zip(bindings_a, bindings_b):
            if set(row_a.keys()) != set(row_b.keys()):
                return False
            for var in row_a:
                term_a = canonical_a(row_a[var])
                term_b = canonical_b(row_b[var])
                if term_a != term_b:
                    return False
        return True

    @pytest.mark.parametrize(
        "tsv_filename",
        ["csvtsv01.tsv", "csvtsv02.tsv", "csvtsv03.tsv"],
    )
    def test_w3c_tsv_round_trip(self, tsv_filename: str) -> None:
        """Parse W3C expected .tsv, serialize, re-parse, and compare."""
        tsv_path = W3C_DATA_DIR / tsv_filename
        assert tsv_path.exists(), f"W3C test file not found: {tsv_path}"

        # Step 1: Parse the original .tsv file
        parser = TSVResultParser()
        with open(tsv_path, "r", encoding="utf-8") as f:
            original_result = parser.parse(f)

        # Step 2: Serialize the parsed result back to TSV
        buf = BytesIO()
        serializer = TSVResultSerializer(original_result)
        serializer.serialize(buf)

        # Step 3: Parse the re-serialized TSV
        buf.seek(0)
        reparsed_result = parser.parse(buf)

        # Step 4: Compare bindings (modulo blank node labels)
        assert original_result.vars == reparsed_result.vars, (
            f"Variable lists differ: {original_result.vars} vs {reparsed_result.vars}"
        )
        assert self._bindings_equivalent(
            original_result.bindings, reparsed_result.bindings
        ), (
            f"Bindings differ after round-trip for {tsv_filename}.\n"
            f"Original: {original_result.bindings}\n"
            f"Reparsed: {reparsed_result.bindings}"
        )
