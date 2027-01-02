"""
Verify evaluation of BIND expressions of different types. See
<http://www.w3.org/TR/sparql11-query/#rExpression>.
"""

import pytest

from rdflib import Graph, Literal, URIRef, Variable
from rdflib.plugins.sparql import prepareQuery


def get_bind_tests():
    base = "http://example.org/"
    g = Graph()
    g.add((URIRef(base + "thing"), URIRef(base + "ns#comment"), Literal("anything")))

    def check(expr, var, obj):
        r = g.query(
            """
                prefix : <http://example.org/ns#>
                select * where { ?s ?p ?o . %s } """
            % expr
        )
        assert r.bindings[0][Variable(var)] == obj

    yield (check, 'bind("thing" as ?name)', "name", Literal("thing"))

    yield (
        check,
        "bind(<http://example.org/other> as ?other)",
        "other",
        URIRef("http://example.org/other"),
    )

    yield (
        check,
        "bind(:Thing as ?type)",
        "type",
        URIRef("http://example.org/ns#Thing"),
    )


@pytest.mark.parametrize("checker, expr, var, obj", list(get_bind_tests()))
def test_bind(checker, expr, var, obj) -> None:
    checker(expr, var, obj)


@pytest.mark.parametrize(
    "query",
    [
        pytest.param('SELECT ?x { BIND("a" AS ?x) BIND("b" AS ?x) }', id="issue"),
        pytest.param(
            "SELECT ?x { ?s ?p ?o OPTIONAL { ?s ?q ?x } BIND(1 AS ?x) }",
            id="bad-optional",
        ),
        pytest.param("SELECT ?x { VALUES ?x { 1 } BIND(1 AS ?x) }", id="bad-values"),
        pytest.param(
            "SELECT ?g { GRAPH ?g { ?s ?p ?o } BIND(1 AS ?g) }", id="bad-graph"
        ),
        pytest.param(
            "SELECT ?x { { SELECT ?x { ?x ?p ?o } } BIND(1 AS ?x) }", id="bad-subselect"
        ),
        pytest.param("SELECT ?x { ?s <urn:p>+ ?x BIND(1 AS ?x) }", id="bad-path"),
        pytest.param("SELECT ?x { ?s ?x ?o BIND(1 AS ?x) }", id="bad-predicate"),
        pytest.param(
            "SELECT ?x { { SELECT DISTINCT ?x { ?x ?p ?o } } BIND(1 AS ?x) }",
            id="bad-subselect-distinct",
        ),
        pytest.param(
            "SELECT ?x { { SELECT ?x { ?x ?p ?o } LIMIT 1 } BIND(1 AS ?x) }",
            id="bad-subselect-limit",
        ),
        pytest.param(
            "SELECT ?s { ?s ?p ?o FILTER EXISTS { ?s ?p ?x BIND(1 AS ?x) } }",
            id="bad-in-exists",
        ),
        pytest.param("SELECT * { VALUES ?x { } BIND(1 AS ?x) }", id="bad-empty-values"),
        pytest.param(
            "SELECT * { { SELECT * { VALUES ?x { } } } BIND(1 AS ?x) }",
            id="bad-subselect-empty-values",
        ),
    ],
)
def test_bind_to_variable_already_in_scope_is_rejected(query: str) -> None:
    # https://github.com/RDFLib/rdflib/issues/2287
    with pytest.raises(ValueError, match="already in scope"):
        prepareQuery(query)


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            "SELECT ?y { ?s ?p ?x BIND(?x AS ?y) BIND(?y AS ?z) }", id="ok-chain"
        ),
        pytest.param(
            "SELECT ?x { ?s ?p ?o FILTER(?x = 1) BIND(1 AS ?x) }", id="ok-filter-only"
        ),
        pytest.param(
            "SELECT ?x { ?s ?p ?o MINUS { ?s ?p ?x } BIND(1 AS ?x) }", id="ok-minus"
        ),
        pytest.param(
            "SELECT ?x { { BIND(1 AS ?y) } ?s ?p ?o BIND(2 AS ?z) }",
            id="ok-after-group",
        ),
        pytest.param("SELECT ?x { _:b ?p ?o BIND(1 AS ?x) }", id="ok-bnode"),
        pytest.param(
            "SELECT ?x { ?s ?p ?o OPTIONAL { ?s ?q ?x } }", id="ok-optional-inner"
        ),
        pytest.param(
            "SELECT ?x { { SELECT ?s { ?s ?p ?x } } BIND(1 AS ?x) }",
            id="ok-subselect-hidden",
        ),
        pytest.param(
            "SELECT ?x { ?s ?p ?o FILTER EXISTS { ?s ?p ?x } BIND(1 AS ?x) }",
            id="ok-exists",
        ),
        pytest.param("SELECT * { VALUES ?x { } BIND(1 AS ?y) }", id="ok-empty-values"),
        pytest.param(
            "SELECT * { { SELECT * { ?s ?p ?o FILTER(?x = 1) } } BIND(1 AS ?x) }",
            id="ok-select-star-filter-only",
        ),
        pytest.param(
            "SELECT * { { SELECT ?s { ?s ?p ?x } LIMIT 1 } BIND(1 AS ?x) }",
            id="ok-subselect-limit-hidden",
        ),
    ],
)
def test_bind_to_variable_not_in_scope_is_accepted(query: str) -> None:
    prepareQuery(query)


