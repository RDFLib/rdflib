from fractions import Fraction
from textwrap import dedent

import pytest

import rdflib
from rdflib import RDF, RDFS, XSD, BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.compare import isomorphic
from rdflib.plugins.serializers.turtle import TurtleSerializer


@pytest.mark.parametrize("rdf_format", ["turtle", "n3", "trig"])
def test_typed_literals_keep_their_lexical_forms(monkeypatch, rdf_format):
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    terms = [
        ("1", XSD.boolean),
        ("007", XSD.integer),
        (1.1, XSD.integer),
        (1.5j, XSD.decimal),
        ("1", XSD.decimal),
        ("20", XSD.double),
        ("true", XSD.boolean),
        ("7", XSD.integer),
        ("1.25", XSD.decimal),
        ("2.00E+01", XSD.double),
    ]
    expected = {
        (URIRef(f"urn:s:{index}"), URIRef("urn:p"), Literal(text, datatype=datatype))
        for index, (text, datatype) in enumerate(terms)
    }
    dataset = Dataset()
    for triple in expected:
        dataset.default_graph.add(triple)
    source = dataset if rdf_format == "trig" else dataset.default_graph
    data = source.serialize(format=rdf_format)
    parsed = Dataset()
    if rdf_format == "trig":
        parsed.parse(data=data, format=rdf_format)
    else:
        parsed.default_graph.parse(data=data, format=rdf_format)
    assert set(parsed.default_graph) == expected


def test_turtle_final_dot():
    """
    https://github.com/RDFLib/rdflib/issues/282
    """

    g = Graph()
    u = URIRef("http://ex.org/bob.")
    g.bind("ns", "http://ex.org/")
    g.add((u, u, u))
    s = g.serialize(format="turtle", encoding="latin-1")
    assert b"ns:bob." not in s


def test_turtle_bool_list():
    subject = URIRef("http://localhost/user")
    predicate = URIRef("http://localhost/vocab#hasList")
    g1 = Graph()
    list_item1 = BNode()
    list_item2 = BNode()
    list_item3 = BNode()
    g1.add((subject, predicate, list_item1))
    g1.add((list_item1, RDF.first, Literal(True)))
    g1.add((list_item1, RDF.rest, list_item2))
    g1.add((list_item2, RDF.first, Literal(False)))
    g1.add((list_item2, RDF.rest, list_item3))
    g1.add((list_item3, RDF.first, Literal(True)))
    g1.add((list_item3, RDF.rest, RDF.nil))

    ttl_dump = g1.serialize(format="turtle")
    g2 = Graph()
    g2.parse(data=ttl_dump, format="turtle")

    list_id = g2.value(subject, predicate)
    bool_list = [i.toPython() for i in Collection(g2, list_id)]
    assert bool_list == [True, False, True]


def test_unicode_escaping():
    turtle_string = " <http://example.com/A> <http://example.com/B> <http://example.com/aaa\\u00F3bbbb> . <http://example.com/A> <http://example.com/C> <http://example.com/zzz\\U00100000zzz> . <http://example.com/A> <http://example.com/D> <http://example.com/aaa\\u00f3bbb> ."
    g = Graph()

    # shouldn't get an exception
    g.parse(data=turtle_string, format="turtle")
    triples = sorted(list(g))
    assert len(triples) == 3
    print(triples)
    # Now check that was decoded into python values properly
    assert triples[0][2] == URIRef("http://example.com/aaa\xf3bbbb")
    assert triples[1][2] == URIRef("http://example.com/zzz\U00100000zzz")
    assert triples[2][2] == URIRef("http://example.com/aaa\xf3bbb")


def test_turtle_valid_list():
    ns = Namespace("http://example.org/ns/")
    g = Graph()
    g.parse(
        data="""
            @prefix : <{0}> .
            :s :p (""), (0), (false) .
            """.format(ns),
        format="turtle",
    )

    turtle_serializer = TurtleSerializer(g)

    for o in g.objects(ns.s, ns.p):
        assert turtle_serializer.is_valid_list(o)


