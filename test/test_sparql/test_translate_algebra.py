from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field
from io import BytesIO, StringIO
from pathlib import Path
from typing import Union, cast
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import BaseHandler, OpenerDirector, Request

import pytest
from _pytest.mark.structures import Mark, MarkDecorator, ParameterSet

import rdflib.plugins.sparql.algebra as algebra
import rdflib.plugins.sparql.parser as parser
from rdflib import Dataset, Graph, Literal, Namespace, URIRef, Variable
from rdflib.plugins.sparql.algebra import translateAlgebra
from rdflib.query import Result
from test.data import TEST_DATA_DIR
from test.utils.urlopen import context_urlopener


@pytest.fixture
def data_path() -> Path:
    return TEST_DATA_DIR / "translate_algebra"


@dataclass
class AlgebraTest:
    id: str
    description: str
    marks: Union[MarkDecorator, Collection[Union[MarkDecorator, Mark]]] = field(
        default_factory=lambda: cast(tuple[MarkDecorator], tuple())
    )

    @property
    def filename(self) -> str:
        return f"{self.id}.txt"

    def pytest_param(self) -> ParameterSet:
        return pytest.param(self, id=self.id, marks=self.marks)


def _format_query(query: str) -> str:
    buffer = StringIO()
    p = "{"
    q = "}"
    i = 0
    f = 1

    for e in query:
        if e in p:
            if not f:
                buffer.write("\n")
            buffer.write(" " * i + e)
            buffer.write("\n")
            i += 4
            f = 1
        elif e in q:
            if not f:
                buffer.write("\n")
            i -= 4
            f = 1
            buffer.write(" " * i + e)
            buffer.write("\n")
        else:
            if f:
                buffer.write(" " * i)
            buffer.write(e)
    return buffer.getvalue()


algebra_tests = [
    AlgebraTest(
        "test_functions__functional_forms",
        "Test if functional forms are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__functional_forms_not_exists",
        "Test if the not exists form is properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__functions_on_dates_and_time",
        "Test if functions on dates and time are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__functions_on_numerics",
        "Test if functions on numerics are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__functions_on_rdf_terms",
        "Test if functions on rdf terms are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__functions_on_strings",
        "Test if functions on strings are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_functions__hash_functions",
        "Test if hash functions are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__aggregate_join",
        "Test if aggregate join including all aggregation functions"
        "are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__bgp",
        "Test if basic graph patterns are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__bnode_subject",
        "Test if a blank node subject gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__extend",
        'Test if "extend" (=Bind explicitly or implicitly in projection)'
        "gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__filter",
        "Test if filter gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__graph",
        'Test if "graph" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__group",
        'Test if "group" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__group_and_substr",
        'Test if a query with a variable that is used in the "GROUP BY" clause '
        "and in the SUBSTR function gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__group_and_nested_concat",
        "Test if a query with a nested concat expression in the select clause which "
        "uses a group variable gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_graph_patterns__group_in_second_subquery",
        'Test if a "GROUP BY" stays on its own subquery when an earlier sibling '
        "subquery has none.",
    ),
    AlgebraTest(
        "test_graph_patterns__having",
        'Test if "having" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__join",
        'Test if "join" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__left_join",
        'Test if "left join" gets properly translated into "OPTIONAL {...}" in the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__minus",
        'Test if "minus" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_graph_patterns__union",
        'Test if "union" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_integration__complex_query1",
        "Test a query with multiple graph patterns and solution modifiers"
        "gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_operators__arithmetics",
        "Test if arithmetics are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_operators__conditional_and",
        'Test if "conditional ands (&&)" are properly translated into the query text.',
    ),
    AlgebraTest(
        "test_operators__conditional_or",
        'Test if "conditional ors (||)" are properly translated into the query text.',
    ),
    AlgebraTest(
        "test_operators__relational",
        "Test if relational expressions are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_operators__unary",
        "Test if unary expressions are properly translated into the query text.",
    ),
    AlgebraTest(
        "test_other__service1",
        "Test if a nested service pattern is properly translated",
    ),
    AlgebraTest(
        "test_other__service2",
        'Test if "service" along with its service string is properly translated'
        "into the query text.",
    ),
    AlgebraTest(
        "test_other__service_minus",
        'Test if "minus" inside a "service" pattern is properly translated into '
        "the query text.",
    ),
    AlgebraTest(
        "test_other__values",
        'Test if "values" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_property_path__alternative_path",
        "Test if an alternative path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_property_path__inverse_path",
        "Test if an inverse path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_property_path__negated_property_set",
        "Test if a negated property set gets properly translated into the query text.",
        pytest.mark.xfail(
            raises=TypeError, reason="fails with TypeError in translateAlgebra"
        ),
    ),
    AlgebraTest(
        "test_property_path__one_or_more_path",
        "Test if a oneOrMore path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_property_path__sequence_path",
        "Test if a sequence path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_property_path__zero_or_more_path",
        "Test if a zeroOrMore path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_property_path__zero_or_one_path",
        "Test if a zeroOrOne path gets properly translated into the query text.",
    ),
    AlgebraTest(
        "test_solution_modifiers__distinct",
        'Test if "distinct" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_solution_modifiers__order_by",
        'Test if "order by" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_solution_modifiers__reduced",
        'Test if "reduced" gets properly translated into the query text.',
    ),
    AlgebraTest(
        "test_solution_modifiers__slice",
        "Test if slice get properly translated into the limit and offset.",
    ),
    AlgebraTest(
        "test_solution_modifiers__to_multiset",
        "Test if subqueries get properly translated into the query text.",
    ),
]

