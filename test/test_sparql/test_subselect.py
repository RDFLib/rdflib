from collections import Counter

import pytest

from rdflib import RDFS, Dataset, Graph, Literal, URIRef
from rdflib.graph import ReadOnlyGraphAggregate

_graph_with_label = Graph()
_graph_with_label.add(
    (URIRef("http://example.com/something"), RDFS.label, Literal("Some label"))
)


def test_select_star_sub_select():
    """
    This tests the fix for a bug which returned no results when using `SELECT *` in the
      parent of a sub-select using `SELECT *`.
    """
    results = list(
        _graph_with_label.query("""
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT *
            WHERE {
                {
                    SELECT *
                    WHERE {
                        [] rdfs:label ?label.
                    }
                }
            }
            """)
    )

    assert len(results) == 1
    assert results[0].asdict() == {"label": Literal("Some label")}


def test_select_star_multiple_sub_select_star():
    """
    Ensure that we can define select * in multiple sub-selects and still select * (all)
      of the variables out in the parent.
    """
    results = list(
        _graph_with_label.query("""
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT *
            WHERE {
                {
                    SELECT *
                    WHERE {
                        [] rdfs:label ?label.
                    }
                }

                {
                    SELECT *
                    WHERE {
                        [] rdfs:label ?label2.
                    }
                }
            }
            """)
    )

    assert len(results) == 1
    assert results[0].asdict() == {
        "label": Literal("Some label"),
        "label2": Literal("Some label"),
    }


def test_select_star_multiple_sub_select_mixed_projections():
    """
    Ensure that we can define select * from one sub-select and define
    projected variables on another sub-select and still select * out of the parent.
    """
    results = list(
        _graph_with_label.query("""
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT *
            WHERE {
                {
                    SELECT *
                    WHERE {
                        [] rdfs:label ?label.
                    }
                }

                {
                    SELECT ?label2
                    WHERE {
                        [] rdfs:label ?label2.
                    }
                }
            }
            """)
    )

    assert len(results) == 1
    assert results[0].asdict() == {
        "label": Literal("Some label"),
        "label2": Literal("Some label"),
    }


def test_select_star_multiple_sub_select_defined_projections():
    """
    Ensure that we can define select * from multiple sub-selects which define
    projected variables.
    """
    results = list(
        _graph_with_label.query("""
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT *
            WHERE {
                {
                    SELECT ?label
                    WHERE {
                        [] rdfs:label ?label.
                    }
                }

                {
                    SELECT ?label2
                    WHERE {
                        [] rdfs:label ?label2.
                    }
                }
            }
            """)
    )

    assert len(results) == 1
    assert results[0].asdict() == {
        "label": Literal("Some label"),
        "label2": Literal("Some label"),
    }


_PEOPLE = """
PREFIX : <http://example.org/>
:a a :Person ; :age 1 ; :friend :b, :c .
:b a :Person ; :age 2 ; :friend :c .
:c a :Person ; :age 3 .
"""


def _rows(graph, query, **kwargs):
    """The solutions, with IRIs cut to their last character."""
    return Counter(
        " ".join(f"{k}={v[-1]}" for k, v in sorted(row.asdict().items()))
        for row in graph.query(f"PREFIX : <http://example.org/> {query}", **kwargs)
    )


@pytest.mark.parametrize("wrapper", ["{ %s }", "OPTIONAL { %s }"])
@pytest.mark.parametrize(
    ["subquery", "expected"],
    [
        pytest.param(
            "SELECT (COUNT(?f) AS ?n) { ?p :friend ?f }",
            ["n=3 p=a", "n=3 p=b", "n=3 p=c"],
            id="count",
        ),
        pytest.param(
            "SELECT (MAX(?age) AS ?n) { ?p :age ?age }",
            ["n=3 p=a", "n=3 p=b", "n=3 p=c"],
            id="max",
        ),
        pytest.param(
            "SELECT ?age { ?p :age ?age FILTER(?age < 3) }",
            ["age=1 p=a", "age=1 p=b", "age=1 p=c"]
            + ["age=2 p=a", "age=2 p=b", "age=2 p=c"],
            id="variable-not-projected",
        ),
        pytest.param(
            "SELECT ?p (COUNT(?x) AS ?n) "
            "{ ?x a :Person OPTIONAL { ?x :friend ?p } } GROUP BY ?p",
            # :c has no friend, so its group leaves ?p unbound and joins with all
            ["n=1 p=a", "n=1 p=b", "n=1 p=b", "n=1 p=c", "n=2 p=c"],
            id="group-with-unbound-key",
        ),
        pytest.param(
            "SELECT (COUNT(?p) AS ?n) { ?p :age ?age } GROUP BY (?age > 1)",
            ["n=1 p=a", "n=1 p=b", "n=1 p=c", "n=2 p=a", "n=2 p=b", "n=2 p=c"],
            id="group-by-expression",
        ),
    ],
)
def test_subquery_does_not_see_outer_bindings(wrapper, subquery, expected):
    """
    A subquery is evaluated before the query around it.
    https://www.w3.org/TR/sparql11-query/#subqueries
    """
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = "SELECT * { ?p a :Person " + wrapper % subquery + " }"
    assert _rows(graph, query) == Counter(expected)


