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


def test_turtle_prefix_rewrite_skips_occupied_prefixes() -> None:
    graph = Graph()
    first = Namespace("https://example.org/first/")
    second = Namespace("https://example.org/second/")
    third = Namespace("https://example.org/third/")
    graph.bind("p_9", first)
    graph.bind("pp_9", second)
    graph.bind("_9", third)
    # One triple reserves both alternatives before the object needs a rewrite.
    graph.add((first.s, second.p, third.o))

    output = graph.serialize(format="turtle")

    assert "ppp_9:o" in output
    assert isomorphic(graph, Graph().parse(data=output, format="turtle"))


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


@pytest.mark.parametrize("format", ["turtle", "longturtle", "origturtle", "n3", "trig"])
@pytest.mark.parametrize(
    "data",
    [
        pytest.param("eg:s <urn:p> <urn:o> .", id="subject"),
        pytest.param("<urn:s> <urn:p> eg:o .", id="object"),
        pytest.param('<urn:s> <urn:p> "v"^^eg:dt .', id="datatype"),
        pytest.param("<urn:s> eg: <urn:o> .", id="predicate"),
    ],
)
def test_prefix_bound_by_dotted_predicate_is_declared(data: str, format: str) -> None:
    """
    A predicate ending in "." is written in full, but binds a generated prefix.
    Another name in its namespace must not be written with an undeclared prefix.
    """
    # This store keeps the order in which triples were added.
    graph = Graph(store="SimpleMemory", bind_namespaces="none")
    graph += Graph().parse(data=f"PREFIX eg: <http://example.org/> {data}")
    graph.add((URIRef("urn:t"), URIRef("http://example.org/a."), Literal("v")))
    output = graph.serialize(format=format)
    parse_format = "turtle" if format in ("longturtle", "origturtle") else format
    result = Dataset().parse(data=output, format=parse_format)
    assert {quad[:3] for quad in result.quads()} == set(graph)


@pytest.mark.parametrize("format", ["turtle", "longturtle", "origturtle", "n3", "trig"])
def test_dotted_predicate_becomes_a_namespace(format: str) -> None:
    graph = Graph(store="SimpleMemory", bind_namespaces="none")
    # The second predicate binds a prefix for the entire first predicate.
    for predicate in ("http://example.org/#.", "http://example.org/#.a."):
        graph.add((URIRef("urn:s"), URIRef(predicate), Literal("v")))
    output = graph.serialize(format=format)
    parse_format = "turtle" if format in ("longturtle", "origturtle") else format
    result = Dataset().parse(data=output, format=parse_format)
    assert {quad[:3] for quad in result.quads()} == set(graph)


def test_prefix_bound_by_dotted_predicate_is_declared_for_graph_name() -> None:
    dataset = Dataset(bind_namespaces="none")
    triple = (URIRef("urn:s"), URIRef("http://example.org/a."), Literal("v"))
    dataset.graph(URIRef("http://example.org/g")).add(triple)
    output = dataset.serialize(format="trig")
    parsed = Dataset().parse(data=output, format="trig")
    assert set(parsed.quads()) == set(dataset.quads())


def test_dotted_predicate_declares_no_unused_prefix() -> None:
    graph = Graph(bind_namespaces="none")
    graph.add((URIRef("urn:s"), URIRef("http://example.org/a."), Literal("v")))
    assert "PREFIX" not in graph.serialize(format="turtle")


def test_no_extra_prefix_lookup_without_dotted_predicate(monkeypatch) -> None:
    graph = Graph(bind_namespaces="none")
    subject = URIRef("http://example.org/s")
    graph.add((subject, URIRef("urn:p"), Literal("v")))
    lookups = []
    compute_qname = graph.compute_qname

    def count_lookup(uri, generate=True):
        if uri == subject:
            lookups.append(uri)
        return compute_qname(uri, generate=generate)

    monkeypatch.setattr(graph, "compute_qname", count_lookup)
    graph.serialize(format="turtle")
    # At most one lookup during preprocessing and one when writing the body.
    assert len(lookups) <= 2