unused_files = {
    "test_property_path__predicate_path.txt",
    "test_solution_modifiers__project.txt",
}


def test_all_files_used(data_path: Path) -> None:
    all_files_names = {path.name for path in data_path.glob("*")}
    expected_files = {test.filename for test in algebra_tests}

    # These files are not being used, and they are empty, they were likely
    # added as placeholders.

    all_files_names.difference_update(unused_files)

    assert expected_files == all_files_names


@pytest.mark.parametrize("test_spec", [test.pytest_param() for test in algebra_tests])
def test_roundtrip(test_spec: AlgebraTest, data_path: Path) -> None:
    """
    Query remains the same over two successive parse and translate cycles.
    """
    query_text = (data_path / test_spec.filename).read_text()

    logging.info("checking expectation: %s", test_spec.description)
    query_tree = parser.parseQuery(query_text)
    query_algebra = algebra.translateQuery(query_tree)
    query_from_algebra = translateAlgebra(query_algebra)
    logging.debug(
        "query_from_query_from_algebra = \n%s",
        query_from_algebra,
    )

    query_tree_2 = parser.parseQuery(query_from_algebra)
    query_algebra_2 = algebra.translateQuery(query_tree_2)
    query_from_query_from_algebra = translateAlgebra(query_algebra_2)
    logging.debug(
        "query_from_query_from_algebra = \n%s",
        query_from_query_from_algebra,
    )
    assert query_from_algebra == query_from_query_from_algebra, (
        f"failed expectation: {test_spec.description}"
    )

    # TODO: Execute the raw query (query_text) and the reconstituted query
    # (query_from_query_from_algebra) against a well defined graph and ensure
    # they yield the same result.


def test_group_by_stays_on_its_subquery(data_path: Path) -> None:
    """A later subquery's GROUP BY must not move to an earlier sibling subquery."""
    query_text = (
        data_path / "test_graph_patterns__group_in_second_subquery.txt"
    ).read_text()
    graph = Graph().parse(
        format="turtle",
        data="""
        @prefix : <http://example.org/> .
        :a :p 1 , 2 .
        :b :p 3 .
        :a :q 10 , 11 .
        :b :q 20 .
        """,
    )

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query_text))
    )

    assert sorted(graph.query(query_from_algebra)) == sorted(graph.query(query_text))


