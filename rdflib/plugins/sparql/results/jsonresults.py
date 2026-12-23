"""A Serializer for SPARQL results in JSON:

http://www.w3.org/TR/rdf-sparql-json-res/

Bits and pieces borrowed from:
http://projects.bigasterisk.com/sparqlhttp/

Authors: Drew Perttula, Gunnar Aastrand Grimnes
"""

from __future__ import annotations

import codecs
import json
from collections.abc import Iterable, Iterator, Mapping, MutableSequence
from json.encoder import encode_basestring
from typing import IO, Any, Optional

from rdflib.query import Result, ResultException, ResultParser, ResultSerializer
from rdflib.term import BNode, Identifier, Literal, URIRef, Variable

try:
    import orjson

    _HAS_ORJSON = True
except ImportError:
    orjson = None  # type: ignore[assignment, unused-ignore]
    _HAS_ORJSON = False


class JSONResultParser(ResultParser):
    """Parses SPARQL JSON results into a Result object."""

    # type error: Signature of "parse" incompatible with supertype "ResultParser"
    def parse(self, source: IO, content_type: str | None = None) -> Result:  # type: ignore[override]
        inp = source.read()
        if _HAS_ORJSON:
            try:
                loaded = orjson.loads(inp)
            except Exception as e:
                raise ResultException(f"Failed to parse result: {e}")
        else:
            if isinstance(inp, bytes):
                inp = inp.decode("utf-8")
            loaded = json.loads(inp)
        return JSONResult(loaded)


class JSONResultSerializer(ResultSerializer):
    """Serializes SPARQL results to JSON format."""

    def __init__(self, result: Result):
        ResultSerializer.__init__(self, result)

    def _iter_json_str_chunks(
        self,
        bindings: Iterable[Mapping[Variable, Identifier]],
        chunk_size: int = 65536,
    ) -> Iterator[str]:
        if self.result.type == "ASK":
            val = "true" if self.result.askAnswer else "false"
            yield f'{{"head":{{}},"boolean":{val}}}'
            return

        enc = encode_basestring
        vars_list = self.result.vars or []
        header = (
            '{"head":{"vars":['
            + ",".join(enc(str(v)) for v in vars_list)
            + ']},"results":{"bindings":['
        )
        parts = [header]
        buf_len = len(header)
        key_cache: dict[Any, str] = {}
        first_row = True
        uri_cls = URIRef
        lit_cls = Literal
        bnode_cls = BNode

        try:
            for b in bindings:
                if first_row:
                    first_row = False
                    parts.append("{")
                    buf_len += 1
                else:
                    parts.append(",{")
                    buf_len += 2
                first_col = True
                for var, raw_term in b.items():
                    term: Identifier | None = raw_term
                    if term is None:
                        continue
                    k = key_cache.get(var)
                    if k is None:
                        k = enc(str(var)) + ":"
                        key_cache[var] = k
                    if first_col:
                        first_col = False
                    else:
                        parts.append(",")
                        buf_len += 1
                    tt = type(term)
                    if tt is uri_cls:
                        tok = k + '{"type":"uri","value":' + enc(term) + "}"
                    elif tt is lit_cls:
                        lit: Literal = term  # type: ignore[assignment]
                        lang = lit.language
                        if lang is not None:
                            tok = (
                                k
                                + '{"type":"literal","value":'
                                + enc(lit)
                                + ',"xml:lang":'
                                + enc(lang)
                                + "}"
                            )
                        elif lit._written_datatype:
                            tok = (
                                k
                                + '{"type":"literal","value":'
                                + enc(lit)
                                + ',"datatype":'
                                + enc(str(lit._written_datatype))
                                + "}"
                            )
                        else:
                            tok = k + '{"type":"literal","value":' + enc(lit) + "}"
                    elif tt is bnode_cls:
                        tok = k + '{"type":"bnode","value":' + enc(term) + "}"
                    elif isinstance(term, uri_cls):
                        tok = k + '{"type":"uri","value":' + enc(str(term)) + "}"
                    elif isinstance(term, lit_cls):
                        if term.language is not None:
                            tok = (
                                k
                                + '{"type":"literal","value":'
                                + enc(str(term))
                                + ',"xml:lang":'
                                + enc(term.language)
                                + "}"
                            )
                        elif term._written_datatype:
                            tok = (
                                k
                                + '{"type":"literal","value":'
                                + enc(str(term))
                                + ',"datatype":'
                                + enc(str(term._written_datatype))
                                + "}"
                            )
                        else:
                            tok = (
                                k + '{"type":"literal","value":' + enc(str(term)) + "}"
                            )
                    elif isinstance(term, bnode_cls):
                        tok = k + '{"type":"bnode","value":' + enc(str(term)) + "}"
                    else:
                        raise ResultException(
                            "Unknown term type: %s (%s)" % (term, type(term))
                        )
                    parts.append(tok)
                    buf_len += len(tok)
                parts.append("}")
                buf_len += 1
                if buf_len >= chunk_size:
                    yield "".join(parts)
                    parts.clear()
                    buf_len = 0
        finally:
            close = getattr(bindings, "close", None)
            if close is not None:
                close()

        parts.append("]}}")
        yield "".join(parts)

    def _iter_json_chunks(
        self,
        bindings: Iterable[Mapping[Variable, Identifier]],
        encoding: str = "utf-8",
        chunk_size: int = 65536,
    ) -> Iterator[bytes]:
        encoder = codecs.getincrementalencoder(encoding)()
        str_chunks = self._iter_json_str_chunks(bindings, chunk_size=chunk_size)
        try:
            for text in str_chunks:
                encoded = encoder.encode(text)
                if encoded:
                    yield encoded
            tail = encoder.encode("", final=True)
            if tail:
                yield tail
        finally:
            close = getattr(str_chunks, "close", None)
            if close is not None:
                close()

    def iter_chunks(
        self, encoding: str = "utf-8", chunk_size: int = 65536, **kwargs: Any
    ) -> Iterator[bytes]:
        """Yield SPARQL JSON result bytes in chunks without retaining rows."""
        bindings: Iterable[Mapping[Variable, Identifier]] = (
            () if self.result.type == "ASK" else self.result.iter_bindings()
        )
        yield from self._iter_json_chunks(
            bindings, encoding=encoding, chunk_size=chunk_size
        )

    # type error: Signature of "serialize" incompatible with supertype "ResultSerializer"
    def serialize(self, stream: IO, encoding: str = None) -> None:  # type: ignore[override]
        bindings: Iterable[Mapping[Variable, Identifier]] = (
            () if self.result.type == "ASK" else self.result.bindings
        )
        if encoding is None:
            for text in self._iter_json_str_chunks(bindings):
                stream.write(text)
            return

        encoder = codecs.getincrementalencoder(encoding)()
        text_mode = False
        for text in self._iter_json_str_chunks(bindings):
            if text_mode:
                stream.write(text)
            else:
                try:
                    encoded = encoder.encode(text)
                    if encoded:
                        stream.write(encoded)
                except (TypeError, ValueError):
                    text_mode = True
                    stream.write(text)
        if not text_mode:
            tail = encoder.encode("", final=True)
            if tail:
                stream.write(tail)

    def _bindingToJSON(self, b: Mapping[Variable, Identifier]) -> dict[Variable, Any]:
        res = {}
        for var in b:
            j = termToJSON(self, b[var])
            if j is not None:
                res[var] = j
        return res