def test_bind_to_variable_already_in_scope_in_update_is_rejected() -> None:
    with pytest.raises(ValueError, match="already in scope"):
        Graph().update("INSERT { ?s ?p ?x } WHERE { ?s ?p ?x BIND(1 AS ?x) }")


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("SELECT (1 AS ?X) (1 AS ?X) {}", id="duplicate-alias"),
        pytest.param("SELECT (1 AS ?X) { SELECT (2 AS ?X) {} }", id="subselect"),
        pytest.param("SELECT (1 AS ?x) { ?s ?p ?x }", id="where"),
        pytest.param(
            "SELECT (1 AS ?x) { ?s ?p ?o OPTIONAL { ?s ?q ?x } }", id="optional"
        ),
        pytest.param("SELECT (2 AS ?x) { BIND(1 AS ?x) }", id="bind"),
        pytest.param(
            "SELECT (COUNT(?o) AS ?s) { ?s ?p ?o } GROUP BY ?s", id="group-key"
        ),
        pytest.param("SELECT (1 AS ?o) { SELECT * { ?s ?p ?o } }", id="select-star"),
        pytest.param(
            "SELECT (COUNT(*) AS ?k) { VALUES ?x { 1 2 } } GROUP BY (?x AS ?k)",
            id="group-key-alias",
        ),
        pytest.param("SELECT (1 AS ?x) { VALUES ?x { } }", id="empty-values"),
    ],
)
def test_select_expression_variable_already_in_scope_is_rejected(query: str) -> None:
    with pytest.raises(ValueError, match="already in scope"):
        prepareQuery(query)


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("SELECT (1 AS ?x) { ?s ?p ?o FILTER(?x) }", id="filter-only"),
        pytest.param("SELECT (1 AS ?a) (?a + 1 AS ?b) {}", id="use-earlier-alias"),
        pytest.param(
            "SELECT (COUNT(?x) AS ?x) { ?s ?p ?x }", id="implicit-group-hides-where"
        ),
        pytest.param(
            "SELECT ?s (COUNT(?o) AS ?o) { ?s ?p ?o } GROUP BY ?s",
            id="ungrouped-var",
        ),
        pytest.param(
            "SELECT (1 AS ?y) { SELECT ?s { ?s ?p ?y } }", id="subselect-hidden"
        ),
        pytest.param(
            "SELECT (1 AS ?x) { SELECT * { ?s ?p ?o FILTER(?x = 1) } }",
            id="select-star-filter-only",
        ),
        pytest.param(
            "SELECT (1 AS ?x) { SELECT * { ?s ?p ?o MINUS { ?s ?q ?x } } }",
            id="select-star-minus-only",
        ),
        pytest.param(
            "SELECT ?k (COUNT(*) AS ?c) { VALUES ?x { 1 2 } } GROUP BY (?x AS ?k)",
            id="group-key-alias-other-name",
        ),
    ],
)
def test_select_expression_variable_not_in_scope_is_accepted(query: str) -> None:
    prepareQuery(query)


@pytest.mark.parametrize(
    ["pattern", "expected"],
    [
        pytest.param(
            "{ BIND(:A AS ?level) BIND(1 AS ?n) }"
            " UNION { BIND(:B AS ?level) BIND(2 AS ?n) }",
            {("x", "A", 1), ("y", "B", 2)},
            id="join-union",
        ),
        pytest.param(
            "{ SELECT (:B AS ?level) (2 AS ?n) {} }",
            {("y", "B", 2)},
            id="join-subselect",
        ),
        pytest.param(
            "OPTIONAL { BIND(:B AS ?level) BIND(2 AS ?n) }",
            {("x", "A", None), ("y", "B", 2)},
            id="optional",
        ),
        pytest.param(
            "{ BIND(2 AS ?n) OPTIONAL { BIND(:B AS ?level) } }",
            {("y", "B", 2)},
            id="optional-in-nested-group",
        ),
    ],
)
def test_bind_in_group_must_agree_with_outer_binding(
    pattern: str, expected: set[tuple[str, str, int | None]]
) -> None:
    """
    Only compatible solutions are joined, see
    <https://www.w3.org/TR/sparql11-query/#sparqlAlgebra>.
    """
    base = "http://example.org/"
    g = Graph().parse(data=f"@prefix : <{base}> . :x a :A . :y a :B .", format="turtle")
    result = g.query(
        f"PREFIX : <{base}> SELECT ?x ?level ?n {{ ?x a ?level . {pattern} }}"
    )
    assert sorted(result) == sorted(
        (URIRef(base + x), URIRef(base + level), None if n is None else Literal(n))
        for x, level, n in expected
    )