_RESULTS_DATA = """
@prefix : <http://example.org/> .
:a :p 1 , 2 , 3 ; :q 10 ; :name "x" , "" .
:b :p 4 ; :q 30 .
:c :p 5 , 6 .
"""


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            """
            SELECT ?k ?n WHERE {
              { SELECT ?k WHERE { VALUES ?k { 1 1 2 } } }
              {
                SELECT (COUNT(?v) AS ?n)
                WHERE { VALUES (?x ?v) { (:a 1) (:a 2) (:b 3) } }
                GROUP BY ?x
              }
            }
            """,
            id="group_by_after_values_only_subquery",
        ),
        pytest.param(
            """
            SELECT ?k ?n WHERE {
              { SELECT ?k WHERE { VALUES ?k { 1 1 2 } } }
              {
                SELECT (COUNT(?v) AS ?n)
                WHERE { VALUES (?x ?v) { (:a 1) (:a 2) (:b 3) } }
                GROUP BY ?x HAVING (COUNT(?v) > 1)
              }
            }
            """,
            id="having_after_values_only_subquery",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (COUNT(?y) > 1)
            """,
            id="having_with_group_variable_projected",
        ),
        pytest.param(
            """
            SELECT ?x (SUM(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (SUM(?y) > 5)
            """,
            id="having_sum_with_group_variable_projected",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (MAX(?y) > 4)
            """,
            id="having_on_aggregate_not_projected",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (?x = :a)
            """,
            id="having_on_group_variable",
        ),
        pytest.param(
            """
            SELECT ?x WHERE { ?x :p ?y } GROUP BY ?x HAVING (COUNT(?y) > 1)
            """,
            id="having_with_only_group_variable_projected",
        ),
        pytest.param(
            """
            SELECT ?x ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y } GROUP BY ?x
            """,
            id="group_variable_projected_twice",
        ),
        pytest.param(
            """
            SELECT ?x ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (COUNT(?y) > 1)
            """,
            id="group_variable_projected_twice_with_having",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (COUNT(?y) > 1) VALUES ?x { :a :b }
            """,
            id="having_with_values_clause",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (COUNT(?y) > 1) ORDER BY ?x
            """,
            id="having_with_order_by",
        ),
        pytest.param(
            """
            SELECT ?n ?m WHERE {
              { SELECT (COUNT(?y) AS ?n) WHERE { ?x :p ?y } }
              { SELECT (COUNT(?z) AS ?m) WHERE { ?w :q ?z } }
            }
            """,
            id="aggregate_in_sibling_subqueries",
        ),
        pytest.param(
            """
            SELECT (SUM(?n) AS ?t) WHERE {
              { SELECT ?k (COUNT(?v) AS ?n) WHERE { ?k :p ?v } GROUP BY ?k }
            }
            """,
            id="aggregate_in_nested_subquery",
        ),
        pytest.param(
            """
            SELECT ?k (SUM(?v) + 1 AS ?y) WHERE { ?k :p ?v } GROUP BY ?k
            """,
            id="aggregate_inside_select_expression",
        ),
        pytest.param(
            """
            SELECT ?s (STR(?o) AS ?b) WHERE { ?s :name ?o FILTER(STR(?s) != "") }
            """,
            id="select_expression_and_filter_with_same_function",
        ),
        pytest.param(
            """
            SELECT ?s ?b WHERE { ?s :name ?o BIND(STR(?o) AS ?b) FILTER(?b != "") }
            """,
            id="bind_used_by_filter",
        ),
        pytest.param(
            """
            SELECT ?s WHERE { ?s :name ?o BIND(STR(?o) AS ?b) FILTER(?b != "") }
            """,
            id="bind_not_projected",
        ),
        pytest.param(
            """
            SELECT ?s ?c WHERE {
              ?s :name ?o BIND(STR(?o) AS ?b) BIND(CONCAT(?b, "!") AS ?c)
            }
            """,
            id="chained_binds",
        ),
        pytest.param(
            """
            SELECT ?c ?b WHERE {
              ?s :name ?o BIND(STR(?o) AS ?b) BIND(CONCAT(?b, "!") AS ?c)
            }
            """,
            id="chained_binds_projected_in_other_order",
        ),
        pytest.param(
            """
            SELECT ?s ?o WHERE { BIND(:a AS ?s) ?s :p ?o }
            """,
            id="leading_bind",
        ),
        pytest.param(
            """
            SELECT ?x ?one WHERE { ?x :p ?v OPTIONAL { ?x :q ?w BIND(1 AS ?one) } }
            """,
            id="bind_in_optional",
        ),
        pytest.param(
            """
            SELECT ?s ?o WHERE { { ?s :name ?o FILTER(!BOUND(?b)) } BIND(STR(?o) AS ?b) }
            """,
            id="bind_after_group_with_filter",
        ),
        pytest.param(
            """
            SELECT ?s ?v ?z WHERE { BIND(4 AS ?z) { ?s :p ?v FILTER(COALESCE(?z, 0) < ?v) } }
            """,
            id="bind_before_group_with_filter",
        ),
        pytest.param(
            """
            SELECT ?k (COUNT(?v) AS ?n) WHERE { ?x :p ?v } GROUP BY (STR(?x) AS ?k)
            """,
            id="group_by_expression",
        ),
        pytest.param(
            """
            SELECT ?ss (STR(?o) AS ?s) WHERE { ?ss :name ?o }
            """,
            id="select_expression_named_as_prefix_of_variable",
        ),
        pytest.param(
            """
            SELECT ?x ?v ?w WHERE { ?x :p ?v OPTIONAL { ?x :q ?w FILTER(?w > 20) } }
            """,
            id="optional_with_filter",
        ),
        pytest.param(
            """
            SELECT ?x ?v ?w WHERE { ?x :p ?v OPTIONAL { ?x :q ?w FILTER(?v > 3) } }
            """,
            id="optional_with_filter_on_outer_variable",
        ),
        pytest.param(
            """
            SELECT * WHERE { ?x :p ?v OPTIONAL { { ?x :q ?w FILTER(?v > 3) } } }
            """,
            id="optional_of_filtered_group",
        ),
        pytest.param(
            """
            SELECT ?x ?w WHERE {
              { ?x :p ?v FILTER(!BOUND(?w)) } OPTIONAL { ?x :q ?w }
            }
            """,
            id="filtered_group_before_optional",
        ),
        pytest.param(
            """
            SELECT ?x ?w WHERE {
              { ?x :p ?v FILTER(!BOUND(?w)) } MINUS { ?x :name "" } ?x :q ?w
            }
            """,
            id="filtered_group_before_minus",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y } GROUP BY ?x VALUES ?z { 1 2 }
            """,
            id="values_clause_after_group_by",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x HAVING (COUNT(?y) > 1) VALUES ?z { 1 2 }
            """,
            id="values_clause_after_having",
        ),
        pytest.param(
            """
            SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
            GROUP BY ?x ORDER BY ?x LIMIT 2 VALUES ?z { 1 2 }
            """,
            id="values_clause_after_limit",
        ),
        pytest.param(
            """
            SELECT ?x ?n WHERE {
              { SELECT ?x (COUNT(?y) AS ?n) WHERE { ?x :p ?y }
                GROUP BY ?x VALUES ?z { 1 2 } }
            }
            """,
            id="values_clause_of_grouped_subquery",
        ),
        pytest.param(
            """
            SELECT ?values WHERE { ?x :p ?values VALUES ?values { 1 2 } }
            """,
            id="variable_named_values",
        ),
        pytest.param(
            """
            SELECT ?x ?a ?b ?c WHERE {
              ?x :p ?v
              BIND((?v + 1) * 2 AS ?a) BIND(?v - (1 - 2) AS ?b) BIND(?v / (2 * 3) AS ?c)
            }
            """,
            id="arithmetic_in_brackets",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(!(?v = 1)) }
            """,
            id="negated_comparison",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(!(?v > 1 && ?v < 5)) }
            """,
            id="negated_conjunction",
        ),
        pytest.param(
            """
            SELECT ?x ?a ?b WHERE { ?x :p ?v BIND(-(?v + 1) AS ?a) BIND(+?v AS ?b) }
            """,
            id="unary_minus_and_plus",
        ),
        pytest.param(
            """
            SELECT ?x ?a ?b ?c WHERE {
              ?x :p ?v BIND(-(-?v) AS ?a) BIND(-(+?v) AS ?b) BIND(-(-1) AS ?c)
            }
            """,
            id="unary_minus_of_unary_operator",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(!(!(?v = 1))) }
            """,
            id="double_negation",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(?v IN (1, STR(5), 6)) }
            """,
            id="in",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(?v NOT IN (1, 6)) }
            """,
            id="not_in",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(?v NOT IN ()) }
            """,
            id="not_in_empty_list",
        ),
        pytest.param(
            """
            SELECT ?x ?a ?b WHERE {
              ?x :p ?v BIND(?v IN () AS ?a) BIND(?v NOT IN () AS ?b)
            }
            """,
            id="in_empty_list",
        ),
        pytest.param(
            """
            SELECT ?x (GROUP_CONCAT(STR(?v); separator="|") AS ?c) WHERE { ?x :p ?v }
            GROUP BY ?x
            """,
            id="group_concat_of_expression",
        ),
        pytest.param(
            """
            SELECT ?x (GROUP_CONCAT(DISTINCT ?v) AS ?c) WHERE { ?x :p ?v } GROUP BY ?x
            """,
            id="group_concat_without_separator",
        ),
        pytest.param(
            """
            SELECT ?x ?b WHERE { ?x :p ?v BIND(?v > 2 AS ?b) FILTER(?b) }
            """,
            id="filter_on_variable",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v FILTER(true) }
            """,
            id="filter_on_constant",
        ),
        pytest.param(
            """
            SELECT * WHERE { :a :p 1 }
            """,
            id="select_all_without_variables",
        ),
        pytest.param(
            """
            SELECT ?x ?v WHERE { ?x :p ?v } ORDER BY ?v OFFSET 4
            """,
            id="offset_without_limit",
        ),
    ],
)
def test_translation_returns_same_results(query: str) -> None:
    """The query translated from the algebra returns the same rows as the original."""
    query = "PREFIX : <http://example.org/>\n" + query
    graph = Graph().parse(format="turtle", data=_RESULTS_DATA)

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )

    expected = _rows(graph.query(query))
    assert _rows(graph.query(query_from_algebra)) == expected
    assert expected


