from __future__ import annotations

import datetime
import itertools
import logging
import types
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import pytest
from pytest import MonkeyPatch

import rdflib.plugins.sparql
import rdflib.plugins.sparql.operators
import rdflib.plugins.sparql.parser
from rdflib import BNode, Dataset, Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDF, RDFS, XSD, Namespace
from rdflib.plugins.sparql import prepareQuery, sparql
from rdflib.plugins.sparql.algebra import translateQuery
from rdflib.plugins.sparql.evaluate import evalPart
from rdflib.plugins.sparql.evalutils import _eval
from rdflib.plugins.sparql.parser import expandUnicodeEscapes, parseQuery
from rdflib.plugins.sparql.parserutils import CompValue, prettify_parsetree, value
from rdflib.plugins.sparql.sparql import (
    FrozenBindings,
    NotBoundError,
    QueryContext,
    SPARQLError,
)
from rdflib.query import Result, ResultRow
from rdflib.term import Identifier, Variable
from test.utils import eq_
from test.utils.namespace import EGDC
from test.utils.result import assert_bindings_collections_equal


def test_graph_prefix():
    """
    This is issue https://github.com/RDFLib/rdflib/issues/313
    """

    g1 = Graph()
    g1.parse(
        data="""
    @prefix : <urn:ns1:> .
    :foo <p> 42.
    """,
        format="n3",
    )

    g2 = Graph()
    g2.parse(
        data="""
    @prefix : <urn:somethingelse:> .
    <urn:ns1:foo> <p> 42.
    """,
        format="n3",
    )

    assert isomorphic(g1, g2)

    q_str = """
    PREFIX : <urn:ns1:>
    SELECT ?val
    WHERE { :foo ?p ?val }
    """
    q_prepared = prepareQuery(q_str)

    expected = [(Literal(42),)]

    eq_(list(g1.query(q_prepared)), expected)
    eq_(list(g2.query(q_prepared)), expected)

    eq_(list(g1.query(q_str)), expected)
    eq_(list(g2.query(q_str)), expected)


def test_variable_order():
    g = Graph()
    g.add((URIRef("http://foo"), URIRef("http://bar"), URIRef("http://baz")))
    res = g.query("SELECT (42 AS ?a) ?b { ?b ?c ?d }")

    row = list(res)[0]
    print(row)
    assert len(row) == 2
    assert row[0] == Literal(42)
    assert row[1] == URIRef("http://foo")


def test_sparql_bnodelist():
    """

    syntax tests for a few corner-cases not touched by the
    official tests.

    """

    prepareQuery("select * where { ?s ?p ( [] ) . }")
    prepareQuery("select * where { ?s ?p ( [ ?p2 ?o2 ] ) . }")
    prepareQuery("select * where { ?s ?p ( [ ?p2 ?o2 ] [] ) . }")
    prepareQuery("select * where { ?s ?p ( [] [ ?p2 ?o2 ] [] ) . }")


@pytest.mark.xfail(
    raises=AssertionError,
    reason="Object lists combined with predicate-object lists does not seem to work.",
)
def test_sparql_polist():
    """

    syntax tests for equivalence object and predicate-object lists

    """

    g = Graph()
    g.parse(
        data="""
    @prefix : <urn:ns1:> .
    :s :p [ :v 1 ], [ :v 2].
    """,
        format="turtle",
    )

    qres1 = g.query("PREFIX : <urn:ns1:> select * where { ?s :p [ ], [ ] . }")
    qres2 = g.query("PREFIX : <urn:ns1:> select * where { ?s :p [ ]; :p [ ] . }")
    assert_bindings_collections_equal(qres1.bindings, qres2.bindings)

    qres3 = g.query(
        "PREFIX : <urn:ns1:> select ?v1 ?v2 where { ?s :p [ :v ?v1 ], [ :v ?v2] . }"
    )
    qres4 = g.query(
        "PREFIX : <urn:ns1:> select ?v1 ?v2 where { ?s :p [ :v ?v1 ]; :p [ :v ?v2 ] . }"
    )
    assert_bindings_collections_equal(qres3.bindings, qres4.bindings)


def test_complex_sparql_construct():
    g = Graph()
    q = """select ?subject ?study ?id where {
    ?s a <urn:Person>;
      <urn:partOf> ?c;
      <urn:hasParent> ?mother, ?father;
      <urn:id> [ a <urn:Identifier>; <urn:has-value> ?id].
    }"""
    g.query(q)


def test_sparql_update_with_bnode():
    """
    Test if the blank node is inserted correctly.
    """
    graph = Graph()
    graph.update("INSERT DATA { _:blankA <urn:type> <urn:Blank> }")
    for t in graph.triples((None, None, None)):
        assert isinstance(t[0], BNode)
        eq_(t[1].n3(), "<urn:type>")
        eq_(t[2].n3(), "<urn:Blank>")


def test_sparql_update_with_bnode_serialize_parse():
    """
    Test if the blank node is inserted correctly, can be serialized and parsed.
    """
    graph = Graph()
    graph.update("INSERT DATA { _:blankA <urn:type> <urn:Blank> }")
    string = graph.serialize(format="ntriples")
    raised = False
    try:
        Graph().parse(data=string, format="ntriples")
    except Exception as e:  # noqa: F841
        raised = True
    assert not raised


def test_bindings():
    layer_0 = sparql.Bindings(d={"v": 1, "bar": 2})
    layer_1 = sparql.Bindings(outer=layer_0, d={"v": 3})

    assert layer_0["v"] == 1
    assert layer_1["v"] == 3
    assert layer_1["bar"] == 2

    assert "foo" not in layer_0
    assert "v" in layer_0
    assert "bar" in layer_1

    # XXX This might not be intendet behaviour
    #     but is kept for compatibility for now.
    assert len(layer_1) == 3


def test_named_filter_graph_query():
    g = Dataset(default_union=True)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)
    ex = Namespace("https://ex.com/")
    g.bind("ex", ex)
    g.get_context(ex.g1).parse(
        format="turtle",
        data=f"""
    PREFIX ex: <{str(ex)}>
    PREFIX rdfs: <{str(RDFS)}>
    ex:Boris rdfs:label "Boris" .
    ex:Susan rdfs:label "Susan" .
    """,
    )
    g.get_context(ex.g2).parse(
        format="turtle",
        data=f"""
    PREFIX ex: <{str(ex)}>
    ex:Boris a ex:Person .
    """,
    )

    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ex:g1 { ?a rdfs:label ?l } ?a a ?type }",
            initNs={"ex": ex},
        )
    ) == [(Literal("Boris"),)]
    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ex:g1 { ?a rdfs:label ?l } FILTER EXISTS { ?a a ?type }}",
            initNs={"ex": ex},
        )
    ) == [(Literal("Boris"),)]
    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ex:g1 { ?a rdfs:label ?l } FILTER NOT EXISTS { ?a a ?type }}",
            initNs={"ex": ex},
        )
    ) == [(Literal("Susan"),)]
    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ?g { ?a rdfs:label ?l } ?a a ?type }",
            initNs={"ex": ex},
        )
    ) == [(Literal("Boris"),)]
    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ?g { ?a rdfs:label ?l } FILTER EXISTS { ?a a ?type }}",
            initNs={"ex": ex},
        )
    ) == [(Literal("Boris"),)]
    assert list(
        g.query(
            "SELECT ?l WHERE { GRAPH ?g { ?a rdfs:label ?l } FILTER NOT EXISTS { ?a a ?type }}",
            initNs={"ex": ex},
        )
    ) == [(Literal("Susan"),)]


@pytest.mark.parametrize("graph", ["ex:g", "?g"])
@pytest.mark.parametrize(
    "pattern",
    [
        "BIND(EXISTS { ?s ex:p ?o } AS ?e)",
        "FILTER EXISTS { ?s ex:p ?o } BIND(true AS ?e)",
    ],
    ids=["bind", "filter"],
)
def test_exists_inside_graph_block(graph: str, pattern: str) -> None:
    """
    This is issue https://github.com/RDFLib/rdflib/issues/3585

    The solutions of the join with the sub-select share one context. Once
    the first one left the GRAPH block, EXISTS ran on the default graph for
    the others.
    """
    ex = Namespace("https://ex.com/")
    ds = Dataset()
    for s in (ex.s1, ex.s2, ex.s3):
        ds.graph(ex.g).add((s, ex.p, ex.o))

    result = ds.query(
        f"""
        SELECT ?s ?e WHERE {{ GRAPH {graph} {{
            {{ SELECT DISTINCT ?o WHERE {{ ?x ex:p ?o }} }}
            ?s ex:p ?o .
            {pattern}
        }} }}
        """,
        initNs={"ex": ex},
    )

    assert sorted(result) == [
        (ex.s1, Literal(True)),
        (ex.s2, Literal(True)),
        (ex.s3, Literal(True)),
    ]


