"""Process RDF statements as they are parsed, without building a graph.

The sink uses the existing parser and store interfaces. N-Triples, N-Quads,
RDF/XML and length-delimited Jelly read their inputs incrementally. A
non-delimited Jelly document is read in full as a single frame.
"""

from __future__ import annotations

import pathlib
from collections.abc import Callable
from io import BufferedIOBase, BytesIO
from itertools import chain
from typing import IO, Any, BinaryIO, TextIO, cast

from rdflib import plugin
from rdflib.graph import (
    DATASET_DEFAULT_GRAPH_ID,
    Dataset,
    Graph,
    _ContextType,
    _TripleType,
)
from rdflib.parser import InputSource, Parser, create_input_source
from rdflib.plugins.stores.memory import Memory
from rdflib.term import Identifier

__all__ = ["Sink"]

_StatementHandler = Callable[[_TripleType, Identifier | None], None]

_STREAMING_FORMATS = frozenset(
    {
        "nt",
        "nt11",
        "ntriples",
        "application/n-triples",
        "nquads",
        "application/n-quads",
        "xml",
        "application/rdf+xml",
        "jelly",
        "application/x-jelly-rdf",
    }
)


class _BorrowedStream:
    """Let parsers close their view of a stream without closing the owner."""

    def __init__(self, stream: object):
        self._stream = stream

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def close(self) -> None:
        pass


def _parser_source(source: InputSource) -> InputSource:
    result = InputSource(source.getSystemId())
    result.setPublicId(source.getPublicId())
    result.setEncoding(source.getEncoding())
    binary = source.getByteStream()
    text = source.getCharacterStream()
    if binary is not None:
        result.setByteStream(cast(BinaryIO, _BorrowedStream(binary)))
    if text is not None:
        result.setCharacterStream(cast(TextIO, _BorrowedStream(text)))
    return result


def _parse_jelly(
    source: InputSource, handler: _StatementHandler, *, validate_iris: bool = False
) -> None:
    from pyjelly.errors import JellyConformanceError
    from pyjelly.integrations.rdflib.parse import parse_jelly_flat
    from pyjelly.integrations.rdflib.statements import Quad, Triple
    from pyjelly.parse.decode import options_from_frame
    from pyjelly.parse.ioutils import detect_delimited, frame_iterator

    inp = cast(BinaryIO | None, source.getByteStream())
    if inp is None:
        raise TypeError("expected a binary Jelly stream")
    # pyjelly buffers raw non-seekable streams. Protect their ownership while
    # letting it recognize streams that are already buffered (e.g. sockets).
    if not isinstance(inp, BufferedIOBase) and not inp.seekable():
        inp = cast(BinaryIO, _BorrowedStream(inp))
    stream, delimited = detect_delimited(inp)
    if delimited:
        frames = frame_iterator(stream)
        # Metadata-only frames can precede the options and contain no statements.
        for first in frames:
            if first.rows:
                break
            if first.HasField("columns"):
                raise JellyConformanceError(
                    "the stream has statements before the stream options"
                )
        else:
            return
        options = options_from_frame(first, delimited=True)
        items = parse_jelly_flat(
            stream, chain((first,), frames), options, validate_iris=validate_iris
        )
    else:
        # The replay stream for a non-seekable source supports only read().
        items = parse_jelly_flat(BytesIO(stream.read()), validate_iris=validate_iris)
    for item in items:
        if isinstance(item, Triple):
            handler(item, None)
        elif isinstance(item, Quad):
            name = (
                None if item.g == DATASET_DEFAULT_GRAPH_ID else cast(Identifier, item.g)
            )
            handler((item.s, item.p, item.o), name)


class _SinkStore(Memory):
    """Keep namespace bindings, but forward statements instead of indexing them."""

    formula_aware = False

    def __init__(self, handler: _StatementHandler):
        super().__init__()
        self._handler = handler

    def add(
        self, triple: _TripleType, context: _ContextType, quoted: bool = False
    ) -> None:
        if quoted:
            raise ValueError("Streaming sinks do not support quoted formulae")
        identifier = context.identifier
        self._handler(
            triple, None if identifier == DATASET_DEFAULT_GRAPH_ID else identifier
        )

    def add_graph(self, graph: Graph) -> None:
        # Parsers may create a Graph per named graph. Do not retain those either.
        pass


class Sink:
    """Deliver parsed triples and graph names to a synchronous callback.

    The callback receives ``(triple, graph_name)`` for every parsed statement.
    ``graph_name`` is ``None`` for the default graph. Duplicate statements are
    delivered repeatedly, in parser emission order. No triples are retained.

    Example:
        ```python
        >>> from rdflib.sink import Sink
        >>> statements = []
        >>> sink = Sink(lambda triple, graph: statements.append((triple, graph)))
        >>> _ = sink.parse(data='<urn:s> <urn:p> "value" .', format="nt")
        >>> str(statements[0][0][2]), statements[0][1]
        ('value', None)

        ```
    """

    def __init__(self, handler: _StatementHandler):
        self._handler = handler

    def triple(self, triple: _TripleType, context: Identifier | None = None) -> None:
        """Handle one statement. Callback exceptions stop parsing immediately."""
        self._handler(triple, context)

    def parse(
        self,
        source: IO[bytes]
        | TextIO
        | InputSource
        | str
        | bytes
        | pathlib.PurePath
        | None = None,
        *,
        format: str,
        publicID: str | None = None,  # noqa: N803
        location: str | None = None,
        file: BinaryIO | TextIO | None = None,
        data: str | bytes | None = None,
        **args: Any,
    ) -> Sink:
        """Parse N-Triples, N-Quads, RDF/XML, or Jelly and return this sink.

        Source arguments have the same meaning as in :meth:`Graph.parse`.
        An explicit supported format is required. Use a file or stream, rather
        than ``data``, for incremental input. Jelly delivers statements as each
        frame arrives. A non-delimited document is read in full as one frame.
        Borrowed streams remain open. Sources opened by this method are closed
        on success or failure, as are InputSources with ``auto_close=True``.

        Memory usage includes parser buffers, namespace bindings and blank-node
        label mappings; it is not independent of the number of distinct labels.
        Statements already delivered are not rolled back after a parse error.

        Parsing may access files or URLs. The security considerations for
        :meth:`Graph.parse` apply equally here.
        """
        if format not in _STREAMING_FORMATS:
            raise ValueError(
                f"Format {format!r} is not supported for streaming; "
                "use N-Triples, N-Quads, RDF/XML, or Jelly"
            )
        input_source = create_input_source(
            source=source,
            publicID=publicID,
            format=format,
            location=location,
            file=file,
            data=data,
        )
        try:
            if format in ("jelly", "application/x-jelly-rdf"):
                parser = plugin.get(format, Parser)
                if (
                    parser.__module__ == "pyjelly.integrations.rdflib.parse"
                    and parser.__name__ == "RDFLibJellyParser"
                ):
                    _parse_jelly(input_source, self.triple, **args)
                    return self
            graph = Dataset(store=_SinkStore(self.triple))
            graph.parse(source=_parser_source(input_source), format=format, **args)
        finally:
            if input_source.auto_close:
                input_source.close()
        return self