@pytest.mark.parametrize(
    ["query", "expected"],
    [
        pytest.param(
            "SELECT ?o FROM :g1 WHERE { ?s :p ?o }",
            [("g1",)],
            id="from",
        ),
        pytest.param(
            "SELECT ?g ?o FROM NAMED :g2 WHERE { GRAPH ?g { ?s :p ?o } }",
            [("http://example.org/g2", "g2")],
            id="from_named",
        ),
        pytest.param(
            "SELECT ?o ?n FROM :g1 FROM NAMED :g2 "
            "WHERE { ?s :p ?o GRAPH ?g { ?t :p ?n } }",
            [("g1", "g2")],
            id="from_and_from_named",
        ),
        pytest.param(
            "SELECT DISTINCT ?o FROM :g1 FROM :g2 WHERE { ?s :p ?o } ORDER BY ?o",
            [("g1",), ("g2",)],
            id="distinct_from_two_graphs",
        ),
        pytest.param(
            "SELECT ?o FROM :g2 WHERE { { SELECT ?o WHERE { ?s :p ?o } } }",
            [("g2",)],
            id="from_with_subquery",
        ),
        pytest.param(
            "SELECT ?o FROM :g1 WHERE { ?s :p ?o "
            "FILTER EXISTS { SELECT ?s WHERE { ?s :p ?x } } }",
            [("g1",)],
            id="from_with_exists_subquery",
        ),
    ],
)
def test_dataset_clause_is_kept(query: str, expected: list[tuple[str, ...]]) -> None:
    """FROM and FROM NAMED select the graphs the translated query reads."""
    query = "PREFIX : <http://example.org/>\n" + query
    EX = Namespace("http://example.org/")  # noqa: N806
    dataset = Dataset()
    dataset.add((EX.s, EX.p, Literal("default")))
    dataset.graph(EX.g1).add((EX.s, EX.p, Literal("g1")))
    dataset.graph(EX.g2).add((EX.s, EX.p, Literal("g2")))

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )

    for text in (query, query_from_algebra):
        result = dataset.query(text)
        rows = [
            tuple(str(row[var]) for var in result.vars or []) for row in result.bindings
        ]
        assert rows == expected
    # A subquery cannot have a dataset clause, so FROM is written once.
    assert query_from_algebra.count(" FROM ") == query.count(" FROM ")


