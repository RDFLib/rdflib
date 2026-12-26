from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import patch

import pytest

from rdflib import BNode, Graph, Literal, URIRef, Variable
from rdflib.namespace import XSD
from rdflib.plugins.sparql.results import jsonresults
from rdflib.query import Result, ResultException, ResultRow


def _sample_graph(count: int = 200) -> Graph:
    g = Graph()
    for i in range(count):
        s = URIRef(f"http://example.org/item/{i:04d}")
        g.add((s, URIRef("http://example.org/label"), Literal(f'Item "{i}" \\ café', lang="en")))
        g.add((s, URIRef("http://example.org/num"), Literal(i, datatype=XSD.integer)))
        g.add((s, URIRef("http://example.org/plain"), Literal(f"plain-{i}")))
        g.add((s, URIRef("http://example.org/bn"), BNode(f"b{i}")))
    return g


def test_iter_bindings_does_not_retain_rows_and_closes_generator() -> None:
    closed = False

    def gen():
        nonlocal closed
        try:
            for i in range(100):
                yield {Variable("x"): Literal(i)}
        finally:
            closed = True

    res = Result("SELECT")
    res.vars = [Variable("x")]
    res.bindings = gen()

    it = res.iter_bindings()
    first = next(it)
    assert first == {Variable("x"): Literal(0)}
    assert res._bindings == []
    it.close()  # type: ignore[attr-defined]
    assert closed is True
    assert res._genbindings is None


@pytest.mark.parametrize("fmt", ["json", "xml", "csv", "tsv"])
def test_iter_serialize_streams_chunks_and_matches_serialize(fmt: str) -> None:
    g = _sample_graph(250)
    query = """
    SELECT ?s ?label ?num ?plain ?bn WHERE {
        ?s <http://example.org/label> ?label ;
           <http://example.org/num> ?num ;
           <http://example.org/plain> ?plain ;
           <http://example.org/bn> ?bn .
    } ORDER BY ?s
    """

    res_stream = g.query(query)
    chunks = list(res_stream.iter_serialize(format=fmt, chunk_size=2048))
    assert len(chunks) > 3
    assert all(isinstance(c, bytes) for c in chunks)
    # One-pass streaming must not accumulate rows in _bindings.
    assert res_stream._bindings == []

    streamed_bytes = b"".join(chunks)
    res_eager = g.query(query)
    eager_bytes = res_eager.serialize(format=fmt)
    assert eager_bytes is not None

    parsed_stream = Result.parse(BytesIO(streamed_bytes), format=fmt)
    parsed_eager = Result.parse(BytesIO(eager_bytes), format=fmt)
    assert parsed_stream == parsed_eager
    assert len(parsed_stream) == 250


def test_iter_serialize_closes_generator_on_early_stop() -> None:
    closed = False

    def gen():
        nonlocal closed
        try:
            for i in range(1000):
                yield {Variable("x"): Literal(f"row-{i:04d}-padding-text")}
        finally:
            closed = True

    res = Result("SELECT")
    res.vars = [Variable("x")]
    res.bindings = gen()

    stream = res.iter_serialize(format="json", chunk_size=256)
    first_chunk = next(stream)
    assert first_chunk.startswith(b'{"head":')
    stream.close()  # type: ignore[attr-defined]
    assert closed is True
    assert res._bindings == []


@pytest.mark.parametrize("answer", [True, False])
@pytest.mark.parametrize("fmt", ["json", "xml"])
def test_iter_serialize_ask(answer: bool, fmt: str) -> None:
    res = Result("ASK")
    res.askAnswer = answer
    data = b"".join(res.iter_serialize(format=fmt))
    parsed = Result.parse(BytesIO(data), format=fmt)
    assert parsed.type == "ASK"
    assert parsed.askAnswer is answer


def test_iter_serialize_json_edge_cases() -> None:
    res = Result("SELECT")
    v_a, v_b, v_c = Variable("a"), Variable("b"), Variable("c")
    res.vars = [v_a, v_b, v_c]
    res.bindings = [
        {},
        {v_a: URIRef("http://example.org/x"), v_b: None, v_c: Literal("hello")},  # type: ignore[dict-item]
        {v_a: Literal("hola", lang="es"), v_b: Literal("42", datatype=XSD.integer), v_c: BNode("n1")},
        {v_a: Literal("plain-xsd-str", datatype=XSD.string)},
    ]

    data = b"".join(res.iter_serialize(format="json", chunk_size=32))
    parsed_json = json.loads(data)
    assert parsed_json["head"]["vars"] == ["a", "b", "c"]
    bindings = parsed_json["results"]["bindings"]
    assert bindings[0] == {}
    assert bindings[1] == {
        "a": {"type": "uri", "value": "http://example.org/x"},
        "c": {"type": "literal", "value": "hello"},
    }
    assert bindings[2] == {
        "a": {"type": "literal", "value": "hola", "xml:lang": "es"},
        "b": {"type": "literal", "value": "42", "datatype": str(XSD.integer)},
        "c": {"type": "bnode", "value": "n1"},
    }
    # xsd:string is written without explicit datatype, matching termToJSON.
    assert bindings[3] == {"a": {"type": "literal", "value": "plain-xsd-str"}}


