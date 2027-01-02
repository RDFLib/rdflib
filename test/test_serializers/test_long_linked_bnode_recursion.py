from __future__ import annotations

from collections.abc import MutableSequence
from io import BytesIO
from typing import Any

import pytest

from rdflib import RDF, BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.compare import isomorphic
from rdflib.graph import QuotedGraph
from rdflib.namespace import OWL
from rdflib.plugins.parsers.notation3 import BadSyntax, RDFSink, SinkParser
from rdflib.plugins.serializers.origturtle import OrigTurtleSerializer
from rdflib.plugins.serializers.turtle import TurtleSerializer
from rdflib.term import Node

EX = Namespace("http://example.org/")


def _build_bnode_chain(depth: int) -> Graph:
    """Build a root -> firstItem -> [ itemContent "0" ; nextItem [ ... ] ] chain."""
    g = Graph()
    g.bind("ex", EX)
    cur = BNode()
    g.add((EX.root, EX.firstItem, cur))
    for i in range(depth):
        g.add((cur, EX.itemContent, Literal(str(i))))
        nxt = BNode()
        g.add((cur, EX.nextItem, nxt))
        cur = nxt
    g.add((cur, EX.itemContent, Literal(str(depth))))
    return g


def _assert_bnode_chain(g: Graph, depth: int) -> None:
    """Verify exact triple count and full iterative chain structure."""
    assert len(g) == 2 * depth + 2
    cur = g.value(EX.root, EX.firstItem)
    assert isinstance(cur, BNode)
    seen: set[BNode] = set()
    for i in range(depth):
        assert cur not in seen
        seen.add(cur)
        assert g.value(cur, EX.itemContent) == Literal(str(i))
        nxt = g.value(cur, EX.nextItem)
        assert isinstance(nxt, BNode)
        cur = nxt
    assert cur not in seen
    assert g.value(cur, EX.itemContent) == Literal(str(depth))
    assert g.value(cur, EX.nextItem) is None


def _build_nested_list_graph(depth: int) -> Graph:
    """Build a depth-nested RDF collection: ex:root ex:list ( ( ... "leaf" ... ) )."""
    g = Graph()
    g.bind("ex", EX)
    head = BNode()
    g.add((EX.root, EX.list, head))
    cur = head
    for _ in range(depth - 1):
        inner = BNode()
        g.add((cur, RDF.first, inner))
        g.add((cur, RDF.rest, RDF.nil))
        cur = inner
    g.add((cur, RDF.first, Literal("leaf")))
    g.add((cur, RDF.rest, RDF.nil))
    return g


def _assert_nested_list_graph(g: Graph, depth: int) -> None:
    assert len(g) == 2 * depth + 1
    cur = g.value(EX.root, EX.list)
    for _ in range(depth - 1):
        assert isinstance(cur, BNode)
        assert g.value(cur, RDF.rest) == RDF.nil
        cur = g.value(cur, RDF.first)
    assert isinstance(cur, BNode)
    assert g.value(cur, RDF.first) == Literal("leaf")
    assert g.value(cur, RDF.rest) == RDF.nil


def _build_mixed_bnode_list_graph(levels: int) -> Graph:
    """Build alternating [ ex:list ( [ ex:list ( ... ) ] ) ] nesting."""
    g = Graph()
    g.bind("ex", EX)
    cur = BNode()
    g.add((EX.root, EX.start, cur))
    for i in range(levels):
        g.add((cur, EX.idx, Literal(i)))
        cell = BNode()
        nxt = BNode()
        g.add((cur, EX.list, cell))
        g.add((cell, RDF.first, nxt))
        g.add((cell, RDF.rest, RDF.nil))
        cur = nxt
    g.add((cur, EX.idx, Literal(levels)))
    return g


def _assert_mixed_bnode_list_graph(g: Graph, levels: int) -> None:
    assert len(g) == 4 * levels + 2
    cur = g.value(EX.root, EX.start)
    for i in range(levels):
        assert isinstance(cur, BNode)
        assert g.value(cur, EX.idx) == Literal(i)
        cell = g.value(cur, EX.list)
        assert isinstance(cell, BNode)
        assert g.value(cell, RDF.rest) == RDF.nil
        cur = g.value(cell, RDF.first)
    assert isinstance(cur, BNode)
    assert g.value(cur, EX.idx) == Literal(levels)
    assert g.value(cur, EX.list) is None