@pytest.mark.parametrize(
    "query",
    [
        "SELECT ?s WHERE { ?s ?p ?o }",
        "SELECT ?s FROM <http://example.org/g1> WHERE { ?s ?p ?o }",
        "SELECT ?s FROM NAMED <http://example.org/g2> FROM <http://example.org/g1> "
        "FROM NAMED <http://example.org/g3> WHERE { ?s ?p ?o }",
        "PREFIX : <http://example.org/a%20b/> SELECT ?s FROM :g FROM NAMED :h "
        "WHERE { ?s ?p ?o }",
    ],
    ids=["none", "from", "mixed_order", "prefixed_escaped"],
)
def test_dataset_clause_round_trips(query: str) -> None:
    """The translated query parses to the same dataset clauses, in order."""

    def dataset(text: str) -> list[tuple[object, object]]:
        clauses = algebra.translateQuery(parser.parseQuery(text)).algebra.datasetClause
        return [(clause.default, clause.named) for clause in clauses or []]

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )
    assert dataset(query_from_algebra) == dataset(query)


def test_dataset_iri_preserves_aggregate_variable_text() -> None:
    """A FROM IRI may contain the name of a HAVING aggregate placeholder."""
    query = (
        "SELECT (COUNT(?o) AS ?n) FROM <urn:g?__agg_2__> "
        "WHERE { ?s ?p ?o } HAVING (COUNT(?o) > 1)"
    )
    translated = translateAlgebra(algebra.translateQuery(parser.parseQuery(query)))
    assert "FROM <urn:g?__agg_2__>" in translated
    assert translated.count("COUNT(?o)") == 2


def test_group_by_stays_on_its_subquery_after_service() -> None:
    """A GROUP BY must not move to an earlier sibling subquery that only has a SERVICE."""
    query = """
    PREFIX : <http://example.org/>
    SELECT ?k ?n WHERE {
      { SELECT ?k WHERE { SERVICE <http://example.org/sparql> { ?k :p ?v } } }
      { SELECT (COUNT(?v) AS ?n) WHERE { ?x :p ?v } GROUP BY ?x }
    }
    """

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )

    assert query_from_algebra.index("GROUP BY") > query_from_algebra.index("COUNT(")


@pytest.mark.parametrize(
    "where",
    [
        pytest.param(
            """
            ?s :name ?name
            SERVICE <http://example.org/sparql> {
              ?s :p ?o FILTER(?o > 1)
              OPTIONAL { ?s :q ?w } MINUS { ?s :r ?x }
              { SELECT ?s (COUNT(?y) AS ?n) WHERE { ?s :p ?y } GROUP BY ?s }
              SERVICE <http://example.org/sparql> {
                ?s :q ?w FILTER EXISTS { ?s :r ?z }
              }
            }
            """,
            id="service",
        ),
        pytest.param(
            "?s :p ?o FILTER EXISTS { ?s :q ?w FILTER NOT EXISTS { ?s :r ?w } }",
            id="filter_exists",
        ),
        pytest.param(
            "?s :p ?o BIND(EXISTS { ?s :q ?w } AS ?e) ?s :r ?x", id="bind_exists"
        ),
        pytest.param(
            """
            { SELECT ?s (EXISTS { ?s :q ?w OPTIONAL { ?s :r ?x } MINUS { ?s :t ?w } }
              AS ?e) WHERE { ?s :p ?o } }
            """,
            id="exists_in_select_expression",
        ),
    ],
)
def test_translation_leaves_algebra_unchanged(where: str) -> None:
    """
    Translating a query leaves its algebra as it was, and the translation stays
    the same over a second parse and translate cycle.
    """
    query = algebra.translateQuery(
        parser.parseQuery(
            f"PREFIX : <http://example.org/> SELECT * WHERE {{ {where} }}"
        )
    )
    algebra_text = repr(query.algebra)

    query_from_algebra = translateAlgebra(query)

    assert repr(query.algebra) == algebra_text
    assert translateAlgebra(query) == query_from_algebra
    assert (
        translateAlgebra(algebra.translateQuery(parser.parseQuery(query_from_algebra)))
        == query_from_algebra
    )


