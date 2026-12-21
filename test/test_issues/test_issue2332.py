from __future__ import annotations

from rdflib import RDF, RDFS, Graph, Literal, Namespace, Variable


def test_values_followed_by_optional_with_unrelated_triple() -> None:
    """VALUES bindings must stay in scope on the left side of OPTIONAL (LeftJoin).

    Regression test for https://github.com/RDFLib/rdflib/issues/2332.
    """
    g = Graph()
    query = """
    SELECT *
    WHERE {
        VALUES ?s { rdfs:Class }
        OPTIONAL { ?s a ?type }
    }
    """

    assert list(g.query(query)) == [(None, RDFS.Class)]

    # Adding an unrelated triple matching the OPTIONAL predicate must not drop
    # the VALUES solution row.
    g.add((RDFS.label, RDF.type, RDF.Property))
    assert list(g.query(query)) == [(None, RDFS.Class)]


def test_multi_var_values_with_undef_and_optional() -> None:
    """Multi-column VALUES with UNDEF preserves bound columns across OPTIONAL."""
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.other, ex.p, Literal("match")))
    g.add((ex.target, ex.p, Literal("target-match")))

    query = """
    PREFIX ex: <http://example.org/>
    SELECT ?s ?p ?o
    WHERE {
        VALUES (?s ?p) {
            (ex:missing UNDEF)
            (ex:target ex:p)
        }
        OPTIONAL { ?s ?p ?o }
    }
    """

    rows = set(g.query(query))
    assert rows == {
        (ex.missing, None, None),
        (ex.target, ex.p, Literal("target-match")),
    }


def test_values_inside_join_before_optional() -> None:
    """Nested Join(..., VALUES) preserves VALUES variables in LeftJoin.p1._vars."""
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.anchor, RDF.type, ex.Anchor))
    g.add((ex.other, ex.label, Literal("other")))

    query = """
    PREFIX ex: <http://example.org/>
    SELECT ?a ?s ?l
    WHERE {
        ?a a ex:Anchor .
        VALUES ?s { ex:missing }
        OPTIONAL { ?s ex:label ?l }
    }
    """

    assert list(g.query(query)) == [(ex.anchor, ex.missing, None)]


def test_values_vars_populated_in_algebra() -> None:
    """ToMultiSet and values algebra nodes record bound variables in _vars."""
    from rdflib.plugins.sparql import prepareQuery

    alg = prepareQuery(
        "SELECT * WHERE { VALUES (?s ?u) { (<urn:s> UNDEF) } OPTIONAL { ?s ?u ?o } }"
    ).algebra
    left_join = alg.p.p
    assert left_join.p1._vars == {Variable("s"), Variable("u")}
