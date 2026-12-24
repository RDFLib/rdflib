from __future__ import annotations

import pytest

from rdflib.graph import Graph
from rdflib.namespace import Namespace
from rdflib.term import Literal, Variable

EG = Namespace("https://example.com/")

# Python's re cannot compile a pattern nested this deeply, which is a
# RecursionError rather than a re.error.
DEEPLY_NESTED_PATTERN = "(" * 5000 + ")" * 5000


@pytest.fixture
def graph() -> Graph:
    g = Graph()
    g.add((EG.a, EG.label, Literal("tutorial")))
    return g


@pytest.mark.parametrize(
    ["condition", "expected_count"],
    [
        pytest.param(r'REGEX(?l, "tut")', 1, id="valid-pattern-matches"),
        pytest.param(r'REGEX(?l, "(")', 0, id="unclosed-group"),
        pytest.param(r'REGEX(?l, "*")', 0, id="nothing-to-repeat"),
        pytest.param(r'REGEX(?l, "[")', 0, id="unterminated-set"),
        pytest.param(r'REGEX(?l, "a{5,2}")', 0, id="repeat-min-above-max"),
        pytest.param(r'REGEX(?l, "a{99999999999}")', 0, id="repeat-too-large"),
        pytest.param(r'REGEX(?l, "(?<=a+)b")', 0, id="lookbehind-not-fixed"),
        pytest.param(r'REGEX(?l, "\\")', 0, id="trailing-backslash"),
        pytest.param(
            f'REGEX(?l, "{DEEPLY_NESTED_PATTERN}")', 0, id="deeply-nested-group"
        ),
        pytest.param(r'REGEX(?l, "(") || true', 1, id="error-or-true"),
    ],
)
def test_regex_error_in_filter_drops_row(
    graph: Graph, condition: str, expected_count: int
) -> None:
    query = f"""
    PREFIX ex: <{EG}>
    SELECT ?l WHERE {{ ?s ex:label ?l FILTER({condition}) }}
    """
    assert len(list(graph.query(query))) == expected_count


@pytest.mark.parametrize(
    ["expression", "expected_result"],
    [
        pytest.param(r'REGEX(?l, "tut")', Literal(True), id="regex-valid-pattern"),
        pytest.param(r'REGEX(?l, "(")', None, id="regex-unclosed-group"),
        pytest.param(r'REGEX(?l, "a{99999999999}")', None, id="regex-repeat-too-large"),
        pytest.param(
            f'REGEX(?l, "{DEEPLY_NESTED_PATTERN}")', None, id="regex-deeply-nested"
        ),
        pytest.param(
            r'REPLACE(?l, "(tut)", "[$1]")',
            Literal("[tut]orial"),
            id="replace-valid-group",
        ),
        pytest.param(r'REPLACE(?l, "tut", "X")', Literal("Xorial"), id="replace-valid"),
        pytest.param(r'REPLACE(?l, "(", "x")', None, id="replace-unclosed-group"),
        pytest.param(
            r'REPLACE(?l, "a{99999999999}", "x")', None, id="replace-repeat-too-large"
        ),
        pytest.param(
            f'REPLACE(?l, "{DEEPLY_NESTED_PATTERN}", "x")',
            None,
            id="replace-deeply-nested",
        ),
        pytest.param(
            r'REPLACE(?l, "tut", "\\")', None, id="replace-trailing-backslash"
        ),
        pytest.param(r'REPLACE(?l, "tut", "\\q")', None, id="replace-bad-escape"),
        pytest.param(r'REPLACE(?l, "tut", "\\g<a>")', None, id="replace-unknown-name"),
    ],
)
def test_regex_error_in_select_is_unbound(
    graph: Graph, expression: str, expected_result: Literal | None
) -> None:
    query = f"""
    PREFIX ex: <{EG}>
    SELECT (({expression}) AS ?m) WHERE {{ ?s ex:label ?l }}
    """
    result = graph.query(query)
    assert [binding.get(Variable("m")) for binding in result.bindings] == [
        expected_result
    ]
