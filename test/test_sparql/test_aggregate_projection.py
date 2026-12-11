"""Tests for SPARQL 1.1 section 11.4 aggregate projection restrictions."""

from __future__ import annotations

import pytest

from rdflib import Graph, Literal, Namespace, URIRef, Variable
from rdflib.plugins.sparql.algebra import translateQuery, translateUpdate
from rdflib.plugins.sparql.parser import parseQuery, parseUpdate

EX = Namespace("http://example.org/")


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            """
            SELECT (COUNT(*) AS ?cnt) ?parent ?child ?name
            WHERE {
                VALUES (?parent ?child ?name) {
                    ('x' 'c' 'foo')
                    ('y' 'd' UNDEF)
                    ('y' 'e' UNDEF)
                    ('z' UNDEF UNDEF)
                }
            }
            """,
            id="issue_2960_implicit_group_with_values",
        ),
        pytest.param(
            "SELECT ?p (COUNT(?o) AS ?c) WHERE { ?s ?p ?o }",
            id="ungrouped_var_implicit_group",
        ),
        pytest.param(
            "SELECT ?s ?o WHERE { ?s ?p ?o } GROUP BY ?s",
            id="ungrouped_var_group_by_no_agg",
        ),
        pytest.param(
            "SELECT ?s ?p (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY ?s",
            id="ungrouped_var_with_group_by",
        ),
        pytest.param(
            "SELECT (?o + 1 AS ?x) (COUNT(*) AS ?c) WHERE { ?s ?p ?o }",
            id="ungrouped_var_in_select_expr_implicit_group",
        ),
        pytest.param(
            "SELECT (COUNT(?o) + ?p AS ?x) WHERE { ?s ?p ?o } GROUP BY ?s",
            id="ungrouped_var_alongside_aggregate_in_expr",
        ),
        pytest.param(
            """
            SELECT ?o1 (COUNT(?o2) AS ?c)
            WHERE { ?s <http://example.org/p> ?o1 ; <http://example.org/q> ?o2 }
            GROUP BY (?o1 + ?o2)
            """,
            id="var_inside_unaliased_group_by_expr",
        ),
        pytest.param(
            """
            SELECT ((?o1 + ?o2) AS ?o12) (COUNT(?o1) AS ?c)
            WHERE { ?s <http://example.org/p> ?o1 ; <http://example.org/q> ?o2 }
            GROUP BY (?o1 + ?o2)
            """,
            id="repeated_unaliased_group_by_expr_in_select",
        ),
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY (STR(?s) AS ?k)",
            id="input_var_of_aliased_group_by_expr",
        ),
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY STR(?s)",
            id="var_inside_group_by_builtin",
        ),
        pytest.param(
            "SELECT * WHERE { ?s ?p ?o } GROUP BY ?s",
            id="select_star_with_group_by",
        ),
        pytest.param(
            "SELECT * WHERE { ?s ?p ?o } HAVING (COUNT(*) > 0)",
            id="select_star_with_having_aggregate",
        ),
        pytest.param(
            "SELECT * WHERE { ?s ?p ?o } ORDER BY COUNT(*)",
            id="select_star_with_order_by_aggregate",
        ),
        pytest.param(
            "SELECT ?p WHERE { ?s ?p ?o } HAVING (COUNT(?o) > 0)",
            id="ungrouped_var_implicit_group_via_having",
        ),
        pytest.param(
            "SELECT ?p WHERE { ?s ?p ?o } ORDER BY COUNT(?o)",
            id="ungrouped_var_implicit_group_via_order_by",
        ),
        pytest.param(
            """
            SELECT ?s ?p ?c WHERE {
                { SELECT ?s ?p (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY ?s }
            }
            """,
            id="ungrouped_var_in_subselect",
        ),
        pytest.param(
            """
            SELECT ?s WHERE {
                { SELECT * WHERE { ?s ?p ?o } GROUP BY ?s }
            }
            """,
            id="select_star_in_grouped_subselect",
        ),
        pytest.param(
            "SELECT (?c + 1 AS ?c1) (COUNT(?o) AS ?c) WHERE { ?s ?p ?o }",
            id="projection_alias_used_before_definition",
        ),
        pytest.param(
            "SELECT (COUNT(?o) AS ?c) ?c WHERE { ?s ?p ?o }",
            id="projection_alias_projected_bare",
        ),
        pytest.param(
            "SELECT ?z (COUNT(*) AS ?c) WHERE { ?s ?p ?o }",
            id="unbound_var_not_in_group_by",
        ),
        pytest.param(
            """
            SELECT ((EXISTS { ?s <http://example.org/p> ?y } && ?o > 0) AS ?e) (COUNT(*) AS ?c)
            WHERE { ?s <http://example.org/q> ?o }
            GROUP BY ?s
            """,
            id="ungrouped_var_outside_exists_in_select_expr",
        ),
        pytest.param(
            "SELECT (EXISTS { SELECT ?p WHERE { ?s ?p ?o } GROUP BY ?s } AS ?e) WHERE {}",
            id="invalid_grouped_subselect_in_projected_exists",
        ),
        pytest.param(
            """
            SELECT (NOT EXISTS { ?a ?b ?c . { SELECT ?p WHERE { ?s ?p ?o } GROUP BY ?s } } AS ?e)
            WHERE {}
            """,
            id="invalid_grouped_subselect_in_projected_not_exists",
        ),
        pytest.param(
            """
            SELECT ?s (EXISTS { SELECT ?p WHERE { ?x ?p ?y } GROUP BY ?x } AS ?e) (COUNT(*) AS ?c)
            WHERE { ?s ?p ?o }
            GROUP BY ?s
            """,
            id="invalid_grouped_subselect_in_exists_within_aggregate_query",
        ),
        pytest.param(
            """
            SELECT (COUNT(*) AS ?c) WHERE { ?s ?p ?o }
            GROUP BY (EXISTS { SELECT ?p WHERE { ?a ?p ?b } GROUP BY ?a })
            """,
            id="invalid_grouped_subselect_in_group_by_exists",
        ),
        pytest.param(
            """
            SELECT (COUNT(*) AS ?c) WHERE { ?s ?p ?o }
            HAVING (EXISTS { SELECT ?p WHERE { ?a ?p ?b } GROUP BY ?a })
            """,
            id="invalid_grouped_subselect_in_having_exists",
        ),
        pytest.param(
            """
            SELECT ?s WHERE { ?s ?p ?o }
            ORDER BY (EXISTS { SELECT ?p WHERE { ?a ?p ?b } GROUP BY ?a })
            """,
            id="invalid_grouped_subselect_in_order_by_exists",
        ),
        pytest.param(
            """
            SELECT (
                EXISTS {
                    SELECT (EXISTS { SELECT * WHERE { ?x ?y ?z } GROUP BY ?x } AS ?inner)
                    WHERE {}
                } AS ?outer
            ) WHERE {}
            """,
            id="doubly_nested_invalid_grouped_subselect_in_exists",
        ),
    ],
)
def test_invalid_aggregate_projection_rejected(query: str) -> None:
    g = Graph()
    with pytest.raises(ValueError):
        g.query(query)