@pytest.mark.parametrize(
    "where",
    [
        "GRAPH ex:g { BIND(NOW() AS ?inner) } BIND(NOW() AS ?outer)",
        "GRAPH ?g { BIND(NOW() AS ?inner) } BIND(NOW() AS ?outer)",
        "BIND(NOW() AS ?outer) { SELECT (NOW() AS ?inner) WHERE {} }",
    ],
    ids=["graph", "graph-variable", "subselect"],
)
def test_now_is_one_time_per_query(monkeypatch: MonkeyPatch, where: str) -> None:
    """
    Every NOW() in one query execution returns the same time, also inside a
    GRAPH block or a sub-select, which evaluate on contexts of their own.
    https://www.w3.org/TR/sparql11-query/#func-now

    The clock moves on by a second at each reading, so a context that reads it
    again gets a different time.
    """
    seconds = itertools.count()
    start = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)

    class Clock:
        @staticmethod
        def now(tz: datetime.tzinfo | None = None) -> datetime.datetime:
            return start + datetime.timedelta(seconds=next(seconds))

    monkeypatch.setattr(
        sparql, "datetime", types.SimpleNamespace(datetime=Clock, UTC=datetime.UTC)
    )

    ex = Namespace("https://ex.com/")
    ds = Dataset()
    ds.graph(ex.g).add((ex.s, ex.p, ex.o))

    result = list(
        ds.query(
            f"SELECT ?inner ?outer WHERE {{ {where} }}",
            initNs={"ex": ex},
        )
    )

    assert len(result) == 1
    row = result[0]
    assert isinstance(row, ResultRow)
    assert row.inner == row.outer == Literal(start)


def test_txtresult():
    data = f"""\
    @prefix rdfs: <{str(RDFS)}> .
    rdfs:Class a rdfs:Class ;
        rdfs:isDefinedBy <http://www.w3.org/2000/01/rdf-schema#> ;
        rdfs:label "Class" ;
        rdfs:comment "The class of classes." ;
        rdfs:subClassOf rdfs:Resource .
    """
    graph = Graph()
    graph.parse(data=data, format="turtle")
    result = graph.query("""\
    SELECT ?class ?superClass ?label ?comment WHERE {
        ?class rdf:type rdfs:Class.
        ?class rdfs:label ?label.
        ?class rdfs:comment ?comment.
        ?class rdfs:subClassOf ?superClass.
    }
    """)
    vars = [
        Variable("class"),
        Variable("superClass"),
        Variable("label"),
        Variable("comment"),
    ]
    assert result.type == "SELECT"
    assert len(result) == 1
    assert result.vars == vars
    txtresult = result.serialize(format="txt")
    lines = txtresult.decode().splitlines()
    assert len(lines) == 3
    vars_check = [Variable(var.strip()) for var in lines[0].split("|")]
    assert vars_check == vars


def test_property_bindings(rdfs_graph: Graph) -> None:
    """
    The `bindings` property of a `rdflib.query.Result` result works as expected.
    """
    result = rdfs_graph.query("""
            SELECT ?class ?label WHERE {
                ?class rdf:type rdfs:Class.
                ?class rdfs:label ?label.
            } ORDER BY ?class
        """)
    expected_bindings = [
        {
            Variable("class"): RDFS.Class,
            Variable("label"): Literal("Class"),
        },
        {
            Variable("class"): RDFS.Container,
            Variable("label"): Literal("Container"),
        },
        {
            Variable("class"): RDFS.ContainerMembershipProperty,
            Variable("label"): Literal("ContainerMembershipProperty"),
        },
        {
            Variable("class"): RDFS.Datatype,
            Variable("label"): Literal("Datatype"),
        },
        {
            Variable("class"): RDFS.Literal,
            Variable("label"): Literal("Literal"),
        },
        {
            Variable("class"): RDFS.Resource,
            Variable("label"): Literal("Resource"),
        },
    ]

    assert expected_bindings == result.bindings

    result.bindings = []
    assert [] == result.bindings


def test_call_function() -> None:
    """
    SPARQL built-in function call works as expected.
    """
    graph = Graph()
    query_string = """
    SELECT ?output0 WHERE {
        BIND(CONCAT("a", " + ", "b") AS ?output0)
    }
    """
    result = graph.query(query_string)
    assert result.type == "SELECT"
    rows = list(result)
    assert len(rows) == 1
    assert isinstance(rows[0], ResultRow)
    assert len(rows[0]) == 1
    assert rows[0][0] == Literal("a + b")


def test_custom_eval() -> None:
    """
    SPARQL custom eval function works as expected.
    """
    custom_function_uri = EGDC["function"]
    custom_function_result = EGDC["result"]

    def custom_eval_extended(ctx: Any, extend: Any) -> Any:
        for c in evalPart(ctx, extend.p):
            try:
                if (
                    hasattr(extend.expr, "iri")
                    and extend.expr.iri == custom_function_uri
                ):
                    evaluation = custom_function_result
                else:
                    evaluation = _eval(extend.expr, c.forget(ctx, _except=extend._vars))
                    if isinstance(evaluation, SPARQLError):
                        raise evaluation

                yield c.merge({extend.var: evaluation})

            except SPARQLError:
                yield c

    def custom_eval(ctx: Any, part: Any) -> Any:
        if part.name == "Extend":
            return custom_eval_extended(ctx, part)
        else:
            raise NotImplementedError()

    try:
        rdflib.plugins.sparql.CUSTOM_EVALS["test_function"] = custom_eval
        graph = Graph()
        query_string = """
        PREFIX eg: <http://example.com/>
        SELECT ?output0 ?output1 WHERE {
            BIND(CONCAT("a", " + ", "b") AS ?output0)
            BIND(eg:function() AS ?output1)
        }
        """
        result = graph.query(query_string)
        assert result.type == "SELECT"
        rows = list(result)
        assert len(rows) == 1
        assert isinstance(rows[0], ResultRow)
        assert len(rows[0]) == 2
        assert rows[0][0] == Literal("a + b")
        assert rows[0][1] == custom_function_result
    finally:
        rdflib.plugins.sparql.CUSTOM_EVALS["test_function"]


@pytest.mark.parametrize(
    "result_consumer, exception_type, ",
    [
        pytest.param(lambda result: len(result), TypeError, id="len+TypeError"),
        pytest.param(
            lambda result: list(result),
            TypeError,
            id="list+TypeError",
            marks=pytest.mark.xfail(
                reason="TypeError does not propagate through list constructor"
            ),
        ),
        pytest.param(lambda result: len(result), RuntimeError, id="len+RuntimeError"),
        pytest.param(lambda result: list(result), RuntimeError, id="list+RuntimeError"),
    ],
)
def test_custom_eval_exception(
    result_consumer: Callable[[Result], None], exception_type: type[Exception]
) -> None:
    """
    Exception raised from a `CUSTOM_EVALS` function during the execution of a
    query propagates to the caller.
    """
    custom_function_uri = EGDC["function"]

    def custom_eval_extended(ctx: Any, extend: Any) -> Any:
        for c in evalPart(ctx, extend.p):
            try:
                if (
                    hasattr(extend.expr, "iri")
                    and extend.expr.iri == custom_function_uri
                ):
                    raise exception_type("TEST ERROR")
                else:
                    evaluation = _eval(extend.expr, c.forget(ctx, _except=extend._vars))
                    if isinstance(evaluation, SPARQLError):
                        raise evaluation

                yield c.merge({extend.var: evaluation})

            except SPARQLError:
                yield c

    def custom_eval(ctx: Any, part: Any) -> Any:
        if part.name == "Extend":
            return custom_eval_extended(ctx, part)
        else:
            raise NotImplementedError()

    try:
        rdflib.plugins.sparql.CUSTOM_EVALS["test_function"] = custom_eval
        graph = Graph()
        query_string = """
        PREFIX eg: <http://example.com/>
        SELECT ?output0 ?output1 WHERE {
            BIND(CONCAT("a", " + ", "b") AS ?output0)
            BIND(eg:function() AS ?output1)
        }
        """
        result: Result = graph.query(query_string)
        with pytest.raises(exception_type) as excinfo:
            result_consumer(result)
        assert str(excinfo.value) == "TEST ERROR"
    finally:
        del rdflib.plugins.sparql.CUSTOM_EVALS["test_function"]