@pytest.mark.parametrize(
    ["subquery", "expected"],
    [
        pytest.param(
            "SELECT ?p ?age { ?p :age ?age } ORDER BY ?age LIMIT 1",
            ["age=1 p=a", "p=b", "p=c"],
            id="limit",
        ),
        pytest.param(
            "SELECT ?p ?age { ?p :age ?age } ORDER BY ?age OFFSET 1",
            ["p=a", "age=2 p=b", "age=3 p=c"],
            id="offset",
        ),
        pytest.param(
            "SELECT ?p (COUNT(?f) AS ?n) { ?p :friend ?f } GROUP BY ?p",
            ["n=2 p=a", "n=1 p=b", "p=c"],
            id="shared-group-key",
        ),
    ],
)
def test_optional_subquery_joins_on_projected_variable(subquery, expected):
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = "SELECT * { ?p a :Person OPTIONAL { " + subquery + " } }"
    assert _rows(graph, query) == Counter(expected)


@pytest.mark.parametrize(
    ["group", "expected"],
    [
        pytest.param(
            "{ SELECT (MAX(?age) AS ?n) { ?x :age ?age } } ?p :age ?n",
            ["p=a", "p=b", "n=3 p=c"],
            id="not-projected",
        ),
        pytest.param(
            "{ SELECT ?p ?x { ?x a :Person OPTIONAL { ?x :friend ?p } } } ?p :age ?n",
            # ?x=:c leaves ?p unbound, so it joins with every person
            ["n=1 p=a x=c", "n=2 p=b x=a", "n=2 p=b x=c"]
            + ["n=3 p=c x=a", "n=3 p=c x=b", "n=3 p=c x=c"],
            id="projected-but-unbound",
        ),
        pytest.param(
            "?q :age ?n MINUS { SELECT (COUNT(?f) AS ?c) { ?x :friend ?f } }",
            [f"n={n} p={p} q={q}" for p in "abc" for q, n in ("a1", "b2", "c3")],
            id="minus-shares-no-variable",
        ),
    ],
)
def test_outer_value_stays_bound_around_subquery(group, expected):
    """The rest of the group still has to match the outer solution."""
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = "SELECT * { ?p a :Person OPTIONAL { " + group + " } }"
    assert _rows(graph, query) == Counter(expected)


def test_subquery_result_must_match_outer_value():
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = "SELECT * { ?q :age ?n { SELECT (MAX(?age) AS ?n) { ?p :age ?age } } }"
    assert _rows(graph, query) == Counter(["n=3 q=c"])


def test_unbound_group_key_of_subquery_is_not_counted():
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = """SELECT (COUNT(?f) AS ?n) {
        SELECT ?f { ?p a :Person OPTIONAL { ?p :friend ?f } } GROUP BY ?f
    }"""
    assert _rows(graph, query) == Counter(["n=2"])


def test_subquery_in_graph_is_evaluated_for_each_graph():
    dataset = Dataset()
    dataset.parse(
        data="""
        PREFIX : <http://example.org/>
        :g { :a a :Person ; :age 1 . :b a :Person ; :age 2 }
        :h { :a a :Person ; :age 5 }
        """,
        format="trig",
    )
    query = """SELECT * { GRAPH ?g {
        ?p a :Person { SELECT (MAX(?age) AS ?n) { ?p :age ?age } }
    } }"""
    assert _rows(dataset, query) == Counter(
        ["g=g n=2 p=a", "g=g n=2 p=b", "g=h n=5 p=a"]
    )


def test_subquery_on_graph_aggregate():
    """A ReadOnlyGraphAggregate can't be hashed."""
    graph = ReadOnlyGraphAggregate([Graph().parse(data=_PEOPLE, format="turtle")])
    query = "SELECT * { ?p a :Person { SELECT (MAX(?age) AS ?n) { ?p :age ?age } } }"
    assert _rows(graph, query) == Counter(["n=3 p=a", "n=3 p=b", "n=3 p=c"])


def test_subquery_is_read_only_as_needed():
    class CountingGraph(Graph):
        read = 0

        def triples(self, triple):
            for found in super().triples(triple):
                self.read += 1
                yield found

    graph = CountingGraph()
    for i in range(100):
        graph.add((URIRef(f"http://example.org/{i}"), RDFS.label, Literal(i)))

    subquery = "{ SELECT ?s ?o { ?s ?p ?o } }"
    assert (
        len(graph.query(f"SELECT * {{ VALUES ?x {{ 1 2 }} {subquery} }} LIMIT 1")) == 1
    )
    assert graph.read < 10
    # The second value of ?x gets the rows read for the first one and the rest
    query = f"SELECT * {{ VALUES ?x {{ 1 2 }} {subquery} }} LIMIT 150"
    graph.read = 0
    assert len(set(graph.query(query))) == 150
    assert graph.read == 100


def test_subquery_sees_init_bindings():
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = (
        "SELECT ?q ?n { ?q a :Person { SELECT (COUNT(?f) AS ?n) { ?p :friend ?f } } }"
    )
    init = {"p": URIRef("http://example.org/a")}
    assert _rows(graph, query, initBindings=init) == Counter(
        ["n=2 q=a", "n=2 q=b", "n=2 q=c"]
    )


def test_subquery_in_exists_sees_outer_bindings():
    """EXISTS substitutes the current solution, so ?p is fixed before LIMIT."""
    graph = Graph().parse(data=_PEOPLE, format="turtle")
    query = """SELECT * { ?p a :Person FILTER EXISTS {
        SELECT ?p { ?p :friend ?f } ORDER BY ?p LIMIT 1
    } }"""
    assert _rows(graph, query) == Counter(["p=a", "p=b"])