@pytest.mark.parametrize(
    ("serialize_format", "parse_format"),
    [
        ("turtle", "turtle"),
        ("longturtle", "turtle"),
        ("n3", "n3"),
        ("origturtle", "turtle"),
    ],
)
def test_deep_bnode_chain_roundtrip(serialize_format: str, parse_format: str) -> None:
    depth = 1500
    g = _build_bnode_chain(depth)
    data = g.serialize(format=serialize_format)
    parsed = Graph().parse(data=data, format=parse_format)
    _assert_bnode_chain(parsed, depth)


@pytest.mark.parametrize(
    ("serialize_format", "parse_format"),
    [
        ("turtle", "turtle"),
        ("longturtle", "turtle"),
        ("n3", "n3"),
        ("origturtle", "turtle"),
    ],
)
def test_medium_bnode_chain_isomorphic(
    serialize_format: str, parse_format: str
) -> None:
    depth = 250
    g = _build_bnode_chain(depth)
    data = g.serialize(format=serialize_format)
    parsed = Graph().parse(data=data, format=parse_format)
    assert isomorphic(g, parsed)


def test_deep_bnode_chain_dataset_trig_roundtrip() -> None:
    depth = 1500
    g = _build_bnode_chain(depth)
    ds = Dataset()
    ds.bind("ex", EX)
    named = ds.graph(EX.g1)
    for triple in g:
        named.add(triple)

    trig_data = ds.serialize(format="trig")
    parsed_ds = Dataset().parse(data=trig_data, format="trig")
    _assert_bnode_chain(parsed_ds.graph(EX.g1), depth)

    # Also verify parsing a 1,500-deep inline blank-node chain directly in TriG.
    inline_trig = (
        "@prefix ex: <http://example.org/> .\n"
        "ex:g1 { ex:root ex:firstItem "
        + "".join(f'[ ex:itemContent "{i}" ; ex:nextItem ' for i in range(depth))
        + f'[ ex:itemContent "{depth}" ]'
        + " ]" * depth
        + " . }"
    )
    parsed_inline = Dataset().parse(data=inline_trig, format="trig")
    _assert_bnode_chain(parsed_inline.graph(EX.g1), depth)


@pytest.mark.parametrize(
    ("serialize_format", "parse_format"),
    [
        ("turtle", "turtle"),
        ("longturtle", "turtle"),
        ("n3", "n3"),
        ("origturtle", "turtle"),
    ],
)
def test_deep_nested_collection_roundtrip(
    serialize_format: str, parse_format: str
) -> None:
    depth = 1500
    g = _build_nested_list_graph(depth)
    data = g.serialize(format=serialize_format)
    parsed = Graph().parse(data=data, format=parse_format)
    _assert_nested_list_graph(parsed, depth)


@pytest.mark.parametrize(
    ("serialize_format", "parse_format"),
    [
        ("turtle", "turtle"),
        ("longturtle", "turtle"),
        ("n3", "n3"),
        ("origturtle", "turtle"),
    ],
)
def test_deep_mixed_bnode_and_collection_roundtrip(
    serialize_format: str, parse_format: str
) -> None:
    levels = 600  # 1,200 nested [ ... ] / ( ... ) frames
    g = _build_mixed_bnode_list_graph(levels)
    data = g.serialize(format=serialize_format)
    parsed = Graph().parse(data=data, format=parse_format)
    _assert_mixed_bnode_list_graph(parsed, levels)


def test_parse_deep_nested_turtle_syntax_variants() -> None:
    depth = 1500
    # Empty [], trailing/repeated ';', multi-object ',' inside deep nesting.
    doc = (
        "@prefix ex: <http://example.org/> .\n"
        "ex:root ex:p "
        + "[ ; ex:tag ex:a , ex:b ; ex:empty [] ; ex:nil () ; ex:next " * 300
        + "[ ex:next " * (depth - 300)
        + "ex:end"
        + " ; ]" * (depth - 300)
        + " ; ; ]" * 300
        + " ."
    )
    g = Graph().parse(data=doc, format="turtle")
    assert len(g) == 1 + 300 * 5 + (depth - 300)

    # 1,500-deep nested RDF collection parsed directly.
    list_doc = (
        "@prefix ex: <http://example.org/> .\n"
        "ex:root ex:list " + "( " * depth + '"leaf"' + " )" * depth + " ."
    )
    g_list = Graph().parse(data=list_doc, format="turtle")
    _assert_nested_list_graph(g_list, depth)