@pytest.mark.parametrize(
    "result_consumer, exception_type, ",
    [
        pytest.param(lambda result: len(result), TypeError, id="len+TypeError"),
        pytest.param(
            lambda result: list(result),
            TypeError,
            id="list+TypeError",
            marks=pytest.mark.xfail(
                reason="TypeError does not propagate through list constructor"
            ),
        ),
        pytest.param(lambda result: len(result), RuntimeError, id="len+RuntimeError"),
        pytest.param(lambda result: list(result), RuntimeError, id="list+RuntimeError"),
    ],
)
def test_operator_exception(
    result_consumer: Callable[[Result], None],
    exception_type: type[Exception],
    monkeypatch: MonkeyPatch,
) -> None:
    """
    Exception raised from an operator during the execution of a query
    propagates to the caller.
    """

    def thrower(*args: Any, **kwargs: Any) -> None:
        raise exception_type("TEST ERROR")

    monkeypatch.setattr(
        rdflib.plugins.sparql.operators, "calculateFinalDateTime", thrower
    )

    graph = Graph()
    result: Result = graph.query("""
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    SELECT (?d + ?duration AS ?next_year)
    WHERE {
        VALUES (?duration ?d) {
            ("P1Y"^^xsd:yearMonthDuration"2019-05-28T12:14:45Z"^^xsd:dateTime)
            ("P1Y"^^xsd:yearMonthDuration"2019-05-28"^^xsd:date)
        }
    }
    """)

    with pytest.raises(exception_type) as excinfo:
        result_consumer(result)
    assert str(excinfo.value) == "TEST ERROR"


