"""
EXISTS evaluates its pattern with the current solution substituted into it
(SPARQL 1.1 section 18.6), so the values of that solution are visible
anywhere in the pattern, except to the variables a subquery does not project.
"""

from __future__ import annotations

import pytest

from rdflib import Graph, Literal, URIRef, Variable
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.algebra import translateAlgebra
from rdflib.plugins.sparql.sparql import FrozenBindings

DATA = """
@prefix : <http://example.org/> .
:a :p 1 .
:b :q 2 .
"""

PREFIX = "PREFIX : <http://example.org/> "


@pytest.fixture(scope="module")
def graph() -> Graph:
    return Graph().parse(data=DATA, format="turtle")


def _rows(graph: Graph, query: str) -> list[tuple[str, ...]]:
    return sorted(
        tuple(str(v) for v in row)  # type: ignore[union-attr]
        for row in graph.query(PREFIX + query)
    )


@pytest.mark.parametrize(
    ["query", "expected"],
    [
        pytest.param(
            "SELECT ?s { ?s :p ?o FILTER EXISTS { { FILTER(?o = 1) } } }",
            [("http://example.org/a",)],
            id="filter-in-nested-group",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o FILTER EXISTS { { { FILTER(?o = 1) } } } }",
            [("http://example.org/a",)],
            id="filter-in-deeper-group",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o FILTER NOT EXISTS { { FILTER(?o = 1) } } }",
            [],
            id="not-exists",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o FILTER EXISTS { ?t :q ?w { FILTER(?o = 1) } } }",
            [("http://example.org/a",)],
            id="after-a-triple-pattern",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o"
            " FILTER EXISTS { ?t :q ?w MINUS { ?t :p ?v } { FILTER(?o = 1) } } }",
            [("http://example.org/a",)],
            id="after-minus",
        ),
        pytest.param(
            "SELECT ?s ?e { ?s :p ?o BIND(EXISTS { { FILTER(?o = 1) } } AS ?e) }",
            [("http://example.org/a", "true")],
            id="bind",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o"
            " FILTER EXISTS { ?t :q ?w FILTER EXISTS { { FILTER(?o = 1) } } } }",
            [("http://example.org/a",)],
            id="nested-exists",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o"
            " FILTER EXISTS { BIND(2 AS ?o) FILTER EXISTS { FILTER(?o = 2) } } }",
            [("http://example.org/a",)],
            id="nested-exists-after-bind",
        ),
        pytest.param(
            "SELECT ?o { VALUES ?o { 2 } FILTER EXISTS { SELECT ?s { ?s :p ?o } } }",
            [("2",)],
            id="subquery-does-not-see-unprojected-variable",
        ),
        pytest.param(
            "SELECT ?o { VALUES ?o { 2 } FILTER EXISTS { SELECT ?o { ?s :p ?o } } }",
            [],
            id="subquery-sees-projected-variable",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { :a }"
            " FILTER EXISTS { SELECT ?s { ?s :p ?o FILTER(?s = ?x) } } }",
            [],
            id="subquery-filter-does-not-see-unprojected-variable",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { :a }"
            " FILTER EXISTS { SELECT * { ?s :p ?o FILTER(?s = ?x) } } }",
            [],
            id="select-star-subquery-filter-does-not-see-outer-variable",
        ),
        pytest.param(
            "SELECT ?n { VALUES ?n { 3 }"
            " FILTER EXISTS { SELECT (COUNT(*) AS ?n) { ?s ?p ?o } } }",
            [],
            id="subquery-result-must-agree-with-outer-value",
        ),
        pytest.param(
            "SELECT ?s { ?s :p ?o FILTER EXISTS"
            " { BIND(2 AS ?o) OPTIONAL { VALUES (?o ?hit) { (1 true) } }"
            " FILTER(BOUND(?hit)) } }",
            [],
            id="optional-after-bind-sees-new-value",
        ),
        pytest.param(
            "SELECT ?o { VALUES ?o { 2 }"
            " FILTER EXISTS { VALUES ?o { 2 } MINUS { SELECT ?o {} } } }",
            [],
            id="subquery-row-takes-outer-value",
        ),
        pytest.param(
            "SELECT ?o { VALUES ?o { 2 } FILTER EXISTS"
            " { { SELECT (NOW() AS ?a) {} } { SELECT (NOW() AS ?b) {} }"
            " FILTER(?a = ?b) } }",
            [("2",)],
            id="subqueries-share-now",
        ),
        pytest.param(
            "SELECT ?o { VALUES ?o { 1 2 }"
            " FILTER EXISTS { { SELECT ?o { FILTER EXISTS { FILTER(?o = 1) } } } } }",
            [("1",)],
            id="subquery-gets-value-of-projected-variable",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS { SELECT * {"
            " { SELECT * { FILTER(!BOUND(?x)) } } FILTER(BOUND(?x)) } } }",
            [],
            id="nested-select-star-does-not-project-filter-variable",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS { SELECT * {"
            " { SELECT * { FILTER(!BOUND(?x)) } } { FILTER(!BOUND(?x)) } } } }",
            [("1",)],
            id="nested-select-star-filter-variable-stays-hidden",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS { { BIND(2 AS ?x) } } }",
            [("1",)],
            id="bind-to-outer-variable-in-nested-group",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 }"
            " FILTER EXISTS { { BIND(2 AS ?x) } UNION { { FILTER(!BOUND(?x)) } } } }",
            [("1",)],
            id="bind-to-outer-variable-in-union",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 }"
            " FILTER EXISTS { ?t :q ?x { BIND(1 AS ?x) } } }",
            [],
            id="bind-conflicts-with-a-triple-pattern",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 }"
            " FILTER EXISTS { { SELECT ?y {} } BIND(?x AS ?z) FILTER(?z = 1) } }",
            [("1",)],
            id="bind-after-subquery-sees-outer-value",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS"
            " { OPTIONAL { SELECT ?s { ?s :p ?o } } BIND(?x AS ?z) FILTER(?z = 1) } }",
            [("1",)],
            id="bind-after-optional-subquery-sees-outer-value",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS"
            " { { OPTIONAL { SELECT ?s { ?s :p ?o } } FILTER(?x = 1) } } }",
            [("1",)],
            id="filter-after-optional-subquery-sees-outer-value",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS { { OPTIONAL"
            " { SELECT ?s { ?s :p ?o } } FILTER EXISTS { FILTER(?x = 1) } } } }",
            [("1",)],
            id="exists-after-optional-subquery-sees-outer-value",
        ),
        pytest.param(
            "SELECT ?x { VALUES ?x { 1 } FILTER EXISTS { SELECT ?s { ?s :p ?o"
            " OPTIONAL { SELECT ?t { ?t :q ?w } } BIND(?x AS ?z) FILTER(?z = 1) } } }",
            [],
            id="bind-after-optional-subquery-in-subquery-does-not-see-outer-value",
        ),
    ],
)
def test_exists_substitutes_the_solution(
    graph: Graph, query: str, expected: list[tuple[str, ...]]
) -> None:
    assert _rows(graph, query) == expected


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * { BIND(1 AS ?x) }",
        "SELECT ?x { VALUES ?x { 1 }"
        " FILTER EXISTS { SELECT * { { FILTER(?x = 1) } BIND(2 AS ?y) } } }",
        "SELECT ?x { VALUES ?x { :a }"
        " FILTER EXISTS { SELECT * { ?s :p ?o FILTER(?s = ?x) } } }",
    ],
)
def test_select_star_round_trip(graph: Graph, query: str) -> None:
    # translateAlgebra must not list a variable that SELECT * only uses in
    # an expression, as EXISTS would then substitute it into the subquery.
    rendered = translateAlgebra(prepareQuery(PREFIX + query))
    assert _rows(graph, rendered) == _rows(graph, query)


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> None:
    solution = {
        Variable("s"): URIRef("http://example.org/s"),
        Variable("p"): URIRef("http://example.org/p"),
        Variable("x"): Literal(2),
    }
    monkeypatch.setattr(
        "rdflib.plugins.sparql.evaluate._callService",
        lambda ctx, url, query: [FrozenBindings(ctx, solution)],
    )


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * { SERVICE :sparql { ?s ?p ?x } }",
        "SELECT * { SERVICE :sparql { ?s ?p ?x } BIND(3 AS ?z) }",
        "SELECT * { SERVICE :sparql { ?s ?p ?x } BIND(3 AS ?z) FILTER(!BOUND(?q)) }",
        "SELECT * { { SELECT * { SERVICE :sparql { ?s ?p ?x } } } BIND(3 AS ?z) }",
        "SELECT * { { SELECT * { SERVICE :sparql { ?s ?p ?x } BIND(3 AS ?z) } } }",
    ],
)
def test_select_star_round_trip_keeps_service_variables(
    graph: Graph, service: None, query: str
) -> None:
    prepared = prepareQuery(PREFIX + query)
    rendered = translateAlgebra(prepared)
    bindings = graph.query(prepared).bindings
    assert {"s", "p", "x"} <= {str(v) for v in bindings[0]}
    assert graph.query(rendered).bindings == bindings


def test_service_in_nested_select_star_must_agree_with_outer_value(
    graph: Graph, service: None
) -> None:
    query = (
        "SELECT ?x { VALUES ?x { 1 2 } FILTER EXISTS"
        " { SELECT * { { SELECT * { SERVICE :sparql { ?s ?p ?x } } } } } }"
    )
    assert _rows(graph, query) == [("2",)]


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * { VALUES ?z { 3 } FILTER(?x = 1) }",
        "SELECT * { { SELECT * { VALUES ?z { 3 } FILTER(?x = 1) } } }",
    ],
)
def test_select_star_round_trip_keeps_initial_bindings(
    graph: Graph, query: str
) -> None:
    init = {"x": Literal(1)}
    prepared = prepareQuery(query)
    bindings = graph.query(prepared, initBindings=init).bindings
    assert bindings == [{Variable("x"): Literal(1), Variable("z"): Literal(3)}]
    rendered = translateAlgebra(prepared)
    assert graph.query(rendered, initBindings=init).bindings == bindings
