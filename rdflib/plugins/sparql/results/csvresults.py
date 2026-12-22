"""
This module implements a parser and serializer for the CSV SPARQL result
formats

http://www.w3.org/TR/sparql11-results-csv-tsv/
"""

from __future__ import annotations

import codecs
import csv
from collections.abc import Iterator
from io import BufferedIOBase, BytesIO, TextIOBase
from typing import IO, Any, Union, cast

from rdflib.plugins.sparql.processor import SPARQLResult
from rdflib.query import Result, ResultParser, ResultSerializer
from rdflib.term import BNode, Identifier, Literal, URIRef, Variable


class CSVResultParser(ResultParser):
    """Parses SPARQL CSV results into a Result object."""

    def __init__(self):
        self.delim = ","

    # type error: Signature of "parse" incompatible with supertype "ResultParser"
    def parse(self, source: IO, content_type: str | None = None) -> Result:  # type: ignore[override]
        r = Result("SELECT")

        # type error: Incompatible types in assignment (expression has type "StreamReader", variable has type "IO[Any]")
        if isinstance(source.read(0), bytes):
            # if reading from source returns bytes do utf-8 decoding
            # type error: Incompatible types in assignment (expression has type "StreamReader", variable has type "IO[Any]")
            source = codecs.getreader("utf-8")(source)  # type: ignore[assignment]

        reader = csv.reader(source, delimiter=self.delim)
        r.vars = [Variable(x) for x in next(reader)]
        r.bindings = []

        for row in reader:
            r.bindings.append(self.parseRow(row, r.vars))

        return r

    def parseRow(
        self, row: list[str], v: list[Variable]
    ) -> dict[Variable, Union[BNode, URIRef, Literal]]:
        return dict(
            (var, val)
            for var, val in zip(v, [self.convertTerm(t) for t in row])
            if val is not None
        )

    def convertTerm(self, t: str) -> BNode | URIRef | Literal | None:
        if t == "":
            return None
        if t.startswith("_:"):
            return BNode(t)  # or generate new IDs?
        if t.startswith("http://") or t.startswith("https://"):  # TODO: more?
            return URIRef(t)
        return Literal(t)


class CSVResultSerializer(ResultSerializer):
    """Serializes SPARQL results into CSV format."""

    def __init__(self, result: SPARQLResult):
        ResultSerializer.__init__(self, result)

        self.delim = ","
        if result.type != "SELECT":
            raise Exception("CSVSerializer can only serialize select query results")

    def serialize(self, stream: IO, encoding: str = "utf-8", **kwargs) -> None:
        # the serialiser writes bytes in the given encoding
        # in py3 csv.writer is unicode aware and writes STRINGS,
        # so we encode afterward

        import codecs

        # TODO: Find a better solution for all this casting
        writable_stream = cast(Union[TextIOBase, BufferedIOBase], stream)
        if isinstance(writable_stream, TextIOBase):
            string_stream: TextIOBase = writable_stream
        else:
            byte_stream = cast(BufferedIOBase, writable_stream)
            string_stream = cast(TextIOBase, codecs.getwriter(encoding)(byte_stream))

        out = csv.writer(string_stream, delimiter=self.delim)

        vs = [self.serializeTerm(v, encoding) for v in self.result.vars]  # type: ignore[union-attr]
        out.writerow(vs)
        for row in self.result.bindings:
            out.writerow(
                [self.serializeTerm(row.get(v), encoding) for v in self.result.vars]  # type: ignore[union-attr]
            )

    def iter_chunks(
        self, encoding: str = "utf-8", chunk_size: int = 65536, **kwargs: Any
    ) -> Iterator[bytes]:
        buf = BytesIO()
        string_stream = cast(TextIOBase, codecs.getwriter(encoding)(buf))
        out = csv.writer(string_stream, delimiter=self.delim)
        vars_list = self.result.vars or []
        out.writerow([self.serializeTerm(v, encoding) for v in vars_list])
        bindings_iter = self.result.iter_bindings()
        try:
            for row in bindings_iter:
                out.writerow(
                    [self.serializeTerm(row.get(v), encoding) for v in vars_list]
                )
                if buf.tell() >= chunk_size:
                    yield buf.getvalue()
                    buf.seek(0)
                    buf.truncate(0)
        finally:
            close = getattr(bindings_iter, "close", None)
            if close is not None:
                close()
        tail = buf.getvalue()
        if tail:
            yield tail

    def serializeTerm(
        self, term: Identifier | None, encoding: str
    ) -> Union[str, Identifier]:
        if term is None:
            return ""
        elif isinstance(term, BNode):
            return f"_:{term}"
        else:
            return term