@pytest.mark.parametrize(
    ["query_string", "expected_bindings"],
    [
        pytest.param(
            """
            SELECT ?label ?deprecated WHERE {
                ?s rdfs:label "Class"
                OPTIONAL {
                    ?s
                    rdfs:comment
                    ?label
                }
                OPTIONAL {
                    ?s
                    owl:deprecated
                    ?deprecated
                }
            }
            """,
            [{Variable("label"): Literal("The class of classes.")}],
            id="select-optional",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND( SHA256("abc") as ?bound )
            }
            """,
            [
                {
                    Variable("bound"): Literal(
                        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
                    )
                }
            ],
            id="select-bind-sha256",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND( (1+2) as ?bound )
            }
            """,
            [{Variable("bound"): Literal(3)}],
            id="select-bind-plus",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                OPTIONAL {
                    <http://example.com/a>
                    <http://example.com/b>
                    <http://example.com/c>
                }
            }
            """,
            [{}],
            id="select-optional-const",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:label "Class" .
                FILTER EXISTS {
                    <http://example.com/a>
                    <http://example.com/b>
                    <http://example.com/c>
                }
            }
            """,
            [],
            id="select-filter-exists-const-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:label "Class" .
                FILTER NOT EXISTS {
                    <http://example.com/a>
                    <http://example.com/b>
                    <http://example.com/c>
                }
            }
            """,
            [{Variable("s"): RDFS.Class}],
            id="select-filter-notexists-const-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:label "Class"
                FILTER EXISTS {
                    rdfs:Class rdfs:isDefinedBy <http://www.w3.org/2000/01/rdf-schema#>
                }
            }
            """,
            [{Variable("s"): RDFS.Class}],
            id="select-filter-exists-const-true",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:label "Class"
                FILTER NOT EXISTS {
                    rdfs:Class rdfs:isDefinedBy <http://www.w3.org/2000/01/rdf-schema#>
                }
            }
            """,
            [],
            id="select-filter-notexists-const-true",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:isDefinedBy <http://www.w3.org/2000/01/rdf-schema#>
                FILTER EXISTS {
                    ?s rdfs:label "MISSING" .
                }
            }
            """,
            [],
            id="select-filter-exists-var-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:isDefinedBy <http://www.w3.org/2000/01/rdf-schema#>
                FILTER EXISTS {
                    ?s rdfs:label "Class" .
                }
            }
            """,
            [{Variable("s"): RDFS.Class}],
            id="select-filter-exists-var-true",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND(
                    EXISTS {
                        <http://example.com/a>
                        <http://example.com/b>
                        <http://example.com/c>
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("bound"): Literal(False)}],
            id="select-bind-exists-const-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND(
                    EXISTS {
                        rdfs:Class rdfs:label "Class"
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("bound"): Literal(True)}],
            id="select-bind-exists-const-true",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:comment "The class of classes."
                BIND(
                    EXISTS {
                        ?s rdfs:label "Class"
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("s"): RDFS.Class, Variable("bound"): Literal(True)}],
            id="select-bind-exists-var-true",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                ?s rdfs:comment "The class of classes."
                BIND(
                    EXISTS {
                        ?s rdfs:label "Property"
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("s"): RDFS.Class, Variable("bound"): Literal(False)}],
            id="select-bind-exists-var-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND(
                    NOT EXISTS {
                        <http://example.com/a>
                        <http://example.com/b>
                        <http://example.com/c>
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("bound"): Literal(True)}],
            id="select-bind-notexists-const-false",
        ),
        pytest.param(
            """
            SELECT * WHERE {
                BIND(
                    NOT EXISTS {
                        rdfs:Class rdfs:label "Class"
                    }
                    AS ?bound
                )
            }
            """,
            [{Variable("bound"): Literal(False)}],
            id="select-bind-notexists-const-true",
        ),
        pytest.param(
            """
            PREFIX dce: <http://purl.org/dc/elements/1.1/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            SELECT
                ?class
                (
                    GROUP_CONCAT(
                        DISTINCT( STR( ?source ) );
                        separator="|"
                    ) AS ?sources
                )
            {
                ?class a rdfs:Class.
                OPTIONAL { ?class dce:source ?source. }
            }
            GROUP BY ?class ORDER BY ?class
            """,
            [
                {
                    Variable("class"): RDFS.Class,
                    Variable("sources"): Literal(""),
                },
                {
                    Variable("class"): RDFS.Container,
                    Variable("sources"): Literal(""),
                },
                {
                    Variable("class"): RDFS.ContainerMembershipProperty,
                    Variable("sources"): Literal(""),
                },
                {
                    Variable("class"): RDFS.Datatype,
                    Variable("sources"): Literal(""),
                },
                {
                    Variable("class"): RDFS.Literal,
                    Variable("sources"): Literal(""),
                },
                {
                    Variable("class"): RDFS.Resource,
                    Variable("sources"): Literal(""),
                },
            ],
            id="select-group-concat-optional-one",
        ),
        pytest.param(
            """
            PREFIX dce: <http://purl.org/dc/elements/1.1/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            SELECT
                ?vocab
                (
                    GROUP_CONCAT(
                        DISTINCT( STR( ?source ) );
                        separator="|"
                    ) AS ?sources
                )
            {
                ?class a rdfs:Class.
                ?class rdfs:isDefinedBy ?vocab.
                OPTIONAL { ?class dce:source ?source. }
            }
            GROUP BY ?vocab ORDER BY ?vocab
            """,
            [
                {
                    Variable("vocab"): URIRef(f"{RDFS}"),
                    Variable("sources"): Literal(""),
                },
            ],
            id="select-group-concat-optional-many",
        ),
        pytest.param(
            """
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
            SELECT
                ?predicate
                (
                    GROUP_CONCAT(
                        DISTINCT( STR( ?vocab ) );
                        separator="|"
                    ) AS ?vocabs
                )
            {

                VALUES ?types { rdf:Property rdfs:Class }.
                VALUES ?predicate { rdf:type }.
                ?thing ?predicate ?types.
                OPTIONAL {
                  ?thing rdfs:isDefinedBy ?vocab.
                }
            }
            GROUP BY ?predicate ORDER BY ?predicate
            """,
            [
                {
                    Variable("predicate"): RDF.type,
                    Variable("vocabs"): Literal(
                        "http://www.w3.org/2000/01/rdf-schema#"
                    ),
                },
            ],
            id="select-group-concat-optional-many",
        ),
        pytest.param(
            """
            PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

            SELECT * WHERE {
                BIND(STRDT("<body>", rdf:HTML) as ?tag1) # incorrectly disappearing literal
                BIND("<body>" as ?tag2)                  # correctly appearing literal
            }
            """,
            [
                {
                    Variable("tag1"): Literal("<body>", datatype=RDF.HTML),
                    Variable("tag2"): Literal("<body>"),
                }
            ],
            id="select-bind-strdt-html",
        ),
    ],
)
def test_queries(
    query_string: str,
    expected_bindings: Sequence[Mapping[Variable, Identifier]],
    rdfs_graph: Graph,
) -> None:
    """
    Results of queries against the rdfs.ttl return the expected values.
    """
    query_tree = parseQuery(query_string)

    logging.debug("query_tree = %s", prettify_parsetree(query_tree))
    logging.debug("query_tree = %s", query_tree)
    query = translateQuery(query_tree)
    logging.debug("query = %s", query)
    query._original_args = (query_string, {}, None)
    result = rdfs_graph.query(query)
    logging.debug("result = %s", result)
    assert expected_bindings == result.bindings


@pytest.mark.parametrize(
    ["query_string", "expected_subjects", "expected_size"],
    [
        pytest.param(
            """
            DESCRIBE rdfs:Class
            """,
            {RDFS.Class},
            5,
            id="1-explicit",
        ),
        pytest.param(
            """
            DESCRIBE rdfs:Class rdfs:subClassOf
            """,
            {RDFS.Class, RDFS.subClassOf},
            11,
            id="2-explict",
        ),
        pytest.param(
            """
            DESCRIBE rdfs:Class rdfs:subClassOf owl:Class
            """,
            {RDFS.Class, RDFS.subClassOf},
            11,
            id="3-explict-1-missing",
        ),
        pytest.param(
            """
            DESCRIBE ?prop
            WHERE {
                ?prop a rdf:Property
            }
            """,
            {
                RDFS.seeAlso,
                RDFS.member,
                RDFS.subPropertyOf,
                RDFS.subClassOf,
                RDFS.domain,
                RDFS.range,
                RDFS.label,
                RDFS.comment,
                RDFS.isDefinedBy,
            },
            55,
            id="1-var",
        ),
        pytest.param(
            """
            DESCRIBE ?s
            WHERE {
                ?s a ?type ;
                   rdfs:subClassOf rdfs:Class .
            }
            """,
            {RDFS.Datatype},
            5,
            id="2-var-1-projected",
        ),
        pytest.param(
            """
            DESCRIBE ?s rdfs:Class
            WHERE {
                ?s a ?type ;
                   rdfs:subClassOf rdfs:Class .
            }
            """,
            {RDFS.Datatype, RDFS.Class},
            10,
            id="2-var-1-projected-1-explicit",
        ),
        pytest.param("DESCRIBE ?s", set(), 0, id="empty"),
    ],
)
def test_sparql_describe(
    query_string: str,
    expected_subjects: set,
    expected_size: int,
    rdfs_graph: Graph,
) -> None:
    """
    Check results of DESCRIBE queries against rdfs.ttl to ensure
    the subjects described and the number of triples returned are correct.
    """
    r = rdfs_graph.query(query_string)
    assert r.graph is not None
    subjects = {s for s in r.graph.subjects() if not isinstance(s, BNode)}
    assert subjects == expected_subjects
    assert len(r.graph) == expected_size


@pytest.mark.parametrize(
    "arg, expected_result, expected_valid",
    [
        ("abc", "abc", True),
        ("1234", "1234", True),
        (r"1234\u0050", "1234P", True),
        (r"1234\u00e3", "1234\u00e3", True),
        (r"1234\u00e3\u00e5", "1234ãå", True),
        # \u takes exactly four hex digits, the rest is ordinary text
        (r"1234\u900000e5", "1234\u900000e5", True),
        (r"1234\u010000e5", "1234\u010000e5", True),
        (r"\u00a71234", "\u00a71234", True),
        (r"\u00A7", "\u00a7", True),
        # \U takes exactly eight
        (r"1234\U001000e5", "1234\U001000e5", True),
        (r"\U0001F600!", "\U0001f600!", True),
        (r"\U00a7", r"\U00a7", True),
        (r"\U00110000", "", False),
    ],
)
def test_expand_unicode_escapes(arg: str, expected_result: str, expected_valid: bool):
    if expected_valid:
        actual_result = expandUnicodeEscapes(arg)
        assert actual_result == expected_result
    else:
        with pytest.raises(ValueError, match="Invalid unicode code point"):
            _ = expandUnicodeEscapes(arg)


def test_unicode_escape_followed_by_hex_digits_in_query() -> None:
    # https://github.com/RDFLib/rdflib/issues/1884
    graph = Graph()
    graph.add((URIRef("urn:s"), URIRef("urn:p"), Literal("\u00a71234")))
    query = r'SELECT ?s WHERE { ?s ?p "\u00a71234" }'
    result = graph.query(query)
    assert result.type == "SELECT"
    assert list(result) == [(URIRef("urn:s"),)]


def test_unicode_escape_followed_by_hex_digits_in_update() -> None:
    graph = Graph()
    graph.update(r'INSERT DATA { <urn:s> <urn:p> "\u00a71234" }')
    assert set(graph) == {(URIRef("urn:s"), URIRef("urn:p"), Literal("\u00a71234"))}


# `IN` / `NOT IN` membership. SPARQL 1.1 17.4.1.9 defines `IN` as exactly
# `(lhs = expr1) || (lhs = expr2) || ...` ("The test is done with `=` operator, which
# tests for the same value"), and 17.4.1.10 defines `NOT IN` as its negation. So
# membership must agree with `=`, and must follow the same error semantics: "Errors in
# comparisons cause the IN expression to raise an error if the RDF term being tested is
# not found elsewhere in the list". All six normative examples from those two sections
# are covered by the parametrisations below.
_EX = Namespace("urn:ex:")
_IN_PREFIXES = "PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> PREFIX ex: <urn:ex:> "


def _in_count(stored: Identifier, filter_expr: str) -> int:
    """Rows surviving ``filter_expr``, counted by ITERATING the result.

    Deliberately not ``len(list(...))``: ``Result.__len__`` is consulted by
    ``list()`` via ``PyObject_LengthHint``, which *clears* a ``TypeError`` raised
    during evaluation, so a crashing filter would silently look like "no rows"
    instead of failing the test.
    """
    g = Graph()
    g.add((URIRef("urn:ex:s"), URIRef("urn:ex:p"), stored))
    query = (
        f"{_IN_PREFIXES}SELECT ?s WHERE {{ ?s <urn:ex:p> ?o . FILTER({filter_expr}) }}"
    )
    return sum(1 for _ in g.query(query))


@pytest.mark.parametrize(
    "stored, listed, in_matches",
    [
        # RDF 1.1: a simple literal and an xsd:string-typed literal are the SAME term.
        (Literal("x"), '"x"', True),
        (Literal("x", datatype=XSD.string), '"x"', True),
        (Literal("x"), '"x"^^xsd:string', True),
        (Literal("x", datatype=XSD.string), '"x"^^xsd:string', True),
        # Numeric literals compare in value space across xsd types.
        (Literal(1), "1.0", True),
        (Literal(1.0), "1", True),
        (Literal(1), "1", True),
        (Literal(2), "1, 2, 3", True),
        # Spec example (17.4.1.9): mixed IRI / string / numeric list.
        (Literal(2), '<http://example/iri>, "str", 2.0', True),
        # Non-literal terms: `Identifier.eq` falls back to `__eq__` for these.
        (URIRef("urn:ex:x"), "<urn:ex:x>", True),
        (URIRef("urn:ex:x"), "<urn:ex:y>", False),
        (URIRef("urn:ex:x"), '"urn:ex:x"', False),
        # Genuine non-matches must stay non-matches.
        (Literal("x"), '"y"', False),
        (Literal(1), "2", False),
        # Different datatypes or language tags: no match, as with rdflib's `=`, which
        # treats them as unequal unless rdflib.DAWG_LITERAL_COLLATION is set (see
        # test_in_operator_follows_strict_literal_comparison).
        (Literal("x"), "1", False),
        (Literal(1), '"x"', False),
        (Literal("x", lang="en"), '"x"', False),
        # Language tags are case-insensitive (BCP 47); `=` already matches these.
        (Literal("x", lang="en"), '"x"@EN', True),
        (Literal("x"), '"x"@en', False),
        (
            Literal("2024-01-01", datatype=XSD.date),
            '"2024-01-01T00:00:00"^^xsd:dateTime',
            False,
        ),
        (Literal(True), "1", False),
    ],
)
def test_in_operator_uses_value_equality(
    stored: Identifier, listed: str, in_matches: bool
) -> None:
    """`IN` / `NOT IN` must compare in value space, exactly like `=` / `!=`.

    The membership test previously used Python `==`, i.e. strict *term* equality, under
    which `"x"` and `"x"^^xsd:string` -- identical terms in RDF 1.1 -- compared unequal
    and `1` never matched `1.0`, while the equivalent `=` comparisons were correct.
    """
    assert _in_count(stored, f"?o IN ({listed})") == (1 if in_matches else 0)
    assert _in_count(stored, f"?o NOT IN ({listed})") == (0 if in_matches else 1)
    # The equivalence SPARQL 1.1 actually mandates, asserted directly.
    assert _in_count(stored, f"?o IN ({listed})") == _in_count(
        stored, " || ".join(f"?o = {item}" for item in listed.split(", "))
    )


@pytest.mark.parametrize(
    "stored, listed, expected_rows",
    [
        # A match elsewhere in the list wins over an erroring entry, in either order.
        # Spec: `2 IN (1/0, 2)` and `2 IN (2, 1/0)` are both true.
        (Literal(2), "1/0, 2", 1),
        (Literal(2), "2, 1/0", 1),
        # An unbound variable is also only an error for that list entry (#3572).
        (Literal(2), "?unbound, 2", 1),
        (Literal(2), "2, ?unbound", 1),
        # Two literals of the same unknown datatype, different lexical forms: rdflib
        # raises TypeError here, which must be recorded as an error and NOT abort the
        # scan, so the later genuine match still wins.
        (Literal("x", datatype=_EX.custom), '"y"^^ex:custom, "x"^^ex:custom', 1),
        # Ill-typed literal compared to a well-typed one of the same datatype.
        (Literal("abc", datatype=XSD.integer), '1, "abc"^^xsd:integer', 1),
        # An erroring entry with NO match must not match -- in particular it must not
        # be evaluated in a boolean context, where `NotImplemented` is truthy (and is
        # a TypeError on Python 3.14), which would make `IN` match everything.
        (Literal(2), "1/0", 0),
        (Literal(2), "3, 1/0", 0),
        (Literal(2), "?unbound", 0),
        (Literal(2), "3, ?unbound", 0),
        (Literal(2), "?unbound, 3", 0),
        # An erroring entry is an error for an IRI on the left as well.
        (URIRef("urn:ex:x"), "1/0", 0),
        (URIRef("urn:ex:x"), "1/0, <urn:ex:x>", 1),
        (URIRef("urn:ex:x"), "?unbound, <urn:ex:x>", 1),
        (URIRef("urn:ex:x"), "?unbound", 0),
        # Empty list (the `RDF.nil` branch).
        (Literal(2), "", 0),
    ],
)
def test_in_operator_error_handling(
    stored: Identifier, listed: str, expected_rows: int
) -> None:
    """An erroring list entry must not suppress a match elsewhere, nor fabricate one.

    SPARQL 1.1 17.4.1.9: an error is only raised "if the RDF term being tested is not
    found elsewhere in the list". The membership loop therefore has to record a failed
    comparison and keep scanning -- a raised `TypeError` must not escape, and a
    `NotImplemented` result must not be treated as a match.
    """
    assert _in_count(stored, f"?o IN ({listed})") == expected_rows
    # `NOT IN` is the exact complement whenever a match was found; when every entry
    # errored and none matched, both forms yield no rows (the error is propagated and
    # the FILTER drops the row), so the two are still consistent.
    not_in_rows = _in_count(stored, f"?o NOT IN ({listed})")
    assert not_in_rows == (0 if expected_rows else (1 if listed == "" else 0))


@pytest.mark.parametrize("operator", ["IN", "NOT IN"])
@pytest.mark.parametrize("lhs", ["(1/0)", "?unbound"])
def test_in_operator_with_an_erroring_left_hand_side(lhs: str, operator: str) -> None:
    """Every comparison with an erroring left-hand side errs, so neither form holds."""
    assert _in_count(Literal(2), f"{lhs} {operator} (2, 3)") == 0


@pytest.mark.parametrize(
    "listed, in_rows, not_in_rows",
    [
        # Literals of different datatypes are a type error under strict comparison,
        # so neither form holds...
        ("1", 0, 0),
        # ...unless the term is found elsewhere in the list.
        ('1, "x"', 1, 0),
    ],
)
def test_in_operator_follows_strict_literal_comparison(
    monkeypatch: pytest.MonkeyPatch, listed: str, in_rows: int, not_in_rows: int
) -> None:
    """With `rdflib.DAWG_LITERAL_COLLATION`, `=` raises a type error for literals that
    are not the same term and have no common value space (RDFterm-equal, SPARQL 1.1
    17.4.1.7). `IN` and `NOT IN` must do the same.
    """
    monkeypatch.setattr(rdflib, "DAWG_LITERAL_COLLATION", True)
    assert _in_count(Literal("x"), f"?o IN ({listed})") == in_rows
    assert _in_count(Literal("x"), f"?o NOT IN ({listed})") == not_in_rows


@pytest.mark.parametrize("operator", ["IN", "NOT IN"])
@pytest.mark.parametrize(
    "listed, in_result, not_in_result",
    [
        ("?unbound, 2", True, False),
        ("2, ?unbound", True, False),
        ("?unbound, 2.0, ?also_unbound", True, False),
        # No match: the error is the result, so `?result` is left unbound.
        ("?unbound, 3", None, None),
        ("3, ?unbound", None, None),
        ("?unbound", None, None),
    ],
)
def test_in_operator_unbound_entry_result(
    operator: str, listed: str, in_result: bool | None, not_in_result: bool | None
) -> None:
    """Distinguish a false NOT IN result from an error hidden by FILTER."""
    # Keep `?o` bound and selected: `Result.__iter__` skips solutions with no
    # bindings, so with only `?result` selected an error would return no rows
    # instead of one row with `?result` unbound.
    query = f"SELECT ?o ?result WHERE {{ VALUES ?o {{ 2 }} BIND(?o {operator} ({listed}) AS ?result) }}"
    rows = [row for row in Graph().query(query)]
    expected = in_result if operator == "IN" else not_in_result
    assert rows == [(Literal(2), None if expected is None else Literal(expected))]


@pytest.mark.parametrize("node", [Variable("missing"), BNode("missing")])
def test_value_unbound_error_flags(node: Variable | BNode) -> None:
    """Returning errors is opt-in; variable-preserving callers keep their behavior."""
    ctx = FrozenBindings(QueryContext(initBindings={}), {})
    with pytest.raises(NotBoundError):
        value(ctx, node)
    assert isinstance(value(ctx, node, errors=True), NotBoundError)
    assert value(ctx, node, variables=True) is node
    assert value(ctx, node, variables=True, errors=True) is node


def test_compvalue_preserves_list_errors() -> None:
    """CompValue forwards error handling without changing ordinary item access."""
    node = Variable("missing")
    comp = CompValue("test", arg=[node, Literal(2)])
    comp.ctx = FrozenBindings(QueryContext(initBindings={}), {})
    result = comp.get("arg", errors=True)
    assert isinstance(result[0], NotBoundError)
    assert result[1] == Literal(2)
    with pytest.raises(NotBoundError):
        comp["arg"]
    assert comp.get("arg", variables=True) == [node, Literal(2)]


@pytest.mark.parametrize(
    "expression",
    [
        "?o = ?u",
        "?o + ?u",
        "1 / (?o - 2)",
        "?o IN (1, 1/0)",
        # A bare unbound variable already sorted as no value before #3602.
        "?u",
    ],
)
@pytest.mark.parametrize("direction, expected", [("ASC", [2, 1]), ("DESC", [1, 2])])
def test_order_by_erroring_expression(
    expression: str, direction: str, expected: list[int]
) -> None:
    """An ORDER BY expression that errors sorts as no value instead of raising.

    SPARQL 1.1 section 15.1 orders "no value" below every RDF term. The key errors
    for `?o = 2` only, so that solution comes first ascending and last descending.
    """
    query = (
        "SELECT ?o WHERE { VALUES (?o ?u) { (1 1) (2 UNDEF) } } "
        f"ORDER BY {direction}({expression})"
    )
    rows = [row for row in Graph().query(query)]
    assert rows == [(Literal(o),) for o in expected]


@pytest.mark.parametrize("order_by", ["(1/0)", "DESC(1/0)"])
def test_order_by_expression_erroring_for_every_solution(order_by: str) -> None:
    """When the key errors for every solution, all solutions are still returned."""
    query = f"SELECT ?o WHERE {{ VALUES ?o {{ 1 2 }} }} ORDER BY {order_by}"
    rows = [row for row in Graph().query(query)]
    assert sorted(rows) == [(Literal(1),), (Literal(2),)]


@pytest.mark.parametrize(
    "query_str",
    [
        """
        PREFIX ex: <http://example.org/>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?s ?label WHERE {
            { ?s a ex:Wanted }
            { ?s ex:colour ?colour }
            { ?s rdfs:label ?label }
        }
        """,
        """
        PREFIX ex: <http://example.org/>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?s ?label WHERE {
            ?s a ex:Wanted .
            ?s ex:colour ?colour .
            VALUES ?predicate { rdfs:label }
            ?s ?predicate ?label .
        }
        """,
    ],
    ids=["three-group-patterns", "values-between-bgps"],
)
def test_nested_join_lazy_propagation(query_str: str) -> None:
    """Nested joins over pushable patterns stay lazy and push bindings into the final BGP."""
    query = translateQuery(parseQuery(query_str))

    joins: list[CompValue] = []

    def collect_joins(node: Any) -> None:
        if isinstance(node, CompValue) and node.name == "Join":
            joins.append(node)

    rdflib.plugins.sparql.algebra.traverse(query.algebra, visitPost=collect_joins)
    assert len(joins) == 2
    assert all(join.lazy is True for join in joins)

    g = Graph()
    ex = Namespace("http://example.org/")
    for i in range(50):
        s = ex[f"item{i}"]
        if i < 2:
            g.add((s, RDF.type, ex.Wanted))
        g.add((s, ex.colour, Literal(f"col{i % 3}")))
        g.add((s, RDFS.label, Literal(f"label{i}")))

    patterns_seen: list[tuple[Any, Any, Any]] = []
    orig_triples = g.triples

    def tracking_triples(triple: tuple[Any, Any, Any]):
        patterns_seen.append(triple)
        return orig_triples(triple)

    g.triples = tracking_triples  # type: ignore[method-assign]
    rows = sorted(g.query(query))
    assert rows == [
        (ex.item0, Literal("label0")),
        (ex.item1, Literal("label1")),
    ]
    # Because the outer join is lazy, the final triple pattern receives ?s bound
    # rather than scanning all triples or all rdfs:label triples in the graph.
    assert (None, None, None) not in patterns_seen
    assert (None, RDFS.label, None) not in patterns_seen


def test_join_lazy_respects_non_pushable_rhs() -> None:
    """Subqueries, aggregates, slices, BIND, OPTIONAL, and MINUS on the RHS must not be lazily joined."""
    g = Graph()
    ex = Namespace("http://example.org/")
    g.add((ex.a, ex.p, Literal(1)))
    g.add((ex.a, ex.q, Literal(10)))
    g.add((ex.b, ex.p, Literal(2)))
    g.add((ex.b, ex.q, Literal(20)))
    g.add((ex.c, ex.p, Literal(3)))

    # Subquery with COUNT sharing unprojected variable ?s: pushing outer ?s would
    # evaluate COUNT(?s) as 1 per row instead of 3 across the graph.
    count_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?cnt WHERE {
        { ?s ex:p ?x }
        { ?s ex:q ?y }
        { SELECT (COUNT(?s) AS ?cnt) WHERE { ?s ex:p ?z } }
    }
    """
    compiled_count = translateQuery(parseQuery(count_query))
    outer_join = compiled_count.algebra.p.p
    assert outer_join.name == "Join"
    assert outer_join.lazy is False
    assert sorted(g.query(compiled_count)) == [
        (ex.a, Literal(3)),
        (ex.b, Literal(3)),
    ]

    # Subquery with LIMIT on RHS must apply LIMIT globally, not per LHS row.
    limit_rhs_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?y WHERE {
        ?s ex:p ?x .
        { SELECT ?s ?y WHERE { ?s ex:q ?y } ORDER BY ?s LIMIT 1 }
    }
    """
    compiled_limit_rhs = translateQuery(parseQuery(limit_rhs_query))
    assert compiled_limit_rhs.algebra.p.p.lazy is False
    assert list(g.query(compiled_limit_rhs)) == [(ex.a, Literal(10))]

    # Subquery with LIMIT on LHS can still lazily push its bounded results into a BGP RHS.
    limit_lhs_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?y WHERE {
        { SELECT ?s WHERE { ?s ex:p ?x } ORDER BY ?s LIMIT 2 }
        ?s ex:q ?y .
    }
    """
    compiled_limit_lhs = translateQuery(parseQuery(limit_lhs_query))
    assert compiled_limit_lhs.algebra.p.p.lazy is True
    assert sorted(g.query(compiled_limit_lhs)) == [
        (ex.a, Literal(10)),
        (ex.b, Literal(20)),
    ]

    empty = Graph()

    # Nested BIND with conflicting variable value must not be overwritten by LHS.
    bind_conflict_query = "SELECT ?x WHERE { VALUES ?x { 1 } { VALUES ?y { 2 } VALUES ?z { 4 } BIND(3 AS ?x) } }"
    compiled_bind = translateQuery(parseQuery(bind_conflict_query))
    assert compiled_bind.algebra.p.p.lazy is False
    assert list(empty.query(compiled_bind)) == []

    # Nested OPTIONAL with FILTER referencing inner variable must keep valid rows.
    opt_filter_query = (
        "SELECT ?x ?y ?z WHERE { VALUES ?x { 1 } "
        "{ VALUES ?x { 1 } VALUES ?y { 2 } OPTIONAL { VALUES ?z { 3 } FILTER(?x = 1) } } }"
    )
    compiled_opt = translateQuery(parseQuery(opt_filter_query))
    assert compiled_opt.algebra.p.p.lazy is False
    assert list(empty.query(compiled_opt)) == [(Literal(1), Literal(2), Literal(3))]

    # Non-lazy join with plain subquery preserves duplicate rows (SPARQL multiset join).
    subquery_dups_query = (
        "SELECT ?x WHERE { VALUES ?x { 1 } { SELECT ?x WHERE { VALUES ?x { 1 1 } } } }"
    )
    compiled_dups = translateQuery(parseQuery(subquery_dups_query))
    assert compiled_dups.algebra.p.p.lazy is False
    assert list(empty.query(compiled_dups)) == [(Literal(1),), (Literal(1),)]

    # Direct nested MINUS on RHS must keep outer join non-lazy and preserve unmatched LHS rows.
    minus_query = "SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?y { 2 } MINUS { VALUES ?z { 3 } } } }"
    compiled_minus = translateQuery(parseQuery(minus_query))
    assert compiled_minus.algebra.p.p.lazy is False
    assert list(empty.query(compiled_minus)) == [(Literal(1), Literal(2))]