def test_iter_serialize_construct_and_reusable_serialize() -> None:
    g = _sample_graph(5)
    res_construct = g.query("CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }")
    nt_bytes = b"".join(res_construct.iter_serialize(format="nt"))
    assert len(nt_bytes.strip().splitlines()) == len(g)

    # Calling .serialize() twice on the same Result stays backwards compatible.
    res_sel = g.query("SELECT ?s WHERE { ?s <http://example.org/plain> ?o }")
    out1 = res_sel.serialize(format="json")
    out2 = res_sel.serialize(format="xml")
    assert out1 is not None and out2 is not None
    assert len(Result.parse(BytesIO(out1), format="json")) == 5
    assert len(Result.parse(BytesIO(out2), format="xml")) == 5


def test_json_binding_to_json_calls_term_to_json_once() -> None:
    res = Result("SELECT")
    res.vars = [Variable("s")]
    ser = jsonresults.JSONResultSerializer(res)
    with patch.object(jsonresults, "termToJSON", wraps=jsonresults.termToJSON) as spy:
        out = ser._bindingToJSON({Variable("s"): URIRef("http://example.org/a")})
    assert out == {Variable("s"): {"type": "uri", "value": "http://example.org/a"}}
    assert spy.call_count == 1


def test_iter_serialize_json_unknown_term_raises() -> None:
    res = Result("SELECT")
    res.vars = [Variable("x")]
    res.bindings = [{Variable("x"): object()}]  # type: ignore[dict-item]
    with pytest.raises(ResultException):
        list(res.iter_serialize(format="json"))


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig"])
def test_json_multi_chunk_bom_encoding(encoding: str) -> None:
    g = _sample_graph(250)
    query = "SELECT ?s ?label WHERE { ?s <http://example.org/label> ?label } ORDER BY ?s"

    res_stream = g.query(query)
    chunks = list(res_stream.iter_serialize(format="json", encoding=encoding, chunk_size=1024))
    assert len(chunks) > 5
    joined = b"".join(chunks)
    decoded = joined.decode(encoding)
    assert "\ufeff" not in decoded
    parsed = json.loads(decoded)
    assert len(parsed["results"]["bindings"]) == 250

    # Also verify serialize() with >64 KiB payload under a BOM encoding.
    res_big = Result("SELECT")
    v = Variable("x")
    res_big.vars = [v]
    res_big.bindings = [{v: Literal(f"row-{i:05d}-" + "a" * 80)} for i in range(1000)]
    raw = res_big.serialize(format="json", encoding=encoding)
    assert raw is not None
    decoded_big = raw.decode(encoding)
    assert "\ufeff" not in decoded_big
    assert len(json.loads(decoded_big)["results"]["bindings"]) == 1000


def test_iter_bindings_closes_generator_after_peek() -> None:
    closed_iter: list[bool] = []

    def gen1():
        try:
            for i in range(10):
                yield {Variable("x"): Literal(f"row-{i}")}
        finally:
            closed_iter.append(True)

    res1 = Result("SELECT")
    res1.vars = [Variable("x")]
    res1.bindings = gen1()
    peeked = next(iter(res1))
    assert isinstance(peeked, ResultRow)
    assert peeked[0] == Literal("row-0")
    assert len(res1._bindings) == 1
    assert res1._genbindings is not None

    it = res1.iter_bindings()
    assert next(it) == {Variable("x"): Literal("row-0")}
    it.close()  # type: ignore[attr-defined]
    assert closed_iter == [True]
    assert getattr(res1, "_genbindings") is None


def test_iter_serialize_closes_generator_after_peek() -> None:
    closed_ser: list[bool] = []

    def gen2():
        try:
            for i in range(50):
                yield {Variable("x"): Literal(f"row-{i:03d}-" + "x" * 100)}
        finally:
            closed_ser.append(True)

    res2 = Result("SELECT")
    res2.vars = [Variable("x")]
    res2.bindings = gen2()
    row_it = iter(res2)
    next(row_it)
    next(row_it)
    assert len(res2._bindings) == 2
    assert res2._genbindings is not None

    stream = res2.iter_serialize(format="json", chunk_size=64)
    first_chunk = next(stream)
    assert b"row-000" in first_chunk
    stream.close()  # type: ignore[attr-defined]
    assert closed_ser == [True]
    assert getattr(res2, "_genbindings") is None
