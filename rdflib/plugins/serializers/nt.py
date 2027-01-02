from __future__ import annotations

import codecs
import re
import warnings
from json.encoder import encode_basestring
from typing import IO, TYPE_CHECKING, Any

from rdflib.graph import _DEFAULT_MAX_WORK, ConjunctiveGraph, Graph
from rdflib.serializer import Serializer
from rdflib.term import Literal

if TYPE_CHECKING:
    from rdflib.graph import _TripleType

"""
N-Triples RDF graph serializer for RDFLib.
See <http://www.w3.org/TR/rdf-testcases/#ntriples> for details about the
format.
"""

__all__ = ["NTSerializer"]


class NTSerializer(Serializer):
    """Serializes RDF graphs to NTriples format."""

    def __init__(self, store: Graph):
        Serializer.__init__(self, store)

    def serialize(
        self,
        stream: IO[bytes],
        base: str | None = None,
        encoding: str | None = "utf-8",
        **kwargs: Any,
    ) -> None:
        """Write the graph as N-Triples.

        When the optional parameter `canon` is set to `True`, the graph is
        canonicalized and the statements are written in sorted order, so
        isomorphic graphs serialize to identical bytes. The default is
        RDFC-1.0. The legacy `algorithm="RGDA1"` option is deprecated in
        RDFLib 8 and will be removed in RDFLib 9.
        Canonicalization buffers statements for sorting. Ordinary output
        still streams statement by statement.

        A `Dataset` or `ConjunctiveGraph` is written as the statements of all
        of its graphs, with or without `canon`: N-Triples has no graph names.
        """
        if base is not None:
            warnings.warn("NTSerializer does not support base.")
        if encoding is not None and encoding.lower() != self.encoding.lower():
            warnings.warn(
                "NTSerializer always uses UTF-8 encoding. "
                f"Given encoding was: {encoding}"
            )

        if kwargs.get("canon", False):
            from rdflib.compare import to_canonical_graph

            triples = self.store
            if isinstance(triples, ConjunctiveGraph):
                # Project the union before assigning labels and drop duplicates.
                triples = Graph()
                triples += (statement[:3] for statement in self.store)
            algorithm = kwargs.get("algorithm", "RDFC-1.0")
            if algorithm == "RDFC-1.0":
                stream.write(_canonical_bytes(triples, kwargs))
                return
            # Sort the rendered rows rather than the triples: two distinct
            # terms can have the same str(), which would leave their relative
            # order down to the store's iteration order, whereas identical
            # rows mean identical statements.
            # The registered "_rdflib_nt_escape" handler renders surrogates
            # (unencodable in UTF-8) as \uXXXX escapes instead of raising.
            rows = (
                _nt_row(t).encode("utf-8", "_rdflib_nt_escape")
                for t in to_canonical_graph(triples, algorithm=algorithm)
            )
            for row in sorted(rows):
                stream.write(row)
            return

        for triple in self.store:
            stream.write(_nt_row(triple).encode("utf-8", "_rdflib_nt_escape"))


class NT11Serializer(NTSerializer):
    """Serializes RDF graphs to RDF 1.1 NTriples format.

    Exactly like nt - only utf8 encoded.
    """

    def __init__(self, store: Graph):
        Serializer.__init__(self, store)  # default to utf-8


def _canonical_bytes(graph: Graph, options: dict[str, Any]) -> bytes:
    from rdflib.compare import canonical_nquads

    return canonical_nquads(
        graph,
        hash_algorithm=options.get("hash_algorithm", "sha256"),
        max_work=options.get("max_work", _DEFAULT_MAX_WORK),
    ).encode("utf-8", "_rdflib_nt_escape")


def _nt_row(triple: _TripleType) -> str:
    if isinstance(triple[2], Literal):
        return f"{triple[0].n3()} {triple[1].n3()} {_quoteLiteral(triple[2])} .\n"
    else:
        return f"{triple[0].n3()} {triple[1].n3()} {triple[2].n3()} .\n"


def _quoteLiteral(l_: Literal, *, lowercase_lang: bool = False) -> str:  # noqa: N802
    """A simpler version of term.Literal.n3()"""

    encoded = _quote_encode(l_)

    if lang := l_.language:
        return f"{encoded}@{lang.lower() if lowercase_lang else lang}"
    elif dtype := l_._written_datatype:
        return f"{encoded}^^<{dtype}>"
    else:
        # An xsd:string literal is written as a simple literal (N-Triples
        # 1.1, section 4, canonical N-Triples).
        return encoded


# JSON string quoting matches N-Triples except for controls without short
# escapes. N-Triples uses uppercase hex digits and also escapes DEL.
_NEEDS_UNICODE_ESCAPE = re.compile(r"[\x00-\x07\x0b\x0e-\x1f\x7f]")
_LITERAL_ESCAPES = str.maketrans(
    {
        **{chr(i): f"\\u{i:04X}" for i in (*range(32), 127)},
        "\\": r"\\",
        '"': r"\"",
        "\b": r"\b",
        "\t": r"\t",
        "\n": r"\n",
        "\f": r"\f",
        "\r": r"\r",
    }
)


def _quote_encode(l_: str) -> str:
    s = str(l_)
    if _NEEDS_UNICODE_ESCAPE.search(s):
        return '"' + s.translate(_LITERAL_ESCAPES) + '"'
    return encode_basestring(s)


def _nt_unicode_error_resolver(
    err: UnicodeError,
) -> tuple[str | bytes, int]:
    """
    Do unicode char replaces as defined in https://www.w3.org/TR/2004/REC-rdf-testcases-20040210/#ntrip_strings
    """

    def _replace_single(c):
        c = ord(c)
        fmt = "\\u%04X" if c <= 0xFFFF else "\\U%08X"
        return fmt % c

    # type error: "UnicodeError" has no attribute "object"
    # type error: "UnicodeError" has no attribute "start"
    # type error: "UnicodeError" has no attribute "end"
    string = err.object[err.start : err.end]  # type: ignore[attr-defined]
    # type error: "UnicodeError" has no attribute "end"
    return "".join(_replace_single(c) for c in string), err.end  # type: ignore[attr-defined]


codecs.register_error("_rdflib_nt_escape", _nt_unicode_error_resolver)