def test_join_lazy_respects_nested_filter_scope() -> None:
    """Nested FILTER groups must not receive pushed outer bindings, while same-group and LHS filters keep joins lazy."""
    empty = Graph()
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.a, ex.p, Literal(1)))
    g.add((ex.b, ex.q, Literal(2)))

    not_bound_query = "SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?y { 2 } VALUES ?z { 3 } FILTER(!BOUND(?x)) } }"
    compiled_not_bound = translateQuery(parseQuery(not_bound_query))
    assert compiled_not_bound.algebra.p.p.lazy is False
    assert list(empty.query(compiled_not_bound)) == [(Literal(1), Literal(2))]

    bound_query = "SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?y { 2 } VALUES ?z { 3 } FILTER(BOUND(?x)) } }"
    compiled_bound = translateQuery(parseQuery(bound_query))
    assert compiled_bound.algebra.p.p.lazy is False
    assert list(empty.query(compiled_bound)) == []

    inner_values_eq = "SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?x { 1 } VALUES ?y { 2 } FILTER(?x = 1) } }"
    compiled_values_eq = translateQuery(parseQuery(inner_values_eq))
    assert compiled_values_eq.algebra.p.p.lazy is False
    assert list(empty.query(compiled_values_eq)) == [(Literal(1), Literal(2))]

    union_filter_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y WHERE {
        VALUES ?x { ex:a }
        {
            { ?x ex:p ?v } UNION { ?y ex:q ?w }
            VALUES ?z { 3 }
            FILTER(?x = ex:a)
        }
    }
    """
    compiled_union = translateQuery(parseQuery(union_filter_query))
    assert compiled_union.algebra.p.p.lazy is False
    assert list(g.query(compiled_union)) == [(ex.a, None)]

    exists_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y WHERE {
        VALUES ?x { ex:other }
        {
            VALUES ?y { 2 }
            VALUES ?z { 3 }
            FILTER(EXISTS { ?x ex:p 1 })
        }
    }
    """
    compiled_exists = translateQuery(parseQuery(exists_query))
    assert compiled_exists.algebra.p.p.lazy is False
    assert list(g.query(compiled_exists)) == [(ex.other, Literal(2))]

    same_group_filter = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?y WHERE {
        { ?s ex:p ?x }
        { ?s ex:p ?y }
        FILTER(?y = 1)
    }
    """
    compiled_same_group = translateQuery(parseQuery(same_group_filter))
    assert compiled_same_group.algebra.p.p.name == "Filter"
    assert compiled_same_group.algebra.p.p.p.name == "Join"
    assert compiled_same_group.algebra.p.p.p.lazy is True
    assert list(g.query(compiled_same_group)) == [(ex.a, Literal(1))]

    lhs_filter_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?y WHERE {
        { ?s ex:p ?x FILTER(?x = 1) }
        { ?s ex:p ?y }
    }
    """
    compiled_lhs_filter = translateQuery(parseQuery(lhs_filter_query))
    assert compiled_lhs_filter.algebra.p.p.lazy is True
    assert list(g.query(compiled_lhs_filter)) == [(ex.a, Literal(1))]