def test_n3_extensions_preserved_with_iterative_parser() -> None:
    # [= ... ] and :- and ! / ^ paths in N3 mode
    n3_doc = """
    @prefix ex: <http://example.org/> .
    ex:root ex:p [ = ex:named ; ex:q [ ex:r "ok" ] ] .
    ex:s1 :- [ ex:p1 ex:o1 ] ; ex:p2 ex:o2 .
    [ ex:a ex:b ]!ex:fwd^ex:rev ex:p3 ex:o3 .
    ( ex:i1 ex:i2 )!ex:headProp ex:p4 ex:o4 .
    """
    g = Graph().parse(data=n3_doc, format="n3")
    assert (EX.root, EX.p, EX.named) in g
    assert (EX.s1, EX.p1, EX.o1) in g
    assert (EX.s1, EX.p2, EX.o2) in g
    assert any(o == EX.o3 for _, _, o in g.triples((None, EX.p3, None)))
    assert any(o == EX.o4 for _, _, o in g.triples((None, EX.p4, None)))

    # [= a , b ] creates owl:sameAs triples in N3 mode
    n3_eq = """
    @prefix ex: <http://example.org/> .
    ex:root ex:p [ = ex:a , ex:b ; ex:q ex:v ] .
    """
    g_eq = Graph().parse(data=n3_eq, format="n3")
    assert (EX.root, EX.p, EX.a) in g_eq
    assert (EX.a, OWL.sameAs, EX.b) in g_eq
    assert (EX.a, EX.q, EX.v) in g_eq

    # Nested formula with deep blank-node chain inside N3 mode
    depth = 400
    n3_formula = (
        "@prefix ex: <http://example.org/> .\n"
        "{ ex:root ex:p " + "[ ex:p " * depth + "ex:end" + " ]" * depth + " . } "
        "ex:implies { ex:done ex:ok true . } ."
    )
    ds = Dataset()
    ds.parse(data=n3_formula, format="n3")
    outer_triples = list(ds.default_graph.triples((None, EX.implies, None)))
    assert len(outer_triples) == 1
    lhs_formula, _, rhs_formula = outer_triples[0]
    assert isinstance(lhs_formula, QuotedGraph)
    assert isinstance(rhs_formula, QuotedGraph)
    assert len(lhs_formula) == depth + 1
    cur: Node | None = EX.root
    for _ in range(depth):
        cur = lhs_formula.value(cur, EX.p)
        assert isinstance(cur, BNode)
    assert lhs_formula.value(cur, EX.p) == EX.end
    assert list(rhs_formula.triples((None, None, None))) == [
        (EX.done, EX.ok, Literal(True))
    ]
    assert (EX.done, EX.ok, Literal(True)) not in ds.default_graph
    assert ds.default_graph.value(EX.root, EX.p) is None


@pytest.mark.parametrize(
    "bad_turtle",
    [
        "@prefix ex: <http://example.org/> .\nex:root ex:p " + "[ ex:p " * 1200,
        "@prefix ex: <http://example.org/> .\nex:root ex:p " + "( " * 1200,
        "@prefix ex: <http://example.org/> .\nex:root ex:p "
        + "[ ex:p " * 1200
        + "ex:end"
        + " )" * 1200
        + " .",
        "@prefix ex: <http://example.org/> .\nex:root ex:p [ = ex:a ] .",
        "@prefix ex: <http://example.org/> .\nex:root ex:p "
        + "[ ex:p " * 500
        + "[ = ex:a ]"
        + " ]" * 500
        + " .",
        "@prefix ex: <http://example.org/> .\nex:root :- [ ex:p ex:a ] .",
    ],
)
def test_deep_malformed_turtle_raises_bad_syntax(bad_turtle: str) -> None:
    with pytest.raises(BadSyntax):
        Graph().parse(data=bad_turtle, format="turtle")