def test_turtle_shared_list_tail_round_trips():
    """
    A list cell that is pointed to from more than one place (here, the tail of
    one list is also referenced directly by another subject) cannot be safely
    written with ``( … )`` collection syntax: the inline form only defines the
    cell once, at whichever reference happens to consume it, leaving the other
    reference dangling in the output.

    https://github.com/RDFLib/rdflib/issues/282 and related discussions cover
    the general "isValidList" heuristic; this specifically covers sharing of
    interior cells (not just of the list head).
    """
    ns = Namespace("http://example.org/ns/")
    g = Graph()
    tail = BNode()
    head = BNode()
    g.add((tail, RDF.first, Literal("b")))
    g.add((tail, RDF.rest, RDF.nil))
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, tail))
    g.add((ns.s1, ns.p, head))
    g.add((ns.s2, ns.p, tail))

    turtle_serializer = TurtleSerializer(g)
    # The shared tail must not be considered part of a safely-inlineable list.
    assert turtle_serializer.is_valid_list(head) is False
    assert turtle_serializer.is_valid_list(tail) is False

    ttl_dump = g.serialize(format="turtle")
    g2 = Graph()
    g2.parse(data=ttl_dump, format="turtle")
    assert len(g2) == len(g)
    assert isomorphic(g, g2)


def test_turtle_private_list_still_uses_collection_syntax():
    """A list that nothing else points into should still serialize compactly."""
    ns = Namespace("http://example.org/ns/")
    g = Graph()
    g.parse(
        data="""
            @prefix : <{0}> .
            :s :p ("a" "b" "c") .
            """.format(ns),
        format="turtle",
    )
    output = g.serialize(format="turtle")
    assert "(" in output
    g2 = Graph()
    g2.parse(data=output, format="turtle")
    assert isomorphic(g, g2)


def _make_list_graph_with_tail_sorting_first(cell_count: int) -> Graph:
    """Build a graph whose list tail BNode sorts before the remaining cells."""
    g = Graph()
    ex = Namespace("http://www.ex.org/")
    p1 = BNode("p1")
    p2 = BNode("p2")
    # Force the tail cell to sort before earlier cells while other cells stay in chain order.
    cells = [BNode(f"b_cell{i:04d}") for i in range(1, cell_count)] + [
        BNode(f"a_cell{cell_count}")
    ]
    items = [BNode(f"i{i}") for i in range(1, cell_count + 1)]

    g.add((ex.a, ex.x, p1))
    g.add((ex.a, ex.x, p2))
    g.add((p2, ex.z, p1))
    g.add((p1, ex.y, cells[0]))
    for idx, (cell, item) in enumerate(zip(cells, items)):
        g.add((cell, RDF.first, item))
        g.add((cell, RDF.rest, cells[idx + 1] if idx + 1 < len(cells) else RDF.nil))
    return g


@pytest.mark.parametrize("format", ["turtle", "longturtle"])
@pytest.mark.parametrize("cell_count", [4, 300])
def test_turtle_list_with_bnodes_round_trips(format: str, cell_count: int) -> None:
    """
    Regression test for https://github.com/RDFLib/rdflib/issues/802.

    When a subject referencing an rdf:List is itself referenced multiple times,
    ``order_subjects()`` can serialize a later list cell before an earlier one.
    ``is_valid_list()`` must reject any chain containing an already-serialized
    cell so ``do_list()`` does not re-emit the tail as duplicate triples, and
    falling back to blank-node serialization must respect ``max_depth`` so
    long rejected chains do not hit ``RecursionError``.
    """
    g = _make_list_graph_with_tail_sorting_first(cell_count)
    ttl_dump = g.serialize(format=format)
    g2 = Graph()
    g2.parse(data=ttl_dump, format="turtle")
    assert len(g2) == len(g) == 4 + 2 * cell_count
    assert isomorphic(g, g2)


def test_turtle_cyclic_list_terminates_and_round_trips() -> None:
    """A cyclic rdf:rest chain without external references must not loop or drop triples."""
    g = Graph()
    c1 = BNode("c1")
    c2 = BNode("c2")
    g.add((c1, RDF.first, Literal("a")))
    g.add((c1, RDF.rest, c2))
    g.add((c2, RDF.first, Literal("b")))
    g.add((c2, RDF.rest, c1))

    ttl_dump = g.serialize(format="turtle")
    g2 = Graph()
    g2.parse(data=ttl_dump, format="turtle")
    assert len(g2) == len(g) == 4
    assert isomorphic(g, g2)


