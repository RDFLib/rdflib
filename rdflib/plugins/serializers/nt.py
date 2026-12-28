from __future__ import annotations

import codecs
import re
import warnings
from json.encoder import encode_basestring
from typing import IO, TYPE_CHECKING, Any

from rdflib.compare import to_canonical_graph
from rdflib.graph import Graph
from rdflib.serializer import Serializer
from rdflib.term import Literal, Node, URIRef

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
        isomorphic graphs serialize to identical bytes. This is the `canon`
        parameter of the longturtle serializer, with the same canonicalization
        (RGDA1, `rdflib.compare.to_canonical_graph`) and the same cost. It is
        not RDFC-1.0, and the blank node labels it produces may change between
        rdflib versions. Its time grows faster than linearly with the number of
        blank nodes, and the statements are held in memory to be sorted, so it
        is off by default and ordinary serialization still streams statement
        by statement.

        A `Dataset` or `ConjunctiveGraph` is written as the statements of all
        of its graphs, with or without `canon`: N-Triples has no graph names.

        Raises:
            ValueError: If a subject, predicate, object, or literal datatype is
                a relative IRI.
        """
        if base is not None:
            warnings.warn("NTSerializer does not support base.")
        if encoding is not None and encoding.lower() != self.encoding.lower():
            warnings.warn(
                "NTSerializer always uses UTF-8 encoding. "
                f"Given encoding was: {encoding}"
            )

        if kwargs.get("canon", False):
            # The statements the default path below writes. A Dataset iterates
            # quads, which the canonicalizer does not accept.
            triples = Graph()
            triples += (statement[:3] for statement in self.store)
            # Sort the rendered rows rather than the triples: two distinct
            # terms can have the same str(), which would leave their relative
            # order down to the store's iteration order, whereas identical
            # rows mean identical statements.
            # The registered "_rdflib_nt_escape" handler renders surrogates
            # (unencodable in UTF-8) as \uXXXX escapes instead of raising.
            rows = (
                _nt_row(t).encode("utf-8", "_rdflib_nt_escape")
                for t in to_canonical_graph(triples)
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


# RFC 3986, section 3.1. N-Triples and N-Quads do not permit relative IRIs.
_ABSOLUTE_IRI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")

# Check a complete rendered row in one regular expression match. Rows that do
# not match are inspected term by term to identify a relative IRI.
_NT_IRI = r"<[A-Za-z][A-Za-z0-9+.-]*+:[^>]*+>"
_NT_NODE = r"(?:" + _NT_IRI + r"|_[^ ]*+|\?[^ ]*+)"
_NT_LITERAL = r'"[^"\\]*+(?:\\.[^"\\]*+)*+"(?:\^\^' + _NT_IRI + r"|@[^ ]++)?"
_VALID_NT_ROW = re.compile(
    rf"{_NT_NODE} {_NT_NODE} (?>{_NT_NODE}|{_NT_LITERAL}) "
    rf"(?>{_NT_NODE} )?\.\n"
)


def _check_absolute_iri(term: Node) -> None:
    if isinstance(term, URIRef) and _ABSOLUTE_IRI.match(term) is None:
        raise ValueError(
            f'Cannot serialize relative IRI "{term}" as N-Triples or N-Quads. '
            "Use an absolute IRI, or serialize as Turtle or TriG."
        )


def _check_absolute_iris(
    row: str, triple: _TripleType, context: Node | None = None
) -> str:
    if _VALID_NT_ROW.fullmatch(row) is None:
        _check_absolute_iri(triple[0])
        _check_absolute_iri(triple[1])
        obj = triple[2]
        if isinstance(obj, Literal):
            datatype = obj._written_datatype
            if datatype:
                _check_absolute_iri(datatype)
        else:
            _check_absolute_iri(obj)
        if context is not None:
            _check_absolute_iri(context)
    return row


def _nt_row(triple: _TripleType) -> str:
    if isinstance(triple[2], Literal):
        row = f"{triple[0].n3()} {triple[1].n3()} {_quoteLiteral(triple[2])} .\n"
    else:
        row = f"{triple[0].n3()} {triple[1].n3()} {triple[2].n3()} .\n"
    return _check_absolute_iris(row, triple)


def _quoteLiteral(l_: Literal) -> str:  # noqa: N802
    """A simpler version of term.Literal.n3()"""

    encoded = _quote_encode(l_)

    if l_.language:
        return "%s@%s" % (encoded, l_.language)
    elif l_._written_datatype:
        return "%s^^<%s>" % (encoded, l_._written_datatype)
    else:
        # An xsd:string literal is written as a simple literal (N-Triples
        # 1.1, section 4, canonical N-Triples).
        return "%s" % encoded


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