def test_shallow_golden_output_unchanged() -> None:
    g = Graph()
    g.bind("ex", EX)
    b1 = BNode()
    b2 = BNode()
    c1 = BNode()
    c2 = BNode()
    g.add((EX.root, EX.a, b1))
    g.add((b1, EX.b, Literal("1")))
    g.add((b1, EX.c, b2))
    g.add((b2, EX.d, Literal("2")))
    g.add((EX.root, EX.items, c1))
    g.add((c1, RDF.first, URIRef("http://example.org/x")))
    g.add((c1, RDF.rest, c2))
    g.add((c2, RDF.first, URIRef("http://example.org/y")))
    g.add((c2, RDF.rest, RDF.nil))

    expected_turtle = (
        "PREFIX ex: <http://example.org/>\n"
        "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
        "\n"
        "ex:root\n"
        "    ex:a\n"
        "        [\n"
        '            ex:b "1" ;\n'
        "            ex:c\n"
        "                [\n"
        '                    ex:d "2" ;\n'
        "                ] ;\n"
        "        ] ;\n"
        "    ex:items (\n"
        "        ex:x\n"
        "        ex:y\n"
        "    ) ;\n"
        ".\n"
    )
    assert g.serialize(format="turtle") == expected_turtle

    expected_origturtle = (
        "@prefix ex: <http://example.org/> .\n"
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n"
        "\n"
        'ex:root ex:a [ ex:b "1" ;\n'
        '            ex:c [ ex:d "2" ] ] ;\n'
        "    ex:items ( ex:x ex:y ) .\n"
        "\n"
    )
    assert g.serialize(format="origturtle") == expected_origturtle
    assert g.serialize(format="n3") == expected_origturtle


def test_serializer_subclass_predicate_list_override_completion_order() -> None:
    """Subclass overrides calling super().predicate_list() must observe completed writes."""
    g = Graph()
    g.bind("ex", EX)
    b1 = BNode()
    b2 = BNode()
    g.add((EX.root, EX.p, b1))
    g.add((b1, EX.q, Literal("value")))
    g.add((b1, EX.nested, b2))
    g.add((b2, EX.r, Literal("leaf")))

    annotated = URIRef("urn:annotated")

    class AnnotatedTurtleSerializer(TurtleSerializer):
        def predicate_list(self, subject: Any, newline: bool = False) -> None:
            super().predicate_list(subject, newline=newline)
            self.write("\n" + self.indent(1) + "<urn:annotated> true ;")

    class AnnotatedOrigTurtleSerializer(OrigTurtleSerializer):
        def predicate_list(self, subject: Node, newline: bool = False) -> None:
            super().predicate_list(subject, newline=newline)
            self.write(" ; <urn:annotated> true")

    for serializer_cls in (AnnotatedTurtleSerializer, AnnotatedOrigTurtleSerializer):
        buf = BytesIO()
        serializer_cls(g).serialize(buf)
        parsed = Graph().parse(data=buf.getvalue(), format="turtle")
        assert (EX.root, annotated, Literal(True)) in parsed
        inline_b1 = parsed.value(EX.root, EX.p)
        assert isinstance(inline_b1, BNode)
        assert parsed.value(inline_b1, EX.q) == Literal("value")
        assert parsed.value(inline_b1, annotated) == Literal(True)
        inline_b2 = parsed.value(inline_b1, EX.nested)
        assert isinstance(inline_b2, BNode)
        assert parsed.value(inline_b2, EX.r) == Literal("leaf")
        assert parsed.value(inline_b2, annotated) == Literal(True)


def test_sink_parser_subclass_node_override() -> None:
    """SinkParser subclasses overriding node() must still be invoked inside nested frames."""

    class CustomNodeSinkParser(SinkParser):
        def node(
            self,
            argstr: str,
            i: int,
            res: MutableSequence[Any],
            subjectAlready: Node | None = None,  # noqa: N803
        ) -> int:
            j = self.skipSpace(argstr, i)
            if j >= 0 and argstr[j : j + 3] == "@me":
                res.append(self._store.newSymbol("http://example.org/me"))
                return j + 3
            return super().node(argstr, i, res, subjectAlready=subjectAlready)

    g = Graph()
    parser = CustomNodeSinkParser(RDFSink(g), turtle=True)
    parser.loadBuf(
        "<urn:s> <urn:p> @me .\n"
        "<urn:s> <urn:nested> [ <urn:q> @me ; <urn:items> ( @me ) ] .\n"
    )

    me = URIRef("http://example.org/me")
    assert (URIRef("urn:s"), URIRef("urn:p"), me) in g
    b = g.value(URIRef("urn:s"), URIRef("urn:nested"))
    assert isinstance(b, BNode)
    assert g.value(b, URIRef("urn:q")) == me
    cell = g.value(b, URIRef("urn:items"))
    assert isinstance(cell, BNode)
    assert g.value(cell, RDF.first) == me
    assert g.value(cell, RDF.rest) == RDF.nil