def test_join_lazy_respects_variable_graph_and_zero_length_paths() -> None:
    """Variable GRAPH patterns and variable-endpoint zero-length property paths must not receive pushed bindings."""
    ex = Namespace("http://example.org/")
    ds = Dataset()
    ds.default_graph.add((ex.s_def, ex.p, Literal(0)))
    ds.graph(ex.g1).add((ex.s1, ex.p, Literal(1)))
    ds.graph(ex.g1).add((ex.s1, ex.q, Literal(1)))
    ds.graph(ex.g1).add((ex.s1, ex.r, Literal(1)))

    for graph_term, body in [
        ("<http://example.org/missing>", "VALUES ?z { 3 }"),
        ("1", "VALUES ?z { 3 }"),
        (f"<{ds.default_graph.identifier}>", "?s ?p ?o"),
    ]:
        q = f"SELECT ?g ?y WHERE {{ VALUES ?g {{ {graph_term} }} {{ VALUES ?y {{ 2 }} GRAPH ?g {{ {body} }} }} }}"
        compiled = translateQuery(parseQuery(q))
        assert compiled.algebra.p.p.lazy is False
        assert list(ds.query(compiled)) == []

    const_graph_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?v WHERE {
        VALUES ?s { ex:s1 }
        {
            VALUES ?y { 2 }
            GRAPH ex:g1 { ?s ex:p ?v }
        }
    }
    """
    compiled_const_graph = translateQuery(parseQuery(const_graph_query))
    assert compiled_const_graph.algebra.p.p.lazy is True
    assert list(ds.query(compiled_const_graph)) == [(ex.s1, Literal(1))]

    const_graph_multi_row_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?o WHERE {
        VALUES (?s ?o) { (ex:s1 1) }
        {
            VALUES ?z { 1 }
            GRAPH ex:g1 {
                ?s (ex:p|ex:q) ?o .
                ?s ex:r ?o .
            }
        }
    }
    """
    compiled_const_graph_multi = translateQuery(parseQuery(const_graph_multi_row_query))
    assert compiled_const_graph_multi.algebra.p.p.lazy is True
    assert list(ds.query(compiled_const_graph_multi)) == [
        (ex.s1, Literal(1)),
        (ex.s1, Literal(1)),
    ]

    g = Graph()
    g.add((ex.a, ex.p, ex.b))
    g.add((ex.b, ex.q, Literal("")))
    g.add((ex.b, ex.q, Literal("nonempty")))
    g.add((ex.c, ex.q, Literal("other")))
    for path_expr in ["ex:p*", "ex:p?", "(ex:q|ex:p*)"]:
        q = (
            f"PREFIX ex: <http://example.org/> "
            f"SELECT ?x ?y WHERE {{ VALUES ?x {{ ex:missing }} {{ VALUES ?z {{ 1 }} ?x {path_expr} ?y }} }}"
        )
        compiled = translateQuery(parseQuery(q))
        assert compiled.algebra.p.p.lazy is False
        assert list(g.query(compiled)) == []

    plus_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y WHERE {
        VALUES ?x { ex:a }
        {
            VALUES ?z { 1 }
            ?x ex:p+ ?y
        }
    }
    """
    compiled_plus = translateQuery(parseQuery(plus_query))
    assert compiled_plus.algebra.p.p.lazy is True
    assert list(g.query(compiled_plus)) == [(ex.a, ex.b)]

    empty_literal_path_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?o WHERE {
        VALUES ?o { "" }
        {
            VALUES ?z { 1 }
            ?x ex:q+ ?o
        }
    }
    """
    compiled_empty_lit = translateQuery(parseQuery(empty_literal_path_query))
    assert compiled_empty_lit.algebra.p.p.lazy is True
    assert list(g.query(compiled_empty_lit)) == [(ex.b, Literal(""))]

    empty_literal_seq_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?o WHERE {
        VALUES ?o { "" }
        {
            VALUES ?z { 1 }
            ?x (ex:p/ex:q) ?o
        }
    }
    """
    compiled_empty_seq = translateQuery(parseQuery(empty_literal_seq_query))
    assert compiled_empty_seq.algebra.p.p.lazy is True
    assert list(g.query(compiled_empty_seq)) == [(ex.a, Literal(""))]

    concrete_star_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?y WHERE {
        VALUES ?y { ex:a }
        {
            VALUES ?z { 1 }
            ex:a ex:p* ?y
        }
    }
    """
    compiled_concrete_star = translateQuery(parseQuery(concrete_star_query))
    assert compiled_concrete_star.algebra.p.p.lazy is True
    assert list(g.query(compiled_concrete_star)) == [(ex.a,)]