class JSONResult(Result):
    def __init__(self, json: dict[str, Any]):
        self.json = json
        if "boolean" in json:
            type_ = "ASK"
        elif "results" in json:
            type_ = "SELECT"
        else:
            raise ResultException("No boolean or results in json!")

        Result.__init__(self, type_)

        if type_ == "ASK":
            self.askAnswer = bool(json["boolean"])
        else:
            self.bindings = self._get_bindings()
            self.vars = [Variable(x) for x in json["head"]["vars"]]

    def _get_bindings(self) -> MutableSequence[Mapping[Variable, Identifier]]:
        ret: MutableSequence[Mapping[Variable, Identifier]] = []
        for row in self.json["results"]["bindings"]:
            outRow: dict[Variable, Identifier] = {}
            for k, v in row.items():
                outRow[Variable(k)] = parseJsonTerm(v)
            ret.append(outRow)
        return ret


def parseJsonTerm(d: dict[str, str]) -> Identifier:
    """rdflib object (Literal, URIRef, BNode) for the given json-format dict.

    input is like:

    ```json
    { 'type': 'uri', 'value': 'http://famegame.com/2006/01/username' }
    { 'type': 'literal', 'value': 'drewp' }
    ```
    """

    t = d["type"]
    if t == "uri":
        return URIRef(d["value"])
    elif t == "literal":
        return Literal(d["value"], datatype=d.get("datatype"), lang=d.get("xml:lang"))
    elif t == "typed-literal":
        return Literal(d["value"], datatype=URIRef(d["datatype"]))
    elif t == "bnode":
        return BNode(d["value"])
    else:
        raise NotImplementedError("json term type %r" % t)


def termToJSON(
    self: JSONResultSerializer, term: Optional[Identifier]
) -> dict[str, str] | None:
    if isinstance(term, URIRef):
        return {"type": "uri", "value": str(term)}
    elif isinstance(term, Literal):
        r = {"type": "literal", "value": str(term)}

        if term.language is not None:
            r["xml:lang"] = term.language
        elif term._written_datatype:
            r["datatype"] = str(term._written_datatype)
        return r

    elif isinstance(term, BNode):
        return {"type": "bnode", "value": str(term)}
    elif term is None:
        return None
    else:
        raise ResultException("Unknown term type: %s (%s)" % (term, type(term)))
