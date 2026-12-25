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

    assert g.query(query).bindings == [{Variable("s"): RDFS.Class}]

    # Adding an unrelated triple matching the OPTIONAL predicate must not drop
    # the VALUES solution row.
    g.add((RDFS.label, RDF.type, RDF.Property))
    assert g.query(query).bindings == [{Variable("s"): RDFS.Class}]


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


def test_subquery_tomultiset_vars_excludes_inscope_chars() -> None:
    """Subquery ToMultiSet nodes without _inScope keep exact Variable _vars."""
    from rdflib.plugins.sparql import prepareQuery

    alg = prepareQuery(
        "SELECT * WHERE { { SELECT ?x WHERE { ?x a ?t } } OPTIONAL { ?x a ?y } }"
    ).algebra
    left_join = alg.p.p
    assert left_join.p1._vars == {Variable("x"), Variable("t")}
    assert all(isinstance(v, Variable) for v in left_join.p1._vars)


def test_undef_values_does_not_leak_inherited_bindings_into_optional() -> None:
    """UNDEF in an inner VALUES must not keep outer bindings during OPTIONAL fallback."""
    g = Graph()
    g.add((Namespace("urn:")["other"], Namespace("urn:")["p"], Literal("match")))

    query = """
    SELECT ?s ?a ?o WHERE {
        VALUES ?s { <urn:missing> }
        {
            VALUES ?s { UNDEF }
            BIND(<urn:anchor> AS ?a)
            OPTIONAL { ?s <urn:p> ?o }
        }
    }
    """
    assert list(g.query(query)) == []


def test_undef_values_does_not_leak_inherited_bindings_into_filter() -> None:
    """UNDEF in an inner VALUES must remain unbound for FILTER in that scope."""
    g = Graph()
    query = """
    SELECT ?s WHERE {
        VALUES ?s { <urn:missing> }
        {
            VALUES ?s { UNDEF }
            FILTER(isIRI(?s))
        }
    }
    """
    assert list(g.query(query)) == []


def test_undef_values_followed_by_bgp_clears_undef_for_optional() -> None:
    """A BGP matching a variable after UNDEF binds it for subsequent OPTIONAL."""
    ex = Namespace("urn:")
    g = Graph()
    g.add((ex["missing"], ex["q"], Literal("ok")))
    g.add((ex["other"], ex["p"], Literal("match")))

    query = """
    SELECT ?s ?q ?o WHERE {
        VALUES ?s { <urn:missing> }
        {
            VALUES ?s { UNDEF }
            ?s <urn:q> ?q .
            OPTIONAL { ?s <urn:p> ?o }
        }
    }
    """
    assert list(g.query(query)) == [(ex["missing"], Literal("ok"), None)]