def test_invalid_aggregate_projection_in_update_subselect() -> None:
    update = """
    INSERT { ?s <http://example.org/c> ?c }
    WHERE {
        { SELECT ?s ?p (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY ?s }
    }
    """
    with pytest.raises(ValueError):
        translateUpdate(parseUpdate(update))


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY ?s",
            id="grouped_var_and_aggregate",
        ),
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY (?s)",
            id="parenthesized_var_in_group_by",
        ),
        pytest.param(
            "SELECT (COUNT(*) AS ?c) WHERE { ?s ?p ?o } GROUP BY (?o + 1)",
            id="unaliased_expr_in_group_by_only_agg_projected",
        ),
        pytest.param(
            """
            SELECT ?o12 (COUNT(?o1) AS ?c)
            WHERE { ?s <http://example.org/p> ?o1 ; <http://example.org/q> ?o2 }
            GROUP BY ((?o1 + ?o2) AS ?o12)
            """,
            id="aliased_expr_in_group_by",
        ),
        pytest.param(
            "SELECT ?s WHERE { ?s ?p ?o } GROUP BY ?s",
            id="group_by_without_aggregates",
        ),
        pytest.param(
            "SELECT (1 + 2 AS ?const) (COUNT(*) AS ?c) WHERE { ?s ?p ?o }",
            id="constant_expr_with_aggregate",
        ),
        pytest.param(
            "SELECT ?s (CONCAT(STR(?s), ':', STR(COUNT(?o))) AS ?label) WHERE { ?s ?p ?o } GROUP BY ?s",
            id="group_var_and_aggregate_in_select_expr",
        ),
        pytest.param(
            "SELECT (COUNT(?o) AS ?o) WHERE { ?s ?p ?o }",
            id="aggregate_alias_reuses_ungrouped_var_name",
        ),
        pytest.param(
            "SELECT (COUNT(?o) AS ?c) (?c + 1 AS ?c1) WHERE { ?s ?p ?o }",
            id="later_select_expr_uses_earlier_aggregate_alias",
        ),
        pytest.param(
            """
            SELECT ?s (EXISTS { ?s <http://example.org/p> ?y } AS ?e) (COUNT(?o) AS ?c)
            WHERE { ?s <http://example.org/q> ?o }
            GROUP BY ?s
            """,
            id="exists_in_select_expr_with_group_by",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                { SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY ?s }
            }
            """,
            id="outer_select_star_over_grouped_subselect",
        ),
        pytest.param(
            "CONSTRUCT { ?s <http://example.org/seen> true } WHERE { ?s ?p ?o } GROUP BY ?s",
            id="construct_with_group_by",
        ),
        pytest.param(
            "ASK WHERE { ?s ?p ?o } HAVING (COUNT(*) > 0)",
            id="ask_with_having_aggregate",
        ),
        pytest.param(
            """
            SELECT ?s (EXISTS { SELECT (COUNT(*) AS ?n) WHERE { ?x ?p ?y } } AS ?e)
            WHERE { VALUES ?s { 1 2 } }
            """,
            id="outer_non_agg_with_inner_agg_in_exists",
        ),
        pytest.param(
            """
            SELECT ?s (NOT EXISTS { SELECT (COUNT(*) AS ?n) WHERE { ?x ?p ?y } } AS ?e)
            WHERE { VALUES ?s { 1 2 } }
            """,
            id="outer_non_agg_with_inner_agg_in_not_exists",
        ),
        pytest.param(
            """
            SELECT ?s WHERE { VALUES ?s { 1 2 } }
            ORDER BY (EXISTS { SELECT (COUNT(*) AS ?n) WHERE { ?x ?p ?y } })
            """,
            id="outer_non_agg_with_inner_agg_in_order_by_exists",
        ),
        pytest.param(
            """
            SELECT ?s (COUNT(*) AS ?outer)
                   (EXISTS { SELECT (COUNT(*) AS ?n) WHERE { ?x ?p ?y } } AS ?e)
            WHERE { ?s ?p ?o }
            GROUP BY ?s
            """,
            id="outer_agg_with_inner_agg_in_exists",
        ),
    ],
)
def test_valid_aggregate_projection_accepted(query: str) -> None:
    translateQuery(parseQuery(query))


def test_outer_aggregate_does_not_hoist_inner_exists_aggregate() -> None:
    query = """
    SELECT ?s (COUNT(*) AS ?outer)
           (EXISTS { SELECT (COUNT(*) AS ?n) WHERE { ?x ?p ?y } } AS ?e)
    WHERE { ?s ?p ?o }
    GROUP BY ?s
    """
    translated = translateQuery(parseQuery(query))
    node = translated.algebra.p
    while node.name != "AggregateJoin":
        node = node.p
    # Only outer COUNT(*) and SAMPLE(?s) should be in the outer AggregateJoin.
    assert [agg.name for agg in node.A] == ["Aggregate_Count", "Aggregate_Sample"]


def test_parenthesized_group_by_evaluation() -> None:
    g = Graph()
    g.add((EX.a, EX.p, Literal(1)))
    g.add((EX.a, EX.p, Literal(2)))
    g.add((EX.b, EX.p, Literal(1)))

    by_var_res = g.query("SELECT ?s (COUNT(?o) AS ?c) WHERE { ?s ?p ?o } GROUP BY (?s)")
    assert by_var_res.bindings is not None
    by_var = {(row[Variable("s")], row[Variable("c")]) for row in by_var_res.bindings}
    assert by_var == {
        (URIRef(EX.a), Literal(2)),
        (URIRef(EX.b), Literal(1)),
    }

    by_expr_res = g.query(
        "SELECT (COUNT(*) AS ?c) WHERE { ?s ?p ?o } GROUP BY (?o + 1)"
    )
    assert by_expr_res.bindings is not None
    by_expr = sorted(int(row[Variable("c")]) for row in by_expr_res.bindings)
    assert by_expr == [1, 2]


@pytest.mark.parametrize(
    ("query", "expected_counts"),
    [
        pytest.param(
            "SELECT (COUNT(*) AS ?n) WHERE { VALUES ?x { 1 2 } } GROUP BY (?missing + 1)",
            [2],
            id="unbound_parenthesized_group_expr",
        ),
        pytest.param(
            "SELECT (COUNT(*) AS ?n) WHERE { VALUES ?x { 1 2 } } GROUP BY ((?missing + 1) AS ?k)",
            [2],
            id="unbound_aliased_group_expr",
        ),
        pytest.param(
            "SELECT (COUNT(*) AS ?n) WHERE { VALUES ?x { 1 2 } } GROUP BY STR(?missing)",
            [2],
            id="unbound_builtin_group_expr",
        ),
        pytest.param(
            'SELECT (COUNT(*) AS ?n) WHERE { VALUES ?x { 1 2 "a" "b" } } GROUP BY (?x + 1)',
            [1, 1, 2],
            id="mixed_valid_and_erroring_group_expr",
        ),
    ],
)
def test_failed_group_expression_shares_single_group(
    query: str, expected_counts: list[int]
) -> None:
    res = Graph().query(query)
    assert res.bindings is not None
    counts = sorted(int(row[Variable("n")]) for row in res.bindings)
    assert counts == expected_counts
