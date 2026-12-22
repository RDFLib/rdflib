from __future__ import annotations

from decimal import Decimal

import pytest

from rdflib import Graph, Literal, Namespace
from rdflib.query import ResultRow

EX = Namespace("http://example.com/")


def _sample_graph() -> Graph:
    g = Graph()
    g.bind("ex", EX)
    g.add((EX.a, EX.type, EX.c))
    g.add((EX.b, EX.type, EX.c))
    g.add((EX.b, EX.val, Literal(10)))
    g.add((EX.b, EX.val, Literal(10)))
    g.add((EX.b, EX.val, Literal(20)))
    return g


@pytest.mark.parametrize(
    ("agg_expr", "expected_a", "expected_b"),
    [
        ("COUNT(DISTINCT ?v)", Literal(0), Literal(2)),
        ("SUM(DISTINCT ?v)", Literal(0), Literal(30)),
        ("AVG(DISTINCT ?v)", Literal(0), Literal(Decimal(15))),
        ("MIN(DISTINCT ?v)", None, Literal(10)),
        ("MAX(DISTINCT ?v)", None, Literal(20)),
        ("GROUP_CONCAT(DISTINCT ?v)", Literal(""), Literal("10 20")),
    ],
)
def test_distinct_aggregates_over_optional_unbound(
    agg_expr: str, expected_a: Literal | None, expected_b: Literal
) -> None:
    """DISTINCT aggregates over OPTIONAL fragments skip unbound rows instead of raising NotBoundError.

    Regression test for https://github.com/RDFLib/rdflib/issues/882.
    """
    g = _sample_graph()
    query = f"""
    PREFIX ex: <{EX}>
    SELECT ?s ({agg_expr} AS ?res)
    WHERE {{
        ?s ex:type ex:c .
        OPTIONAL {{ ?s ex:val ?v }}
    }}
    GROUP BY ?s
    ORDER BY ?s
    """
    rows = dict(g.query(query))
    assert rows[EX.a] == expected_a
    if agg_expr == "GROUP_CONCAT(DISTINCT ?v)":
        assert sorted(str(rows[EX.b]).split()) == ["10", "20"]
    else:
        assert rows[EX.b] == expected_b


@pytest.mark.parametrize(
    ("agg_expr", "expected"),
    [
        ("SUM(DISTINCT ?v)", Literal(30)),
        ("AVG(DISTINCT ?v)", Literal(Decimal(15))),
        ("GROUP_CONCAT(DISTINCT ?v)", Literal("10 20")),
    ],
)
def test_distinct_aggregates_mixed_bound_and_unbound_in_same_group(
    agg_expr: str, expected: Literal
) -> None:
    """Groups containing both UNDEF and bound rows aggregate only bound distinct values."""
    g = Graph()
    query = f"""
    SELECT ({agg_expr} AS ?res)
    WHERE {{
        VALUES ?v {{ UNDEF 10 10 20 UNDEF }}
    }}
    """
    rows = list(g.query(query))
    assert len(rows) == 1
    row = rows[0]
    assert isinstance(row, ResultRow)
    if agg_expr == "GROUP_CONCAT(DISTINCT ?v)":
        assert sorted(str(row[0]).split()) == ["10", "20"]
    else:
        assert row[0] == expected