def test_turtle_uri_and_non_list_tail_cell_round_trips() -> None:
    """List chains with a URIRef cell or non-list tail node must not inline as ()."""
    ex = Namespace("http://www.ex.org/")
    g_uri = Graph()
    c1 = BNode()
    c2 = ex.cell2
    g_uri.add((ex.s, ex.p, c1))
    g_uri.add((c1, RDF.first, Literal("a")))
    g_uri.add((c1, RDF.rest, c2))
    g_uri.add((c2, RDF.first, Literal("b")))
    g_uri.add((c2, RDF.rest, RDF.nil))

    parsed_uri = Graph().parse(data=g_uri.serialize(format="turtle"), format="turtle")
    assert len(parsed_uri) == len(g_uri) == 5
    assert isomorphic(g_uri, parsed_uri)

    g_bad_tail = Graph()
    h = BNode()
    tail = BNode()
    g_bad_tail.add((ex.s, ex.p, h))
    g_bad_tail.add((h, RDF.first, Literal("a")))
    g_bad_tail.add((h, RDF.rest, tail))
    g_bad_tail.add((tail, ex.k1, Literal("v1")))
    g_bad_tail.add((tail, ex.k2, Literal("v2")))

    parsed_bad_tail = Graph().parse(
        data=g_bad_tail.serialize(format="turtle"), format="turtle"
    )
    assert len(parsed_bad_tail) == len(g_bad_tail) == 5
    assert isomorphic(g_bad_tail, parsed_bad_tail)

    g_empty_str_rest = Graph()
    cell = BNode()
    g_empty_str_rest.add((ex.s, ex.p, cell))
    g_empty_str_rest.add((cell, RDF.first, Literal("a")))
    g_empty_str_rest.add((cell, RDF.rest, Literal("")))

    parsed_empty_str_rest = Graph().parse(
        data=g_empty_str_rest.serialize(format="turtle"), format="turtle"
    )
    assert len(parsed_empty_str_rest) == len(g_empty_str_rest) == 3
    assert isomorphic(g_empty_str_rest, parsed_empty_str_rest)


def test_turtle_namespace():
    graph = Graph()
    graph.bind("OBO", "http://purl.obolibrary.org/obo/")
    graph.bind("GENO", "http://purl.obolibrary.org/obo/GENO_")
    graph.bind("RO", "http://purl.obolibrary.org/obo/RO_")
    graph.bind("RO_has_phenotype", "http://purl.obolibrary.org/obo/RO_0002200")
    graph.bind("SERIAL", "urn:ISSN:")
    graph.bind("EX", "http://example.org/")
    graph.add(
        (
            URIRef("http://example.org"),
            URIRef("http://purl.obolibrary.org/obo/RO_0002200"),
            URIRef("http://purl.obolibrary.org/obo/GENO_0000385"),
        )
    )
    graph.add(
        (
            URIRef("urn:ISSN:0167-6423"),
            RDFS.label,
            Literal("Science of Computer Programming"),
        )
    )
    graph.add(
        (
            URIRef("http://example.org/name_with_(parenthesis)"),
            RDFS.label,
            Literal("URI with parenthesis"),
        )
    )
    output = [
        val
        for val in graph.serialize(format="turtle").splitlines()
        if not val.startswith("@prefix")
    ]
    output = " ".join(output)
    assert "RO_has_phenotype:" in output
    assert "GENO:0000385" in output
    assert "SERIAL:0167-6423" in output
    assert r"EX:name_with_\(parenthesis\)" in output


def test_turtle_undeclared_prefix_when_using_base():
    """
    See https://github.com/RDFLib/rdflib/issues/3160
    """
    from rdflib import Graph, Literal, URIRef

    g = Graph()
    g.add(
        (
            URIRef("https://example.com/subject"),
            URIRef("https://example.com/p/predicate"),
            Literal("object"),
        )
    )
    output = g.serialize(base="https://example.com/")
    expected = dedent("""
        BASE <https://example.com/>
        PREFIX ns1: <https://example.com/p/>

        <subject>
            ns1:predicate "object" ;
        .
    """)
    assert output.strip() == expected.strip()


@pytest.mark.parametrize("format", ["turtle", "longturtle", "n3", "trig"])
@pytest.mark.parametrize("value", [Fraction(1, 2), Fraction(-2, 3), Fraction(2)])
def test_turtle_rational_round_trips(format: str, value: Fraction) -> None:
    """An owl:rational literal has no bare form in Turtle, N3 or TriG."""
    literal = Literal(value)
    graph = Dataset() if format == "trig" else Graph()
    graph.add((URIRef("urn:s"), URIRef("urn:p"), literal))
    output = graph.serialize(format=format)
    parse_format = "turtle" if format == "longturtle" else format
    parsed = (Dataset() if format == "trig" else Graph()).parse(
        data=output, format=parse_format
    )
    assert list(parsed.objects()) == [literal]