class _OKResponse(BytesIO):
    """The parts of an HTTP response that a SERVICE call reads."""

    status = 200


class LocalEndpointHandler(BaseHandler):
    """Answer every SERVICE call by running its query on a local dataset."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset

    def http_open(self, req: Request) -> _OKResponse:
        if isinstance(req.data, bytes):
            form = req.data.decode()
        else:
            form = urlsplit(req.get_full_url()).query
        (query,) = parse_qs(form)["query"]
        results = self.dataset.query(query).serialize(format="json")
        assert results is not None
        return _OKResponse(results)


_SERVICE_DATA = """
@prefix : <http://example.org/> .
:a :p 1 , 2 ; :q 10 ; :r :b .
:b :p 3 ; :r :c .
:c :q 30 .
"""
_SERVICE_GRAPH_DATA = """
@prefix : <http://example.org/> .
:a :p 4 .
"""


def _service_query(body: str) -> str:
    return f"""
    PREFIX : <http://example.org/>
    SELECT * WHERE {{ SERVICE <http://example.org/sparql> {{ {body} }} }}
    """


def _rows(result: Result) -> Counter[frozenset]:
    return Counter(frozenset(row.items()) for row in result.bindings)


# The endpoint gets a SERVICE body other than a lone subquery inside SELECT
# REDUCED, which may drop a row that repeats the one before it, so only the lone
# subqueries give repeated rows.
_SERVICE_BODIES = [
    pytest.param("{ ?s :p ?o } UNION { ?s :q ?o }", id="union"),
    pytest.param("GRAPH :g { ?s ?p ?o }", id="graph"),
    pytest.param("?s :p ?o BIND(STR(?o) AS ?b)", id="bind"),
    pytest.param("VALUES ?s { :a } ?s :p ?o", id="values"),
    pytest.param("{ SELECT ?o WHERE { ?s :p ?o } }", id="group_with_subquery"),
    pytest.param("SELECT ?o WHERE { ?s :p ?o }", id="subquery"),
    pytest.param(
        "SELECT ?s (COUNT(?o) AS ?n) WHERE { ?s :p ?o }"
        " GROUP BY ?s HAVING (COUNT(?o) > 1)",
        id="grouped_subquery",
    ),
    pytest.param("SELECT ?s WHERE { ?s :p ?o }", id="subquery_with_repeated_rows"),
    pytest.param(
        "SELECT ?s (COUNT(?o) AS ?n) WHERE { ?s :p ?o }"
        " GROUP BY ?s ORDER BY ?s OFFSET 0 VALUES ?z { 1 2 }",
        id="grouped_subquery_with_values_clause",
    ),
    pytest.param(
        "?s :p ?o OPTIONAL { ?s :q ?w } MINUS { ?s :r :c }",
        id="optional_and_minus",
    ),
    pytest.param(
        "?s :p ?o OPTIONAL { ?s :q ?w FILTER(?o > 1) }", id="optional_with_filter"
    ),
    pytest.param("?s :p ?o FILTER(?o > 1)", id="filter"),
    pytest.param("?s :p ?o FILTER EXISTS { ?s :q ?w }", id="filter_exists"),
    pytest.param("?s :p ?o FILTER NOT EXISTS { ?s :q ?w }", id="filter_not_exists"),
    pytest.param(
        "?s :p ?o SERVICE <http://example.org/sparql> { ?s :q ?w }",
        id="nested_service",
    ),
    pytest.param("?s :r/:p ?o", id="property_path"),
    pytest.param("", id="empty"),
]


@pytest.mark.parametrize("body", _SERVICE_BODIES)
def test_service_roundtrip(body: str) -> None:
    """A SERVICE pattern remains the same over two successive parse and translate cycles."""
    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(_service_query(body)))
    )

    assert (
        translateAlgebra(algebra.translateQuery(parser.parseQuery(query_from_algebra)))
        == query_from_algebra
    )


@pytest.mark.parametrize("body", _SERVICE_BODIES)
def test_service_translation_returns_same_results(body: str) -> None:
    """The query translated from the algebra gets the same rows from the endpoint."""
    query = _service_query(body)
    dataset = Dataset()
    dataset.parse(format="turtle", data=_SERVICE_DATA)
    dataset.graph(URIRef("http://example.org/g")).parse(
        format="turtle", data=_SERVICE_GRAPH_DATA
    )
    opener = OpenerDirector()
    opener.add_handler(LocalEndpointHandler(dataset))

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )

    with context_urlopener(opener):
        expected = _rows(Graph().query(query))
        assert _rows(Graph().query(query_from_algebra)) == expected
    assert expected


@pytest.mark.parametrize(
    ("body", "clause"),
    [
        pytest.param("?s :p ?o BIND(STR(?o) AS ?b)", "BIND(", id="bind"),
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?n) WHERE { ?s :p ?o } GROUP BY ?s",
            "GROUP BY",
            id="group_by",
        ),
        pytest.param(
            "SELECT ?s WHERE { ?s :p ?o } GROUP BY ?s HAVING (COUNT(?o) > 1)",
            "HAVING",
            id="having",
        ),
    ],
)
def test_service_keeps_its_clauses(body: str, clause: str) -> None:
    """A clause in a SERVICE pattern stays there, for its endpoint to evaluate."""
    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(_service_query(body)))
    )

    (service,) = parser.parseQuery(query_from_algebra)[1].where.part
    assert clause in service.service_string


class UnreachableEndpointHandler(BaseHandler):
    """Fail every SERVICE call, as an endpoint that cannot be reached would."""

    def http_open(self, req: Request) -> None:
        raise URLError("unreachable")


def test_service_silent_translation_ignores_failed_call() -> None:
    """A SERVICE SILENT pattern stays silent, so a failed call gives one empty row."""
    query = _service_query("?s ?p ?o").replace("SERVICE", "SERVICE SILENT")
    opener = OpenerDirector()
    opener.add_handler(UnreachableEndpointHandler())

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query))
    )

    with context_urlopener(opener):
        assert _rows(Graph().query(query)) == Counter([frozenset()])
        assert _rows(Graph().query(query_from_algebra)) == Counter([frozenset()])


def test_service_with_algebra_body_raises() -> None:
    """A SERVICE body that is already algebra raises, rather than coming out empty."""
    query = algebra.translateQuery(
        parser.parseQuery(
            "SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }"
        )
    )
    service = query.algebra.p.p
    assert service.name == "ServiceGraphPattern"
    service["graph"] = algebra.BGP([(Variable("s"), Variable("p"), Variable("o"))])

    with pytest.raises(algebra.ExpressionNotCoveredException):
        translateAlgebra(query)


def test_filter_without_pattern_raises() -> None:
    """A Filter with no graph pattern under it raises, as no query gives one."""
    query = algebra.translateQuery(
        parser.parseQuery("SELECT * WHERE { ?s ?p ?o FILTER(?o > 1) }")
    )
    filter_ = query.algebra.p.p
    assert filter_.name == "Filter"
    filter_["p"] = None

    with pytest.raises(algebra.ExpressionNotCoveredException):
        translateAlgebra(query)


def test_service_binds_after_select_expressions() -> None:
    """
    BINDs in SERVICE patterns stay after SELECT expressions in earlier ones. A
    BIND must not be taken for a SELECT expression whose node has been freed.
    """
    subqueries = " ".join(
        "SERVICE <http://example.org/sparql> {"
        f" SELECT ?s (STR(?o) AS ?b{index}) WHERE {{ ?s ?p ?o }} }}"
        for index in range(10)
    )
    binds = " ".join(
        f"SERVICE <http://example.org/sparql> {{ ?s ?p ?o BIND(STR(?o) AS ?c{index}) }}"
        for index in range(5)
    )

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(
            parser.parseQuery(f"SELECT * WHERE {{ {subqueries} {binds} }}")
        )
    )

    assert query_from_algebra.count("BIND(") == 5


def test_sparql_group_concat():
    """Tests if GROUP_CONCAT correctly uses the separator keyword"""
    query = """
    PREFIX : <http://example.org/>

    SELECT ?subject (GROUP_CONCAT(?object; separator="")
                        AS ?concatenatedObjects)
    WHERE {
      VALUES (?subject ?object) {
        (:pred "a")
        (:pred "b")
        (:pred "c")
      }
    }
    GROUP BY ?subject
    """

    g = Graph()
    q = dict(g.query(query))
    assert q[URIRef("http://example.org/pred")] == Literal("abc")


def test_sparql_blank_node_comma():
    """Tests if blank nodes separated by commas are correctly parsed"""

    query = """
    PREFIX : <http://example.org/>

    SELECT ?s WHERE {
    ?s :hasIngredient [:name "chicken"], [:name "butter"] .
    } LIMIT 10
    """

    parse_results = parser.parseQuery(query)
    triples = parse_results[1]["where"].part[0].triples[0]
    s_count = sum(1 for i in range(0, len(triples), 3) if triples[i] == Variable("s"))
    assert s_count == 2, f"Found ?s as subject {s_count} times, expected 2"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * WHERE { ?x ?y ?z FILTER EXISTS"
        " { SERVICE <http://example.org/sparql> { FILTER EXISTS { ?s ?p ?o } } } }",
        "SELECT * WHERE { ?x ?y ?z BIND(EXISTS"
        " { SERVICE <http://example.org/sparql> { ?a ?b ?c FILTER NOT EXISTS { ?a ?p ?o } } }"
        " AS ?e) }",
        "SELECT * WHERE { ?x ?y ?z FILTER EXISTS"
        " { SERVICE <http://example.org/sparql> { ?a ?b ?c"
        " FILTER EXISTS { SELECT ?a WHERE { ?a ?p ?o } } } } }",
    ],
)
def test_exists_in_service_in_exists_keeps_its_pattern(query: str) -> None:
    """An EXISTS in a SERVICE body inside another EXISTS keeps its graph
    pattern when translated back to a query."""
    translated = translateAlgebra(algebra.translateQuery(parser.parseQuery(query)))
    assert "EXISTS {}" not in translated
    assert "?a ?p ?o" in translated or "?s ?p ?o" in translated
    assert (
        translateAlgebra(algebra.translateQuery(parser.parseQuery(translated)))
        == translated
    )


def test_blank_node_before_triple_separator() -> None:
    """A blank node at the end of a triple is separated from the "." that
    ends the triple, so that its label does not run on into the next triple:
    a blank node label may contain a "."."""
    graph = Graph().parse(
        format="turtle",
        data="""
        @prefix : <http://example.org/> .
        :x :p [ :q 1 ] , [ :q 2 ] .
        """,
    )
    query_text = """
    PREFIX : <http://example.org/>
    SELECT ?y ?z WHERE { :x :p [ :q ?y ] , [ :q ?z ] }
    """

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query_text))
    )

    assert sorted(graph.query(query_from_algebra)) == sorted(graph.query(query_text))


@pytest.mark.parametrize(
    "query_text",
    [
        "SELECT (IF(?t, 1, 0) AS ?c) WHERE { :x :t ?t }",
        "SELECT (SUBSTR(?s, STRLEN(?s) - 1) AS ?c) WHERE { :x :s ?s }",
        "SELECT (SUBSTR(?s, 1, STRLEN(?s) - 1) AS ?c) WHERE { :x :s ?s }",
    ],
)
def test_function_arguments(query_text: str) -> None:
    """IF with a variable as condition and SUBSTR with expressions as start
    and length are translated into the query text."""
    graph = Graph().parse(
        format="turtle",
        data="""
        @prefix : <http://example.org/> .
        :x :t true ; :n 1 ; :s "abc" .
        """,
    )
    query_text = "PREFIX : <http://example.org/>\n" + query_text

    query_from_algebra = translateAlgebra(
        algebra.translateQuery(parser.parseQuery(query_text))
    )

    assert list(graph.query(query_from_algebra)) == list(graph.query(query_text))


@pytest.mark.parametrize(
    ("query_text", "expected_substr", "expected_value"),
    [
        (
            'SELECT (SUBSTR("abc", 1, 0) AS ?x) WHERE {}',
            'SUBSTR("abc", "1"^^<http://www.w3.org/2001/XMLSchema#integer>, "0"^^<http://www.w3.org/2001/XMLSchema#integer>)',
            Literal(""),
        ),
        (
            'SELECT (SUBSTR("abc", 2, 0) AS ?x) WHERE {}',
            'SUBSTR("abc", "2"^^<http://www.w3.org/2001/XMLSchema#integer>, "0"^^<http://www.w3.org/2001/XMLSchema#integer>)',
            Literal(""),
        ),
        (
            'SELECT (SUBSTR("abc", 2, 1) AS ?x) WHERE {}',
            'SUBSTR("abc", "2"^^<http://www.w3.org/2001/XMLSchema#integer>, "1"^^<http://www.w3.org/2001/XMLSchema#integer>)',
            Literal("b"),
        ),
        (
            'SELECT (SUBSTR("abc", 1) AS ?x) WHERE {}',
            'SUBSTR("abc", "1"^^<http://www.w3.org/2001/XMLSchema#integer>)',
            Literal("abc"),
        ),
    ],
)
def test_substr_length_preserved(
    query_text: str, expected_substr: str, expected_value: Literal
) -> None:
    """An explicit zero length in SUBSTR is preserved instead of treated as omitted."""
    rebuilt = translateAlgebra(algebra.translateQuery(parser.parseQuery(query_text)))

    assert expected_substr in rebuilt
    assert list(Graph().query(query_text)) == [(expected_value,)]
    assert list(Graph().query(rebuilt)) == [(expected_value,)]


def test_substr_zero_decimal_length_preserved() -> None:
    """A zero decimal length literal in SUBSTR is preserved by translateAlgebra."""
    query_text = 'SELECT (SUBSTR("abc", 1, 0.0) AS ?x) WHERE {}'
    rebuilt = translateAlgebra(algebra.translateQuery(parser.parseQuery(query_text)))

    assert (
        'SUBSTR("abc", "1"^^<http://www.w3.org/2001/XMLSchema#integer>, "0.0"^^<http://www.w3.org/2001/XMLSchema#decimal>)'
        in rebuilt
    )