def test_now_constant_across_graph_and_cloned_contexts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SPARQL 1.1 NOW() must return one timestamp per query across GRAPH and cloned contexts."""
    import datetime as dt
    import types

    import rdflib.plugins.sparql.sparql as sparql_mod

    tick = 0

    class AdvancingDateTime:
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> dt.datetime:
            nonlocal tick
            tick += 1
            return dt.datetime(2026, 1, 1, 0, 0, tick, tzinfo=tz)

    monkeypatch.setattr(
        sparql_mod,
        "datetime",
        types.SimpleNamespace(datetime=AdvancingDateTime, UTC=dt.UTC),
    )

    ex = Namespace("http://example.org/")
    ds = Dataset()
    ds.graph(ex.g1).add((ex.s1, ex.p, Literal(1)))
    ds.graph(ex.g2).add((ex.s2, ex.p, Literal(2)))

    const_graph_now = """
    PREFIX ex: <http://example.org/>
    SELECT ?a ?b WHERE {
        GRAPH ex:g1 { BIND(NOW() AS ?a) }
        BIND(NOW() AS ?b)
        FILTER(?a = ?b)
    }
    """
    rows_const: list[Any] = list(ds.query(const_graph_now))
    assert len(rows_const) == 1
    assert rows_const[0][0] == rows_const[0][1]

    var_graph_now = """
    SELECT ?g ?a ?b WHERE {
        GRAPH ?g { BIND(NOW() AS ?a) }
        BIND(NOW() AS ?b)
        FILTER(?a = ?b)
    }
    """
    rows_var: list[Any] = list(ds.query(var_graph_now))
    assert len(rows_var) == 2
    assert len({row[1] for row in rows_var}) == 1
    assert all(row[1] == row[2] for row in rows_var)
    # Distinct queries must still read a fresh timestamp.
    assert rows_var[0][1] != rows_const[0][0]

    eager_join_now = """
    SELECT ?a ?b WHERE {
        VALUES ?x { 1 }
        { VALUES ?y { 2 } BIND(NOW() AS ?a) }
        BIND(NOW() AS ?b)
        FILTER(?a = ?b)
    }
    """
    rows_eager: list[Any] = list(ds.query(eager_join_now))
    assert len(rows_eager) == 1
    assert rows_eager[0][0] == rows_eager[0][1]

    values_rows_now = "SELECT ?x ?a WHERE { VALUES ?x { 1 2 } BIND(NOW() AS ?a) }"
    rows_values: list[Any] = list(ds.query(values_rows_now))
    assert len(rows_values) == 2
    assert rows_values[0][1] == rows_values[1][1]


def test_lazy_join_preserves_outer_bindings_and_service_clauses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """evalLazyJoin must keep outer bindings when p1 projects/omits them, and SERVICE with LIMIT/VALUES stays eager."""
    import rdflib.plugins.sparql.evaluate as evaluate_mod
    from rdflib.plugins.sparql.sparql import FrozenBindings

    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.z1, ex.r, Literal(1)))
    g.add((ex.a, ex.p, Literal(2)))

    opt_subselect_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y ?s WHERE {
        ?z ex:r ?x .
        OPTIONAL {
            { SELECT ?y WHERE { VALUES ?y { 2 } } LIMIT 1 }
            ?s ex:p ?x .
        }
    }
    """
    assert list(g.query(opt_subselect_query)) == [(Literal(1), None, None)]

    opt_conflict_subselect_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?s WHERE {
        ?z ex:r ?x .
        OPTIONAL {
            { SELECT ?x WHERE { VALUES ?x { 2 } } LIMIT 1 }
            ?s ex:p ?x .
        }
    }
    """
    assert list(g.query(opt_conflict_subselect_query)) == [(Literal(1), None)]

    # Subquery private variables must not be compared against outer bindings.
    empty = Graph()
    opt_private_bind_subselect = (
        "SELECT ?x ?y WHERE { VALUES ?x { 1 } "
        "OPTIONAL { SELECT ?y WHERE { BIND(2 AS ?x) VALUES ?y { 3 } } } }"
    )
    assert list(empty.query(opt_private_bind_subselect)) == [
        (Literal(1), Literal(3)),
    ]

    # Conflicting projected variable in an OPTIONAL subquery leaves ?y unbound.
    opt_projected_conflict_subselect = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y WHERE {
        ?z ex:r ?x .
        OPTIONAL { SELECT ?x ?y WHERE { VALUES ?x { 2 } VALUES ?y { 3 } } }
    }
    """
    assert list(g.query(opt_projected_conflict_subselect)) == [
        (Literal(1), None),
    ]

    # Conflicting direct BIND inside OPTIONAL (not a subquery) leaves ?y unbound.
    opt_direct_bind_conflict = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?y WHERE {
        ?z ex:r ?x .
        OPTIONAL { BIND(2 AS ?x) VALUES ?y { 3 } }
    }
    """
    assert list(g.query(opt_direct_bind_conflict)) == [
        (Literal(1), None),
    ]

    def fake_call_service(
        ctx: QueryContext, service_url: str, service_query: str
    ) -> Any:
        yield FrozenBindings(ctx, {Variable("s"): ex.a})

    monkeypatch.setattr(evaluate_mod, "_callService", fake_call_service)

    service_p1_query = """
    PREFIX ex: <http://example.org/>
    SELECT ?x ?s WHERE {
        VALUES ?x { 1 }
        {
            SERVICE <http://example.org/ep> { SELECT ?s WHERE { ?s ex:q 1 } }
            ?s ex:p ?x .
        }
    }
    """
    assert list(g.query(service_p1_query)) == []

    for clause in ["LIMIT 1", "OFFSET 1", "VALUES ?w { 2 }"]:
        service_subselect_query = f"""
        PREFIX ex: <http://example.org/>
        SELECT ?y WHERE {{
            VALUES ?y {{ 2 }}
            {{
                VALUES ?z {{ 1 }}
                SERVICE <http://example.org/ep> {{
                    SELECT ?y WHERE {{ VALUES ?y {{ 1 2 }} }} {clause}
                }}
            }}
        }}
        """
        compiled = translateQuery(parseQuery(service_subselect_query))
        assert compiled.algebra.p.p.lazy is False


def test_optional_join_preserves_outer_bindings_and_filter_scope() -> None:
    """evalLeftJoin evaluates its filter on the merged row, preserves outer bindings, and rejects conflicts."""
    empty = Graph()

    # Subquery emits only ?y; LeftJoin filter must still see left-hand ?x.
    opt_subquery_filter = (
        "SELECT ?x ?y WHERE { VALUES ?x { 1 } "
        "OPTIONAL { { SELECT ?x ?y WHERE { VALUES ?y { 3 } } } FILTER(?x = 1) } }"
    )
    assert list(empty.query(opt_subquery_filter)) == [
        (Literal(1), Literal(3)),
    ]

    # Empty subquery row inside nested OPTIONAL must not drop outer ?x = 1 or
    # overwrite conflicting ?x = 2 from the inner OPTIONAL match.
    g = Graph()
    g.add((URIRef("urn:s"), URIRef("urn:p"), Literal(2)))
    nested_opt_empty_subquery = (
        "SELECT ?x ?s WHERE { VALUES ?x { 1 } "
        "OPTIONAL { { SELECT ?y WHERE {} } OPTIONAL { ?s <urn:p> ?x } } }"
    )
    assert list(g.query(nested_opt_empty_subquery)) == [
        (Literal(1), None),
    ]

    # Nested OPTIONAL where inner p1 also binds ?x keeps ?x in scope for inner FILTER.
    nested_opt_inner_bound = (
        "SELECT ?x ?y WHERE { VALUES ?x { 1 } "
        "OPTIONAL { VALUES ?x { 1 } OPTIONAL { VALUES ?y { 2 } FILTER(?x = 1) } } }"
    )
    assert list(empty.query(nested_opt_inner_bound)) == [
        (Literal(1), Literal(2)),
    ]

    # Nested OPTIONAL where ?x is only bound outside must not leak ?x into inner FILTER.
    nested_opt_outer_only = (
        "SELECT ?x ?y WHERE { VALUES ?x { 1 } "
        "OPTIONAL { VALUES ?z { 10 } OPTIONAL { VALUES ?y { 2 } FILTER(?x = 1) } } }"
    )
    assert list(empty.query(nested_opt_outer_only)) == [
        (Literal(1), None),
    ]

    # Conflicting subquery row with matching FILTER must not join.
    opt_subquery_conflict = (
        "SELECT ?x ?y WHERE { VALUES ?x { 1 } "
        "OPTIONAL { { SELECT ?x ?y WHERE { VALUES (?x ?y) { (2 3) } } } FILTER(?y = 3) } }"
    )
    assert list(empty.query(opt_subquery_conflict)) == [
        (Literal(1), None),
    ]

    # Projected-but-unbound ?x in an inner subquery must not inherit outer ?x = 1
    # during the LeftJoin fallback check or inner FILTER evaluation.
    nested_opt_projected_unbound_conflict = (
        "SELECT ?x ?y ?s WHERE { VALUES ?x { 1 } "
        "OPTIONAL { { SELECT ?x ?y WHERE { VALUES ?y { 3 } } } "
        "OPTIONAL { ?s <urn:p> ?x } } }"
    )
    assert list(g.query(nested_opt_projected_unbound_conflict)) == [
        (Literal(1), None, None),
    ]

    nested_opt_projected_unbound_filter = (
        "SELECT ?x ?y ?z WHERE { VALUES ?x { 1 } "
        "OPTIONAL { { SELECT ?x ?y WHERE { VALUES ?y { 3 } } } "
        "OPTIONAL { VALUES ?z { 2 } FILTER(?x = 1) } } }"
    )
    assert list(empty.query(nested_opt_projected_unbound_filter)) == [
        (Literal(1), Literal(3), None),
    ]
