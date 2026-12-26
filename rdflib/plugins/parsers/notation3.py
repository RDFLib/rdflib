"""
notation3.py - Standalone Notation3 Parser
Derived from CWM, the Closed World Machine

Authors of the original suite:

* Dan Connolly <@@>
* Tim Berners-Lee <@@>
* Yosi Scharf <@@>
* Joseph M. Reagle Jr. <reagle@w3.org>
* Rich Salz <rsalz@zolera.com>

http://www.w3.org/2000/10/swap/notation3.py

Copyright 2000-2007, World Wide Web Consortium.
Copyright 2001, MIT.
Copyright 2001, Zolera Systems Inc.

License: W3C Software License
http://www.w3.org/Consortium/Legal/copyright-software

Modified by Sean B. Palmer
Copyright 2007, Sean B. Palmer.

Modified to work with rdflib by Gunnar Aastrand Grimnes
Copyright 2010, Gunnar A. Grimnes

"""

from __future__ import annotations

import codecs
import os
import re
import sys

# importing typing for `typing.List` because `List`` is used for something else
from collections.abc import Callable, MutableSequence
from decimal import Decimal
from re import Match, Pattern
from typing import (
    TYPE_CHECKING,
    Any,
    NoReturn,
    Optional,
    TypeVar,
    Union,
    cast,
)
from uuid import uuid4

from rdflib.compat import long_type
from rdflib.exceptions import ParserError
from rdflib.graph import Dataset, Graph, QuotedGraph
from rdflib.term import (
    _XSD_PFX,
    BNode,
    IdentifiedNode,
    Identifier,
    Literal,
    Node,
    URIRef,
    Variable,
    _unique_id,
)

if TYPE_CHECKING:
    from typing_extensions import Reader

__all__ = [
    "BadSyntax",
    "N3Parser",
    "TurtleParser",
    "splitFragP",
    "join",
    "base",
    "runNamespace",
    "uniqueURI",
    "hexify",
    "Formula",
    "RDFSink",
    "SinkParser",
    "sfloat",
]

from rdflib.parser import Parser

if TYPE_CHECKING:
    from rdflib.parser import InputSource

_AnyT = TypeVar("_AnyT")


def splitFragP(uriref: str, punc: int = 0) -> tuple[str, str]:
    """Split a URI reference before the fragment

    Punctuation is kept. e.g.

    ```python
    >>> splitFragP("abc#def")
    ('abc', '#def')

    >>> splitFragP("abcdef")
    ('abcdef', '')

    ```

    The fragment starts at the first "#" (RFC 3986, section 3.5), so any
    further "#" belongs to it.

    ```python
    >>> splitFragP("abc#def#ghi")
    ('abc', '#def#ghi')

    ```
    """

    i = uriref.find("#")
    if i >= 0:
        return uriref[:i], uriref[i:]
    else:
        return uriref, ""


_StrT = TypeVar("_StrT", bound=str)


def _remove_dot_segments(path: str) -> str:
    """Remove dot segments from an absolute path (RFC 3986, section 5.2.4)."""
    segments: list[str] = []
    for segment in path.split("/"):
        if segment == "..":
            if len(segments) > 1:
                segments.pop()
        elif segment != ".":
            segments.append(segment)
    if path.endswith(("/.", "/..")):
        segments.append("")
    return "/".join(segments)


def join(here: str, there: str) -> str:
    """join an absolute URI and URI reference
    (non-ascii characters are supported/doctested;
    haven't checked the details of the IRI spec though)

    `here` is assumed to be absolute.
    `there` is URI reference.

    ```python
    >>> join('http://example/x/y/z', '../abc')
    'http://example/x/abc'

    ```

    Raise ValueError if there uses relative path
    syntax but here has no hierarchical path.

    ```python
    >>> join('mid:foo@example', '../foo') # doctest: +NORMALIZE_WHITESPACE
    Traceback (most recent call last):
        raise ValueError(here)
    ValueError: Base <mid:foo@example> has no slash
    after colon - with relative '../foo'.

    >>> join('http://example/x/y/z', '')
    'http://example/x/y/z'

    >>> join('mid:foo@example', '#foo')
    'mid:foo@example#foo'

    ```

    The fragment of `here` is not part of the base (RFC 3986, section 5.1).

    ```python
    >>> join('http://example/doc#', '#a')
    'http://example/doc#a'

    ```

    A query-only reference keeps the base path (RFC 3986, section 5.2.2).

    ```python
    >>> join('http://a/b/c/d;p?q', '?y')
    'http://a/b/c/d;p?y'

    ```

    A path reference discards the base query before merging paths.

    ```python
    >>> join('http://a/b?q/x', 'g')
    'http://a/g'

    >>> join('http://a/b/c/d;p?q', 'g/../h')
    'http://a/b/c/h'

    ```

    We grok IRIs

    ```python
    >>> len('Andr\\xe9')
    5

    >>> join('http://example.org/', '#Andr\\xe9')
    'http://example.org/#Andr\\xe9'

    ```
    """

    # RFC 3986, section 5.2.2, never uses the base's fragment.
    here = splitFragP(here)[0]

    colonl = there.find(":")

    # join(base, 'foo:/') -- absolute: a scheme's ":" precedes any "/", "?" or "#".
    if colonl >= 0 and not any(0 <= there.find(c) < colonl for c in "/?#"):
        return there

    bcolonl = here.find(":")
    assert bcolonl >= 0, (
        "Base uri '%s' is not absolute" % here
    )  # else it's not absolute

    # RFC 3986, section 5.2.2: an empty reference path keeps the base path.
    if there.startswith("?"):
        return here.split("?", 1)[0] + there

    path, frag = splitFragP(there)
    if not path:
        return here + frag

    # join('mid:foo@example', '../foo') bzzt
    if here[bcolonl + 1 : bcolonl + 2] != "/":
        raise ValueError(
            "Base <%s> has no slash after colon - with relative '%s'." % (here, there)
        )

    # RFC 3986, section 5.2.2, takes the query from a non-empty-path reference.
    here = here.split("?", 1)[0]

    if here[bcolonl + 1 : bcolonl + 3] == "//":
        bpath = here.find("/", bcolonl + 3)
    else:
        bpath = bcolonl + 1

    # join('http://xyz', 'foo')
    if bpath < 0:
        bpath = len(here)
        here = here + "/"

    path, query_sep, query = path.partition("?")
    suffix = query_sep + query + frag

    # join('http://xyz/', '//abc') => 'http://abc'
    if there[:2] == "//":
        authority_end = path.find("/", 2)
        if authority_end < 0:
            return here[: bcolonl + 1] + there
        return (
            here[: bcolonl + 1]
            + path[:authority_end]
            + _remove_dot_segments(path[authority_end:])
            + suffix
        )

    # join('http://xyz/', '/abc') => 'http://xyz/abc'
    if there[:1] == "/":
        return here[:bpath] + _remove_dot_segments(path) + suffix

    slashr = here.rfind("/")
    path = here[bpath : slashr + 1] + path
    return here[:bpath] + _remove_dot_segments(path) + suffix


def base() -> str:
    """The base URI for this process - the Web equiv of cwd

    Relative or absolute unix-standard filenames parsed relative to
    this yield the URI of the file.
    If we had a reliable way of getting a computer name,
    we should put it in the hostname just to prevent ambiguity
    """
    # return "file://" + hostname + os.getcwd() + "/"
    return "file://" + _fixslash(os.getcwd()) + "/"


def _fixslash(s: str) -> str:
    """Fix windowslike filename to unixlike - (#ifdef WINDOWS)"""
    s = s.replace("\\", "/")
    if s[0] != "/" and s[1] == ":":
        s = s[2:]  # @@@ Hack when drive letter present
    return s


CONTEXT = 0
PRED = 1
SUBJ = 2
OBJ = 3

PARTS = PRED, SUBJ, OBJ
ALL4 = CONTEXT, PRED, SUBJ, OBJ

SYMBOL = 0
FORMULA = 1
LITERAL = 2
LITERAL_DT = 21
LITERAL_LANG = 22
ANONYMOUS = 3
XMLLITERAL = 25

Logic_NS = "http://www.w3.org/2000/10/swap/log#"
NODE_MERGE_URI = Logic_NS + "is"  # Pseudo-property indicating node merging
forSomeSym = Logic_NS + "forSome"
forAllSym = Logic_NS + "forAll"

RDF_type_URI = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDF_NS_URI = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
OWL_NS = "http://www.w3.org/2002/07/owl#"
DAML_sameAs_URI = OWL_NS + "sameAs"
parsesTo_URI = Logic_NS + "parsesTo"
RDF_spec = "http://www.w3.org/TR/REC-rdf-syntax/"

List_NS = RDF_NS_URI  # From 20030808
_Old_Logic_NS = "http://www.w3.org/2000/10/swap/log.n3#"

N3_first = (SYMBOL, List_NS + "first")
N3_rest = (SYMBOL, List_NS + "rest")
N3_li = (SYMBOL, List_NS + "li")
N3_nil = (SYMBOL, List_NS + "nil")
N3_List = (SYMBOL, List_NS + "List")
N3_Empty = (SYMBOL, List_NS + "Empty")


runNamespaceValue: str | None = None


def runNamespace() -> str:
    """Returns a URI suitable as a namespace for run-local objects"""
    # @@@ include hostname (privacy?) (hash it?)
    global runNamespaceValue
    if runNamespaceValue is None:
        runNamespaceValue = join(base(), _unique_id()) + "#"
    return runNamespaceValue


nextu = 0


def uniqueURI() -> str:
    """A unique URI"""
    global nextu
    nextu += 1
    return runNamespace() + "u_" + str(nextu)


tracking = False
chatty_flag = 50

# from why import BecauseOfData, becauseSubexpression


def BecauseOfData(*args: Any, **kargs: Any) -> None:
    # print args, kargs
    pass


def becauseSubexpression(*args: Any, **kargs: Any) -> None:
    # print args, kargs
    pass


N3_forSome_URI = forSomeSym
N3_forAll_URI = forAllSym

# Magic resources we know about

ADDED_HASH = "#"  # Stop where we use this in case we want to remove it!
# This is the hash on namespace URIs

RDF_type = (SYMBOL, RDF_type_URI)
DAML_sameAs = (SYMBOL, DAML_sameAs_URI)

LOG_implies_URI = "http://www.w3.org/2000/10/swap/log#implies"

BOOLEAN_DATATYPE = _XSD_PFX + "boolean"
DECIMAL_DATATYPE = _XSD_PFX + "decimal"
DOUBLE_DATATYPE = _XSD_PFX + "double"
FLOAT_DATATYPE = _XSD_PFX + "float"
INTEGER_DATATYPE = _XSD_PFX + "integer"

option_noregen = 0  # If set, do not regenerate genids on output

# @@ I18n - the notname chars need extending for well known unicode non-text
# characters. The XML spec switched to assuming unknown things were name
# characters.
# _namechars = string.lowercase + string.uppercase + string.digits + '_-'
_notQNameChars = set("\t\r\n !\"#$&'()*,+/;<=>?@[\\]^`{|}~")  # else valid qname :-/
_notKeywordsChars = _notQNameChars | {"."}
_notNameChars = _notQNameChars | {":"}  # Assume anything else valid name :-/
_rdfns = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"

hexChars = set("ABCDEFabcdef0123456789")
escapeChars = set("(_~.-!$&'()*+,;=/?#@%)")  # valid for \ escapes in localnames
numberChars = set("0123456789-")
numberCharsPlus = numberChars | {"+", "."}


def unicodeExpand(m: Match) -> str:
    try:
        return chr(int(m.group(1), 16))
    except Exception:
        raise Exception("Invalid unicode code point: " + m.group(1))


unicodeEscape4 = re.compile(r"\\u([0-9a-fA-F]{4})")
unicodeEscape8 = re.compile(r"\\U([0-9a-fA-F]{8})")


N3CommentCharacter = "#"  # For unix script  # ! compatibility

# Parse string to sink
#
# Regular expressions:
eol = re.compile(r"[ \t]*(#[^\n]*)?\r?\n")  # end  of line, poss. w/comment
eof = re.compile(r"[ \t]*(#[^\n]*)?$")  # end  of file, poss. w/comment
ws = re.compile(r"[ \t]*")  # Whitespace not including NL
signed_integer = re.compile(r"[-+]?[0-9]+")  # integer
integer_syntax = re.compile(r"[-+]?[0-9]+")
decimal_syntax = re.compile(r"[-+]?[0-9]*\.[0-9]+")
exponent_syntax = re.compile(
    r"[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:e|E)[-+]?[0-9]+"
)
digitstring = re.compile(r"[0-9]+")  # Unsigned integer
interesting = re.compile(r"""[\\\r\n\"\']""")
langcode = re.compile(r"[a-zA-Z0-9]+(-[a-zA-Z0-9]+)*")


class sfloat(str):  # noqa: N801
    """don't normalize raw XSD.double string representation"""


# Explicit stack frame kinds for iterative parsing in SinkParser.
_FRAME_STATEMENT = 0
_FRAME_PROPERTY_LIST = 1
_FRAME_OBJECT_LIST = 2
_FRAME_OBJECT = 3
_FRAME_VERB = 4
_FRAME_PATH = 5
_FRAME_NODE_OR_LITERAL = 6
_FRAME_NODE = 7


class _ParseFrame:
    __slots__ = (
        "kind",
        "state",
        "pos",
        "res",
        "subj",
        "aux",
        "aux2",
        "aux3",
    )

    def __init__(
        self,
        kind: int,
        pos: int,
        res: Optional[MutableSequence[Any]] = None,
        subj: Any = None,
    ) -> None:
        self.kind = kind
        self.state = 0
        self.pos = pos
        self.res = res
        self.subj = subj
        self.aux: Any = None
        self.aux2: Any = None
        self.aux3: Any = None


class SinkParser:
    def __init__(
        self,
        store: RDFSink,
        openFormula: Formula | None = None,
        thisDoc: str = "",
        baseURI: str | None = None,
        genPrefix: str = "",
        why: Callable[[], None] | None = None,
        turtle: bool = False,
    ):
        """note: namespace names should *not* end in  # ;
        the  # will get added during qname processing"""

        self._bindings = {}
        if thisDoc != "":
            assert ":" in thisDoc, "Document URI not absolute: <%s>" % thisDoc
            self._bindings[""] = thisDoc + "#"  # default

        self._store = store
        if genPrefix:
            # TODO FIXME: there is no function named setGenPrefix
            store.setGenPrefix(genPrefix)  # type: ignore[attr-defined] # pass it on

        self._thisDoc = thisDoc
        self.lines = 0  # for error handling
        self.startOfLine = 0  # For calculating character number
        self._genPrefix = genPrefix
        self.keywords = ["a", "this", "bind", "has", "is", "of", "true", "false"]
        self.keywordsSet = 0  # Then only can others be considered qnames
        self._anonymousNodes: dict[str, BNode] = {}
        # Dict of anon nodes already declared ln: Term
        self._variables: dict[str, Variable] = {}
        self._parentVariables: dict[str, Variable] = {}
        self._reason = why  # Why the parser was asked to parse this

        self.turtle = turtle  # raise exception when encountering N3 extensions
        # Turtle allows single or double quotes around strings, whereas N3
        # only allows double quotes.
        self.string_delimiters = ('"', "'") if turtle else ('"',)

        self._reason2: Callable[..., None] | None = None  # Why these triples
        # was: diag.tracking
        if tracking:
            # type error: "BecauseOfData" does not return a value
            self._reason2 = BecauseOfData(  # type: ignore[func-returns-value]
                store.newSymbol(thisDoc), because=self._reason
            )

        self._baseURI: str | None
        if baseURI:
            self._baseURI = baseURI
        else:
            if thisDoc:
                self._baseURI = thisDoc
            else:
                self._baseURI = None

        assert not self._baseURI or ":" in self._baseURI

        if not self._genPrefix:
            if self._thisDoc:
                self._genPrefix = self._thisDoc + "#_g"
            else:
                self._genPrefix = uniqueURI()

        self._formula: Formula | None
        if openFormula is None and not turtle:
            if self._thisDoc:
                # TODO FIXME: store.newFormula does not take any arguments
                self._formula = store.newFormula(thisDoc + "#_formula")  # type: ignore[call-arg]
            else:
                self._formula = store.newFormula()
        else:
            self._formula = openFormula

        self._context: Formula | None = self._formula
        self._parentContext: Formula | None = None

        cls = type(self)
        self._custom_statement = cls.statement is not SinkParser.statement
        self._custom_property_list = cls.property_list is not SinkParser.property_list
        self._custom_objectList = cls.objectList is not SinkParser.objectList
        self._custom_object = cls.object is not SinkParser.object
        self._custom_subject = (
            cls.subject is not SinkParser.subject
            or cls.item is not SinkParser.item
            or cls.path is not SinkParser.path
        )
        self._custom_verb = cls.verb is not SinkParser.verb
        self._custom_prop = (
            cls.prop is not SinkParser.prop
            or cls.item is not SinkParser.item
            or cls.path is not SinkParser.path
        )
        self._custom_item = (
            cls.item is not SinkParser.item or cls.path is not SinkParser.path
        )
        self._custom_nodeOrLiteral = cls.nodeOrLiteral is not SinkParser.nodeOrLiteral
        self._custom_node = cls.node is not SinkParser.node
        self._custom_directiveOrStatement = (
            cls.directiveOrStatement is not SinkParser.directiveOrStatement
        )

    def here(self, i: int) -> str:
        """String generated from position in file

        This is for repeatability when referring people to bnodes in a document.
        This has diagnostic uses less formally, as it should point one to which
        bnode the arbitrary identifier actually is. It gives the
        line and character number of the '[' charcacter or path character
        which introduced the blank node. The first blank node is boringly
        _L1C1. It used to be used only for tracking, but for tests in general
        it makes the canonical ordering of bnodes repeatable."""

        return "%s_L%iC%i" % (self._genPrefix, self.lines, i - self.startOfLine + 1)

    def formula(self) -> Formula | None:
        return self._formula

    def loadStream(self, stream: Reader[str] | Reader[bytes]) -> Formula | None:
        return self.loadBuf(stream.read())  # Not ideal

    def loadBuf(self, buf: str | bytes) -> Formula | None:
        """Parses a buffer and returns its top level formula"""
        self.startDoc()

        self.feed(buf)
        return self.endDoc()  # self._formula

    def feed(self, octets: str | bytes) -> None:
        """Feed an octet stream to the parser

        if BadSyntax is raised, the string
        passed in the exception object is the
        remainder after any statements have been parsed.
        So if there is more data to feed to the
        parser, it should be straightforward to recover."""

        if not isinstance(octets, str):
            s = octets.decode("utf-8")
            # NB already decoded, so \ufeff
            if len(s) > 0 and s[0] == codecs.BOM_UTF8.decode("utf-8"):
                s = s[1:]
        else:
            s = octets

        i = 0
        while i >= 0:
            j = self.skipSpace(s, i)
            if j < 0:
                return

            i = self.directiveOrStatement(s, j)
            if i < 0:
                # print("# next char: %s" % s[j])
                self.BadSyntax(s, j, "expected directive or statement")

    def directiveOrStatement(self, argstr: str, h: int) -> int:
        i = self.skipSpace(argstr, h)
        if i < 0:
            return i  # EOF

        if self.turtle:
            j = self.sparqlDirective(argstr, i)
            if j >= 0:
                return j

        j = self.directive(argstr, i)
        if j >= 0:
            return self.checkDot(argstr, j)

        j = self.statement(argstr, i)
        if j >= 0:
            return self.checkDot(argstr, j)

        return j

    # @@I18N
    # _namechars = string.lowercase + string.uppercase + string.digits + '_-'

    def tok(self, tok: str, argstr: str, i: int, colon: bool = False) -> int:
        """Check for keyword.  Space must have been stripped on entry and
        we must not be at end of file.

        if colon, then keyword followed by colon is ok
        (`@prefix:<blah>` is ok, rdf:type shortcut a must be followed by ws)
        """

        assert tok[0] not in _notNameChars  # not for punctuation
        if argstr[i] == "@":
            i += 1
        else:
            if tok not in self.keywords:
                return -1  # No, this has neither keywords declaration nor "@"

        i_plus_len_tok = i + len(tok)
        if i_plus_len_tok < len(argstr) and (
            (
                argstr[i:i_plus_len_tok] == tok
                and argstr[i_plus_len_tok] in _notKeywordsChars
            )
            or (colon and argstr[i_plus_len_tok] == ":")
        ):
            return i_plus_len_tok
        else:
            return -1

    def sparqlTok(self, tok: str, argstr: str, i: int) -> int:
        """Check for SPARQL keyword.  Space must have been stripped on entry
        and we must not be at end of file.
        Case insensitive and not preceded by @
        """

        assert tok[0] not in _notNameChars  # not for punctuation

        len_tok = len(tok)
        if (
            i + len_tok < len(argstr)
            and argstr[i : i + len_tok].lower() == tok.lower()
            and argstr[i + len_tok] in _notQNameChars
        ):
            i += len_tok
            return i
        else:
            return -1

    def directive(self, argstr: str, i: int) -> int:
        j = self.skipSpace(argstr, i)
        if j < 0:
            return j  # eof
        res: list[str] = []

        j = self.tok("bind", argstr, i)  # implied "#". Obsolete.
        if j > 0:
            self.BadSyntax(argstr, i, "keyword bind is obsolete: use @prefix")

        j = self.tok("keywords", argstr, i)
        if j > 0:
            if self.turtle:
                self.BadSyntax(argstr, i, "Found 'keywords' when in Turtle mode.")

            i = self.commaSeparatedList(argstr, j, res, self.bareWord)
            if i < 0:
                self.BadSyntax(
                    argstr, i, "'@keywords' needs comma separated list of words"
                )
            self.setKeywords(res[:])
            return i

        j = self.tok("forAll", argstr, i)
        if j > 0:
            if self.turtle:
                self.BadSyntax(argstr, i, "Found 'forAll' when in Turtle mode.")

            i = self.commaSeparatedList(argstr, j, res, self.uri_ref2)
            if i < 0:
                self.BadSyntax(argstr, i, "Bad variable list after @forAll")
            for x in res:
                # self._context.declareUniversal(x)
                if x not in self._variables or x in self._parentVariables:
                    # type error: Item "None" of "Optional[Formula]" has no attribute "newUniversal"
                    self._variables[x] = self._context.newUniversal(x)  # type: ignore[union-attr]
            return i

        j = self.tok("forSome", argstr, i)
        if j > 0:
            if self.turtle:
                self.BadSyntax(argstr, i, "Found 'forSome' when in Turtle mode.")

            i = self.commaSeparatedList(argstr, j, res, self.uri_ref2)
            if i < 0:
                self.BadSyntax(argstr, i, "Bad variable list after @forSome")
            for x in res:
                # type error: Item "None" of "Optional[Formula]" has no attribute "declareExistential"
                self._context.declareExistential(x)  # type: ignore[union-attr]
            return i

        j = self.tok("prefix", argstr, i, colon=True)  # no implied "#"
        if j >= 0:
            t: list[Union[Identifier, tuple[str, str]]] = []
            i = self.qname(argstr, j, t)
            if i < 0:
                self.BadSyntax(argstr, j, "expected qname after @prefix")
            j = self.uri_ref2(argstr, i, t)
            if j < 0:
                self.BadSyntax(argstr, i, "expected <uriref> after @prefix _qname_")
            ns: str = self.uriOf(t[1])

            if self._baseURI:
                ns = join(self._baseURI, ns)
            elif ":" not in ns:
                self.BadSyntax(
                    argstr,
                    j,
                    f"With no base URI, cannot use relative URI in @prefix <{ns}>",
                )
            assert ":" in ns  # must be absolute
            self._bindings[t[0][0]] = ns
            self.bind(t[0][0], hexify(ns))
            return j

        j = self.tok("base", argstr, i)  # Added 2007/7/7
        if j >= 0:
            t = []
            i = self.uri_ref2(argstr, j, t)
            if i < 0:
                self.BadSyntax(argstr, j, "expected <uri> after @base ")
            ns = self.uriOf(t[0])

            if self._baseURI:
                ns = join(self._baseURI, ns)
            else:
                self.BadSyntax(
                    argstr,
                    j,
                    "With no previous base URI, cannot use "
                    + "relative URI in @base  <"
                    + ns
                    + ">",
                )
            assert ":" in ns  # must be absolute
            self._baseURI = ns
            return i

        return -1  # Not a directive, could be something else.

    def sparqlDirective(self, argstr: str, i: int) -> int:
        """
        turtle and trig support BASE/PREFIX without @ and without
        terminating .
        """

        j = self.skipSpace(argstr, i)
        if j < 0:
            return j  # eof

        j = self.sparqlTok("PREFIX", argstr, i)
        if j >= 0:
            t: list[Any] = []
            i = self.qname(argstr, j, t)
            if i < 0:
                self.BadSyntax(argstr, j, "expected qname after @prefix")
            j = self.uri_ref2(argstr, i, t)
            if j < 0:
                self.BadSyntax(argstr, i, "expected <uriref> after @prefix _qname_")
            ns = self.uriOf(t[1])

            if self._baseURI:
                ns = join(self._baseURI, ns)
            elif ":" not in ns:
                self.BadSyntax(
                    argstr,
                    j,
                    "With no base URI, cannot use "
                    + "relative URI in @prefix <"
                    + ns
                    + ">",
                )
            assert ":" in ns  # must be absolute
            self._bindings[t[0][0]] = ns
            self.bind(t[0][0], hexify(ns))
            return j

        j = self.sparqlTok("BASE", argstr, i)
        if j >= 0:
            t = []
            i = self.uri_ref2(argstr, j, t)
            if i < 0:
                self.BadSyntax(argstr, j, "expected <uri> after @base ")
            ns = self.uriOf(t[0])

            if self._baseURI:
                ns = join(self._baseURI, ns)
            else:
                self.BadSyntax(
                    argstr,
                    j,
                    "With no previous base URI, cannot use "
                    + "relative URI in @base  <"
                    + ns
                    + ">",
                )
            assert ":" in ns  # must be absolute
            self._baseURI = ns
            return i

        return -1  # Not a directive, could be something else.

    def bind(self, qn: str, uri: bytes) -> None:
        assert isinstance(uri, bytes), "Any unicode must be %x-encoded already"
        if qn == "":
            self._store.setDefaultNamespace(uri)
        else:
            self._store.bind(qn, uri)

    def setKeywords(self, k: list[str] | None) -> None:
        """Takes a list of strings"""
        if k is None:
            self.keywordsSet = 0
        else:
            self.keywords = k
            self.keywordsSet = 1

    def startDoc(self) -> None:
        # was: self._store.startDoc()
        self._store.startDoc(self._formula)

    def endDoc(self) -> Formula | None:
        """Signal end of document and stop parsing. returns formula"""
        self._store.endDoc(self._formula)  # don't canonicalize yet
        return self._formula

    def makeStatement(self, quadruple) -> None:
        # $$$$$$$$$$$$$$$$$$$$$
        # print "# Parser output: ", `quadruple`
        self._store.makeStatement(quadruple, why=self._reason2)

    def statement(self, argstr: str, i: int) -> int:
        return self._run_parse(argstr, _ParseFrame(_FRAME_STATEMENT, i))

    def subject(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        return self.item(argstr, i, res)

    def verb(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        """has _prop_
        is _prop_ of
        a
        =
        _prop_
        >- prop ->
        <- prop -<
        _operator_"""
        return self._run_parse(argstr, _ParseFrame(_FRAME_VERB, i, res))

    def prop(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        return self.item(argstr, i, res)

    def item(self, argstr: str, i, res: MutableSequence[Any]) -> int:
        return self.path(argstr, i, res)

    def blankNode(self, uri: str | None = None) -> BNode:
        return self._store.newBlankNode(self._context, uri, why=self._reason2)

    def path(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        """Parse the path production."""
        return self._run_parse(argstr, _ParseFrame(_FRAME_PATH, i, res))

    def anonymousNode(self, ln: str) -> BNode:
        """Remember or generate a term for one of these _: anonymous nodes"""
        term = self._anonymousNodes.get(ln, None)
        if term is not None:
            return term
        term = self._store.newBlankNode(self._context, why=self._reason2)
        self._anonymousNodes[ln] = term
        return term

    def node(
        self,
        argstr: str,
        i: int,
        res: MutableSequence[Any],
        subjectAlready: Node | None = None,
    ) -> int:
        """Parse the <node> production.
        Space is now skipped once at the beginning
        instead of in multiple calls to self.skipSpace().
        """
        return self._run_parse(argstr, _ParseFrame(_FRAME_NODE, i, res, subjectAlready))

    def property_list(self, argstr: str, i: int, subj: Node) -> int:
        """Parse property list
        Leaves the terminating punctuation in the buffer
        """
        return self._run_parse(argstr, _ParseFrame(_FRAME_PROPERTY_LIST, i, None, subj))

    def commaSeparatedList(
        self,
        argstr: str,
        j: int,
        res: MutableSequence[Any],
        what: Callable[[str, int, MutableSequence[Any]], int],
    ) -> int:
        """return value: -1 bad syntax; >1 new position in argstr
        res has things found appended
        """
        i = self.skipSpace(argstr, j)
        if i < 0:
            self.BadSyntax(argstr, i, "EOF found expecting comma sep list")
        if argstr[i] == ".":
            return j  # empty list is OK
        i = what(argstr, i, res)
        if i < 0:
            return -1

        while 1:
            j = self.skipSpace(argstr, i)
            if j < 0:
                return j  # eof
            ch = argstr[j]
            if ch != ",":
                if ch != ".":
                    return -1
                return j  # Found  but not swallowed "."
            i = what(argstr, j + 1, res)
            if i < 0:
                self.BadSyntax(argstr, i, "bad list content")

    def objectList(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        return self._run_parse(argstr, _ParseFrame(_FRAME_OBJECT_LIST, i, res))

    def checkDot(self, argstr: str, i: int) -> int:
        j = self.skipSpace(argstr, i)
        if j < 0:
            return j  # eof
        ch = argstr[j]
        if ch == ".":
            return j + 1  # skip
        if ch == "}":
            return j  # don't skip it
        if ch == "]":
            return j
        self.BadSyntax(argstr, j, "expected '.' or '}' or ']' at end of statement")

    def uri_ref2(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        """Generate uri from n3 representation.

        Note that the RDF convention of directly concatenating
        NS and local name is now used though I prefer inserting a '#'
        to make the namesapces look more like what XML folks expect.
        """
        qn: list[Any] = []
        j = self.qname(argstr, i, qn)
        if j >= 0:
            pfx, ln = qn[0]
            if pfx is None:
                assert 0, "not used?"
                ns = self._baseURI + ADDED_HASH  # type: ignore[unreachable]
            else:
                # Look the prefix up before raising. BadSyntax from inside
                # `except KeyError` keeps the KeyError on the traceback, which
                # is what a user sees instead of the unbound-prefix message.
                if pfx in self._bindings:
                    ns = self._bindings[pfx]
                elif pfx == "_":  # Magic prefix 2001/05/30, can be changed
                    res.append(self.anonymousNode(ln))
                    return j
                elif not self.turtle and pfx == "":
                    ns = join(self._baseURI or "", "#")
                else:
                    self.BadSyntax(argstr, i, 'Prefix "%s:" not bound' % (pfx))
            symb = self._store.newSymbol(ns + ln)
            res.append(self._variables.get(symb, symb))
            return j

        i = self.skipSpace(argstr, i)
        if i < 0:
            return -1

        if argstr[i] == "?":
            v: list[Any] = []
            j = self.variable(argstr, i, v)
            if j > 0:  # Forget variables as a class, only in context.
                res.append(v[0])
                return j
            return -1

        elif argstr[i] == "<":
            st = i + 1
            i = argstr.find(">", st)
            if i >= 0:
                uref = argstr[st:i]  # the join should dealt with "":

                # expand unicode escapes
                uref = unicodeEscape8.sub(unicodeExpand, uref)
                uref = unicodeEscape4.sub(unicodeExpand, uref)

                if self._baseURI:
                    uref = join(self._baseURI, uref)  # was: uripath.join
                else:
                    assert ":" in uref, (
                        "With no base URI, cannot deal with relative URIs"
                    )
                if argstr[i - 1] == "#" and not uref[-1:] == "#":
                    uref += "#"  # She meant it! Weirdness in urlparse?
                symb = self._store.newSymbol(uref)
                res.append(self._variables.get(symb, symb))
                return i + 1
            self.BadSyntax(argstr, j, "unterminated URI reference")

        elif self.keywordsSet:
            v = []
            j = self.bareWord(argstr, i, v)
            if j < 0:
                return -1  # Forget variables as a class, only in context.
            if v[0] in self.keywords:
                self.BadSyntax(argstr, i, 'Keyword "%s" not allowed here.' % v[0])
            res.append(self._store.newSymbol(self._bindings[""] + v[0]))
            return j
        else:
            return -1

    def skipSpace(self, argstr: str, i: int) -> int:
        """Skip white space, newlines and comments.
        return -1 if EOF, else position of first non-ws character"""

        # Most common case is a non-commented line starting with few spaces and tabs.
        try:
            while True:
                ch = argstr[i]
                if ch in {" ", "\t"}:
                    i += 1
                    continue
                elif ch not in {"#", "\r", "\n"}:
                    return i
                break
        except IndexError:
            return -1

        while 1:
            m = eol.match(argstr, i)
            if m is None:
                break
            self.lines += 1
            self.startOfLine = i = m.end()  # Point to first character unmatched
        m = ws.match(argstr, i)
        if m is not None:
            i = m.end()
        m = eof.match(argstr, i)
        return i if m is None else -1

    def variable(self, argstr: str, i: int, res) -> int:
        """?abc -> variable(:abc)"""

        j = self.skipSpace(argstr, i)
        if j < 0:
            return -1

        if argstr[j] != "?":
            return -1
        j += 1
        i = j
        if argstr[j] in numberChars:
            self.BadSyntax(argstr, j, "Variable name can't start with '%s'" % argstr[j])
        len_argstr = len(argstr)
        while i < len_argstr and argstr[i] not in _notKeywordsChars:
            i += 1
        if self._parentContext is None:
            varURI = self._store.newSymbol(self._baseURI + "#" + argstr[j:i])  # type: ignore[operator]
            if varURI not in self._variables:
                # type error: Item "None" of "Optional[Formula]" has no attribute "newUniversal"
                self._variables[varURI] = self._context.newUniversal(  # type: ignore[union-attr]
                    varURI, why=self._reason2
                )
            res.append(self._variables[varURI])
            return i
            # @@ was:
            # self.BadSyntax(argstr, j,
            #     "Can't use ?xxx syntax for variable in outermost level: %s"
            #     % argstr[j-1:i])
        varURI = self._store.newSymbol(self._baseURI + "#" + argstr[j:i])  # type: ignore[operator]
        if varURI not in self._parentVariables:
            self._parentVariables[varURI] = self._parentContext.newUniversal(
                varURI, why=self._reason2
            )
        res.append(self._parentVariables[varURI])
        return i

    def bareWord(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        """abc -> :abc"""
        j = self.skipSpace(argstr, i)
        if j < 0:
            return -1

        if argstr[j] in numberChars or argstr[j] in _notKeywordsChars:
            return -1
        i = j
        len_argstr = len(argstr)
        while i < len_argstr and argstr[i] not in _notKeywordsChars:
            i += 1
        res.append(argstr[j:i])
        return i

    def qname(
        self,
        argstr: str,
        i: int,
        res: MutableSequence[Union[Identifier, tuple[str, str]]],
    ) -> int:
        """
        xyz:def -> ('xyz', 'def')
        If not in keywords and keywordsSet: def -> ('', 'def')
        :def -> ('', 'def')
        """

        i = self.skipSpace(argstr, i)
        if i < 0:
            return -1

        c = argstr[i]
        if c in numberCharsPlus:
            return -1
        len_argstr = len(argstr)
        if c not in _notNameChars:
            j = i
            i += 1

            try:
                while argstr[i] not in _notNameChars:
                    i += 1
            except IndexError:
                pass  # Very rare.

            if argstr[i - 1] == ".":  # qname cannot end with "."
                i -= 1
                if i == j:
                    return -1
            ln = argstr[j:i]

        else:  # First character is non-alpha
            ln = ""  # Was:  None - TBL (why? useful?)

        if i < len_argstr and argstr[i] == ":":
            pfx = ln
            # bnodes names have different rules
            if pfx == "_":
                allowedChars = _notNameChars
            else:
                allowedChars = _notQNameChars

            i += 1
            if i < len_argstr and argstr[i] == "-":
                # local names cannot begin with "-"
                raise BadSyntax(
                    self._thisDoc,
                    self.lines,
                    argstr,
                    i,
                    "local name must not begin with '-'",
                )
            lastslash = False
            start = i
            ln = ""
            while i < len_argstr:
                c = argstr[i]
                if c == "\\" and not lastslash:  # Very rare.
                    lastslash = True
                    if start < i:
                        ln += argstr[start:i]
                    start = i + 1
                elif c not in allowedChars or lastslash:  # Most common case is "a-zA-Z"
                    if lastslash:
                        if c not in escapeChars:
                            raise BadSyntax(
                                self._thisDoc,
                                self.lines,
                                argstr,
                                i,
                                "illegal escape " + c,
                            )
                    elif c == "%":  # Very rare.
                        if (
                            argstr[i + 1] not in hexChars
                            or argstr[i + 2] not in hexChars
                        ):
                            raise BadSyntax(
                                self._thisDoc,
                                self.lines,
                                argstr,
                                i,
                                "illegal hex escape " + c,
                            )
                    lastslash = False
                else:
                    break
                i += 1

            if lastslash:
                raise BadSyntax(
                    self._thisDoc, self.lines, argstr, i, "qname cannot end with \\"
                )

            if argstr[i - 1] == "." and (pfx == "_" or argstr[i - 2] != "\\"):
                # Only prefixed names allow an escaped final dot.
                if len(ln) == 0 and start == i:
                    return -1
                i -= 1

            if start < i:
                ln += argstr[start:i]

            res.append((pfx, ln))
            return i

        else:  # delimiter was not ":"
            if ln and self.keywordsSet and ln not in self.keywords:
                res.append(("", ln))
                return i
            return -1

    def object(
        self,
        argstr: str,
        i: int,
        res: MutableSequence[Any],
    ) -> int:
        return self._run_parse(argstr, _ParseFrame(_FRAME_OBJECT, i, res))

    def nodeOrLiteral(self, argstr: str, i: int, res: MutableSequence[Any]) -> int:
        return self._run_parse(argstr, _ParseFrame(_FRAME_NODE_OR_LITERAL, i, res))

    def _parse_object_fallback(
        self, argstr: str, i: int, res: MutableSequence[Any]
    ) -> int:
        j = self.skipSpace(argstr, i)
        if j < 0:
            return -1
        i = j

        ch = argstr[i]
        if ch in self.string_delimiters:
            ch_three = ch * 3
            if argstr[i : i + 3] == ch_three:
                delim = ch_three
                i += 3
            else:
                delim = ch
                i += 1

            j, s = self.strconst(argstr, i, delim)

            res.append(self._store.newLiteral(s))  # type: ignore[call-arg] # TODO FIXME
            return j
        return -1

    def _parse_literal(
        self, argstr: str, i: int, res: MutableSequence[Any], startline: int
    ) -> int:
        j = self.skipSpace(argstr, i)
        if j < 0:
            return -1
        i = j

        ch = argstr[i]
        if ch in numberCharsPlus:
            m = exponent_syntax.match(argstr, i)
            if m:
                j = m.end()
                res.append(sfloat(argstr[i:j]))
                return j

            m = decimal_syntax.match(argstr, i)
            if m:
                j = m.end()
                res.append(Decimal(argstr[i:j]))
                return j

            m = integer_syntax.match(argstr, i)
            if m:
                j = m.end()
                res.append(long_type(argstr[i:j]))
                return j

        ch_three = ch * 3
        if ch in self.string_delimiters:
            if argstr[i : i + 3] == ch_three:
                delim = ch_three
                i += 3
            else:
                delim = ch
                i += 1

            dt = None
            j, s = self.strconst(argstr, i, delim)
            lang = None
            if j < len(argstr) and argstr[j] == "@":  # Language?
                m = langcode.match(argstr, j + 1)
                if m is None:
                    raise BadSyntax(
                        self._thisDoc,
                        startline,
                        argstr,
                        i,
                        "Bad language code syntax on string " + "literal, after @",
                    )
                i = m.end()
                lang = argstr[j + 1 : i]
                j = i
            if argstr[j : j + 2] == "^^":
                res2: list[Any] = []
                j = self.uri_ref2(argstr, j + 2, res2)  # Read datatype URI
                if not res2:
                    raise BadSyntax(
                        self._thisDoc,
                        startline,
                        argstr,
                        j,
                        "Missing or invalid datatype IRI after '^^'",
                    )
                dt = res2[0]
            res.append(self._store.newLiteral(s, dt, lang))
            return j
        return -1

    def _run_parse(self, argstr: str, initial_frame: _ParseFrame) -> int:
        """Iterative explicit-stack evaluator for mutually recursive grammar rules."""
        stack: list[_ParseFrame] = [initial_frame]
        ret = 0
        returning = False
        len_argstr = len(argstr)

        while True:
            frame = stack[-1]
            kind = frame.kind

            if kind == _FRAME_STATEMENT:
                if not returning:
                    r: list[Any] = []
                    frame.aux = r
                    frame.state = 1
                    if self._custom_object:
                        ret = self.object(argstr, frame.pos, r)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_OBJECT, frame.pos, r))
                elif frame.state == 1:
                    if ret < 0:
                        stack.pop()
                        if not stack:
                            return ret
                    else:
                        frame.pos = ret
                        frame.state = 2
                        if self._custom_property_list:
                            ret = self.property_list(argstr, ret, frame.aux[0])
                        else:
                            returning = False
                            stack.append(
                                _ParseFrame(
                                    _FRAME_PROPERTY_LIST, ret, None, frame.aux[0]
                                )
                            )
                else:
                    if ret < 0:
                        self.BadSyntax(argstr, frame.pos, "expected propertylist")
                    stack.pop()
                    if not stack:
                        return ret

            elif kind == _FRAME_PROPERTY_LIST:
                if not returning:
                    i = frame.pos
                elif frame.state == 1:
                    if ret < 0:
                        self.BadSyntax(
                            argstr, frame.pos, "bad {} or () or [] node after :- "
                        )
                    i = ret
                    returning = False
                elif frame.state == 2:
                    if ret <= 0:
                        ret = frame.pos
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    frame.pos = ret
                    objs: list[Any] = []
                    frame.aux2 = objs
                    frame.state = 3
                    if self._custom_objectList:
                        ret = self.objectList(argstr, ret, objs)
                    else:
                        returning = False
                        stack.append(_ParseFrame(_FRAME_OBJECT_LIST, ret, objs))
                    continue
                else:  # state == 3
                    if ret < 0:
                        self.BadSyntax(argstr, frame.pos, "objectList expected")
                    dira, sym = frame.aux[0]
                    for obj in frame.aux2:
                        if dira == "->":
                            self.makeStatement((self._context, sym, frame.subj, obj))
                        else:
                            self.makeStatement((self._context, sym, obj, frame.subj))
                    j = self.skipSpace(argstr, ret)
                    if j < 0:
                        self.BadSyntax(argstr, j, "EOF found in list of objects")
                    if argstr[ret] != ";":
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    i = ret + 1
                    returning = False

                while True:  # skip repeat ;
                    j = self.skipSpace(argstr, i)
                    if j < 0:
                        self.BadSyntax(
                            argstr, i, "EOF found when expected verb in property list"
                        )
                    if argstr[j] != ";":
                        break
                    i = j + 1

                if argstr[j : j + 2] == ":-":
                    if self.turtle:
                        self.BadSyntax(argstr, j, "Found in ':-' in Turtle mode")
                    i = j + 2
                    frame.pos = i
                    frame.state = 1
                    if self._custom_node:
                        ret = self.node(argstr, i, [], frame.subj)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_NODE, i, [], frame.subj))
                else:
                    frame.pos = j
                    v: list[Any] = []
                    frame.aux = v
                    frame.state = 2
                    if self._custom_verb:
                        ret = self.verb(argstr, j, v)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_VERB, j, v))

            elif kind == _FRAME_OBJECT_LIST:
                assert frame.res is not None
                if not returning:
                    frame.state = 1
                    if self._custom_object:
                        ret = self.object(argstr, frame.pos, frame.res)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_OBJECT, frame.pos, frame.res))
                else:
                    if ret < 0:
                        if frame.state == 1:
                            ret = -1
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    frame.state = 2
                    j = self.skipSpace(argstr, ret)
                    if j < 0:
                        self.BadSyntax(argstr, j, "EOF found after object")
                    if argstr[j] != ",":
                        ret = j
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    if self._custom_object:
                        ret = self.object(argstr, j + 1, frame.res)
                    else:
                        returning = False
                        stack.append(_ParseFrame(_FRAME_OBJECT, j + 1, frame.res))

            elif kind == _FRAME_OBJECT:
                assert frame.res is not None
                if not returning:
                    frame.state = 1
                    if self._custom_subject:
                        ret = self.subject(argstr, frame.pos, frame.res)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_PATH, frame.pos, frame.res))
                else:
                    if ret < 0:
                        ret = self._parse_object_fallback(argstr, frame.pos, frame.res)
                    stack.pop()
                    if not stack:
                        return ret

            elif kind == _FRAME_VERB:
                assert frame.res is not None
                if not returning:
                    i = frame.pos
                    j = self.skipSpace(argstr, i)
                    if j < 0:
                        ret = j
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    r = []
                    j = self.tok("has", argstr, i)
                    if j >= 0:
                        if self.turtle:
                            self.BadSyntax(
                                argstr, i, "Found 'has' keyword in Turtle mode"
                            )
                        frame.aux = r
                        frame.pos = j
                        frame.state = 1
                        if self._custom_prop:
                            ret = self.prop(argstr, j, r)
                            returning = True
                        else:
                            stack.append(_ParseFrame(_FRAME_PATH, j, r))
                        continue

                    j = self.tok("is", argstr, i)
                    if j >= 0:
                        if self.turtle:
                            self.BadSyntax(
                                argstr, i, "Found 'is' keyword in Turtle mode"
                            )
                        frame.aux = r
                        frame.pos = j
                        frame.state = 2
                        if self._custom_prop:
                            ret = self.prop(argstr, j, r)
                            returning = True
                        else:
                            stack.append(_ParseFrame(_FRAME_PATH, j, r))
                        continue

                    j = self.tok("a", argstr, i)
                    if j >= 0:
                        frame.res.append(("->", RDF_type))
                        ret = j
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    if argstr[i : i + 2] == "<=":
                        if self.turtle:
                            self.BadSyntax(argstr, i, "Found '<=' in Turtle mode. ")
                        frame.res.append(
                            ("<-", self._store.newSymbol(Logic_NS + "implies"))
                        )
                        ret = i + 2
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    if argstr[i] == "=":
                        if self.turtle:
                            self.BadSyntax(argstr, i, "Found '=' in Turtle mode")
                        if argstr[i + 1 : i + 2] == ">":
                            frame.res.append(
                                ("->", self._store.newSymbol(Logic_NS + "implies"))
                            )
                            ret = i + 2
                        else:
                            frame.res.append(("->", DAML_sameAs))
                            ret = i + 1
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    if argstr[i : i + 2] == ":=":
                        if self.turtle:
                            self.BadSyntax(argstr, i, "Found ':=' in Turtle mode")
                        frame.res.append(("->", Logic_NS + "becomes"))
                        ret = i + 2
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    frame.aux = r
                    frame.pos = i
                    frame.state = 3
                    if self._custom_prop:
                        ret = self.prop(argstr, i, r)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_PATH, i, r))
                elif frame.state == 1:
                    if ret < 0:
                        self.BadSyntax(
                            argstr, frame.pos, "expected property after 'has'"
                        )
                    frame.res.append(("->", frame.aux[0]))
                    stack.pop()
                    if not stack:
                        return ret
                elif frame.state == 2:
                    if ret < 0:
                        self.BadSyntax(
                            argstr, frame.pos, "expected <property> after 'is'"
                        )
                    j = self.skipSpace(argstr, ret)
                    if j < 0:
                        self.BadSyntax(
                            argstr,
                            ret,
                            "End of file found, expected property after 'is'",
                        )
                    k = self.tok("of", argstr, j)
                    if k < 0:
                        self.BadSyntax(argstr, j, "expected 'of' after 'is' <prop>")
                    frame.res.append(("<-", frame.aux[0]))
                    ret = k
                    stack.pop()
                    if not stack:
                        return ret
                else:  # state == 3
                    if ret >= 0:
                        frame.res.append(("->", frame.aux[0]))
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    if argstr[frame.pos : frame.pos + 2] in {">-", "<-"}:
                        self.BadSyntax(argstr, ret, ">- ... -> syntax is obsolete.")
                    ret = -1
                    stack.pop()
                    if not stack:
                        return ret

            elif kind == _FRAME_PATH:
                assert frame.res is not None
                if not returning:
                    frame.state = 1
                    if self._custom_nodeOrLiteral:
                        ret = self.nodeOrLiteral(argstr, frame.pos, frame.res)
                        returning = True
                    else:
                        stack.append(
                            _ParseFrame(_FRAME_NODE_OR_LITERAL, frame.pos, frame.res)
                        )
                else:
                    if frame.state == 1:
                        if ret < 0:
                            stack.pop()
                            if not stack:
                                return ret
                            continue
                    else:  # state == 2
                        if ret < 0:
                            self.BadSyntax(
                                argstr, ret, "EOF found in middle of path syntax"
                            )
                        pred = frame.res.pop()
                        if frame.aux == "^":  # Reverse traverse
                            self.makeStatement(
                                (self._context, pred, frame.aux3, frame.aux2)
                            )
                        else:
                            self.makeStatement(
                                (self._context, pred, frame.aux2, frame.aux3)
                            )
                        frame.res.append(frame.aux3)

                    # no spaces, must follow exactly (?)
                    if ret < len_argstr and argstr[ret] in {"!", "^"}:
                        frame.aux = argstr[ret]
                        frame.aux2 = frame.res.pop()
                        frame.aux3 = self.blankNode(uri=self.here(ret))
                        frame.state = 2
                        if self._custom_node:
                            ret = self.node(argstr, ret + 1, frame.res)
                        else:
                            returning = False
                            stack.append(_ParseFrame(_FRAME_NODE, ret + 1, frame.res))
                    else:
                        stack.pop()
                        if not stack:
                            return ret

            elif kind == _FRAME_NODE_OR_LITERAL:
                assert frame.res is not None
                if not returning:
                    frame.state = 1
                    if self._custom_node:
                        ret = self.node(argstr, frame.pos, frame.res)
                        returning = True
                    else:
                        stack.append(_ParseFrame(_FRAME_NODE, frame.pos, frame.res))
                else:
                    startline = self.lines
                    if ret < 0:
                        ret = self._parse_literal(
                            argstr, frame.pos, frame.res, startline
                        )
                    stack.pop()
                    if not stack:
                        return ret

            elif kind == _FRAME_NODE:
                assert frame.res is not None
                if not returning:
                    subj = frame.subj
                    j = self.skipSpace(argstr, frame.pos)
                    if j < 0:
                        ret = j
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    i = j
                    ch = argstr[i]

                    if ch == "[":
                        bnode_id = self.here(i)
                        j = self.skipSpace(argstr, i + 1)
                        if j < 0:
                            self.BadSyntax(argstr, i, "EOF after '['")
                        if argstr[j] == "=":
                            if self.turtle:
                                self.BadSyntax(
                                    argstr,
                                    j,
                                    "Found '[=' or '[ =' when in turtle mode.",
                                )
                            eq_objs: list[Any] = []
                            frame.aux = bnode_id
                            frame.aux2 = eq_objs
                            frame.pos = j + 1
                            frame.state = 1
                            if self._custom_objectList:
                                ret = self.objectList(argstr, j + 1, eq_objs)
                                returning = True
                            else:
                                stack.append(
                                    _ParseFrame(_FRAME_OBJECT_LIST, j + 1, eq_objs)
                                )
                            continue
                        if subj is None:
                            subj = self.blankNode(uri=bnode_id)
                        frame.subj = subj
                        frame.pos = j
                        frame.state = 2
                        if self._custom_property_list:
                            ret = self.property_list(argstr, j, subj)
                            returning = True
                        else:
                            stack.append(
                                _ParseFrame(_FRAME_PROPERTY_LIST, j, None, subj)
                            )
                        continue

                    if not self.turtle and ch == "{":
                        if argstr[i + 1 : i + 2] == "$":
                            # a set
                            frame.aux = []
                            frame.aux2 = True  # first_run
                            frame.state = 3
                            j = i + 2
                            i = self.skipSpace(argstr, j)
                            if i < 0:
                                self.BadSyntax(argstr, i, "needed '$}', found end.")
                            if argstr[i : i + 2] == "$}":
                                frame.res.append(
                                    self._store.newSet(frame.aux, self._context)
                                )
                                ret = i + 2
                                returning = True
                                stack.pop()
                                if not stack:
                                    return ret
                                continue
                            frame.aux2 = False
                            item_res: list[Any] = []
                            frame.aux3 = item_res
                            frame.pos = i
                            if self._custom_item:
                                ret = self.item(argstr, i, item_res)
                                returning = True
                            else:
                                stack.append(_ParseFrame(_FRAME_PATH, i, item_res))
                            continue
                        else:
                            # parse a formula
                            saved_ctx = (
                                self._parentContext,
                                self._context,
                                self._anonymousNodes,
                                self._parentVariables,
                                self._variables,
                                self._reason2,
                            )
                            self._parentContext = self._context
                            self._parentVariables = self._variables
                            self._anonymousNodes = {}
                            self._variables = self._variables.copy()
                            self._reason2 = becauseSubexpression
                            if subj is None:
                                subj = self._store.newFormula()
                            self._context = subj
                            frame.subj = subj
                            frame.aux = saved_ctx
                            frame.state = 4
                            j = i + 1
                            while True:
                                k = self.skipSpace(argstr, j)
                                if k < 0:
                                    self.BadSyntax(argstr, k, "needed '}', found end.")
                                if argstr[k] == "}":
                                    (
                                        self._parentContext,
                                        self._context,
                                        self._anonymousNodes,
                                        self._parentVariables,
                                        self._variables,
                                        self._reason2,
                                    ) = frame.aux
                                    assert frame.subj is not None
                                    frame.res.append(frame.subj.close())
                                    ret = k + 1
                                    returning = True
                                    stack.pop()
                                    if not stack:
                                        return ret
                                    break
                                if self._custom_directiveOrStatement:
                                    j = self.directiveOrStatement(argstr, k)
                                    if j < 0:
                                        self.BadSyntax(
                                            argstr, k, "expected statement or '}'"
                                        )
                                    continue
                                d = self.directive(argstr, k)
                                if d >= 0:
                                    j = self.checkDot(argstr, d)
                                    if j < 0:
                                        self.BadSyntax(
                                            argstr, k, "expected statement or '}'"
                                        )
                                    continue
                                frame.pos = k
                                if self._custom_statement:
                                    ret = self.statement(argstr, k)
                                    returning = True
                                else:
                                    stack.append(_ParseFrame(_FRAME_STATEMENT, k))
                                break
                            continue

                    if ch == "(":
                        thing_type: Callable[
                            [list[Any], Formula | None], set[Any] | IdentifiedNode
                        ] = self._store.newList
                        if argstr.startswith("$", i + 1):
                            thing_type = self._store.newSet
                            i += 1
                        frame.aux = []
                        frame.aux2 = thing_type
                        frame.state = 5
                        k = self.skipSpace(argstr, i + 1)
                        if k < 0:
                            self.BadSyntax(argstr, k, "needed ')', found end.")
                        if argstr[k] == ")":
                            frame.res.append(thing_type(frame.aux, self._context))
                            ret = k + 1
                            returning = True
                            stack.pop()
                            if not stack:
                                return ret
                            continue
                        list_item: list[Any] = []
                        frame.aux3 = list_item
                        frame.pos = k
                        if self._custom_item:
                            ret = self.item(argstr, k, list_item)
                            returning = True
                        else:
                            stack.append(_ParseFrame(_FRAME_PATH, k, list_item))
                        continue

                    j = self.tok("this", argstr, i)  # This context
                    if j >= 0:
                        self.BadSyntax(
                            argstr,
                            i,
                            "Keyword 'this' was ancient N3. Now use "
                            + "@forSome and @forAll keywords.",
                        )

                    # booleans
                    j = self.tok("true", argstr, i)
                    if j >= 0:
                        frame.res.append(True)
                        ret = j
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    j = self.tok("false", argstr, i)
                    if j >= 0:
                        frame.res.append(False)
                        ret = j
                        returning = True
                        stack.pop()
                        if not stack:
                            return ret
                        continue

                    if subj is None:
                        j = self.uri_ref2(argstr, i, frame.res)
                        if j >= 0:
                            ret = j
                            returning = True
                            stack.pop()
                            if not stack:
                                return ret
                            continue

                    ret = -1
                    returning = True
                    stack.pop()
                    if not stack:
                        return ret

                elif frame.state == 1:  # after [= objectList
                    if ret >= 0:
                        eq_objs = frame.aux2
                        subj = eq_objs[0]
                        if len(eq_objs) > 1:
                            for obj in eq_objs:
                                self.makeStatement(
                                    (self._context, DAML_sameAs, subj, obj)
                                )
                        j = self.skipSpace(argstr, ret)
                        if j < 0:
                            self.BadSyntax(
                                argstr,
                                frame.pos,
                                "EOF when objectList expected after [ = ",
                            )
                        if argstr[j] == ";":
                            j += 1
                    else:
                        self.BadSyntax(
                            argstr, frame.pos, "objectList expected after [= "
                        )
                    if subj is None:
                        subj = self.blankNode(uri=frame.aux)
                    frame.subj = subj
                    frame.pos = j
                    frame.state = 2
                    if self._custom_property_list:
                        ret = self.property_list(argstr, j, subj)
                    else:
                        returning = False
                        stack.append(_ParseFrame(_FRAME_PROPERTY_LIST, j, None, subj))

                elif frame.state == 2:  # after [ property_list
                    if ret < 0:
                        self.BadSyntax(argstr, frame.pos, "property_list expected")
                    j = self.skipSpace(argstr, ret)
                    if j < 0:
                        self.BadSyntax(
                            argstr,
                            ret,
                            "EOF when ']' expected after [ <propertyList>",
                        )
                    if argstr[j] != "]":
                        self.BadSyntax(argstr, j, "']' expected")
                    frame.res.append(frame.subj)
                    ret = j + 1
                    stack.pop()
                    if not stack:
                        return ret

                elif frame.state == 3:  # set {$ ... $} item return
                    if ret < 0:
                        self.BadSyntax(
                            argstr, frame.pos, "expected item in set or '$}'"
                        )
                    frame.aux.append(self._store.intern(frame.aux3[0]))
                    i = self.skipSpace(argstr, ret)
                    if i < 0:
                        self.BadSyntax(argstr, i, "needed '$}', found end.")
                    if argstr[i : i + 2] == "$}":
                        frame.res.append(self._store.newSet(frame.aux, self._context))
                        ret = i + 2
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    if argstr[i] == ",":
                        i += 1
                    else:
                        self.BadSyntax(argstr, i, "expected: ','")
                    item_res = []
                    frame.aux3 = item_res
                    frame.pos = i
                    if self._custom_item:
                        ret = self.item(argstr, i, item_res)
                    else:
                        returning = False
                        stack.append(_ParseFrame(_FRAME_PATH, i, item_res))

                elif frame.state == 4:  # formula { ... } statement return
                    if ret >= 0:
                        ret = self.checkDot(argstr, ret)
                    if ret < 0:
                        self.BadSyntax(argstr, frame.pos, "expected statement or '}'")
                    j = ret
                    while True:
                        k = self.skipSpace(argstr, j)
                        if k < 0:
                            self.BadSyntax(argstr, k, "needed '}', found end.")
                        if argstr[k] == "}":
                            (
                                self._parentContext,
                                self._context,
                                self._anonymousNodes,
                                self._parentVariables,
                                self._variables,
                                self._reason2,
                            ) = frame.aux
                            assert frame.subj is not None
                            frame.res.append(frame.subj.close())
                            ret = k + 1
                            stack.pop()
                            if not stack:
                                return ret
                            break
                        if self._custom_directiveOrStatement:
                            j = self.directiveOrStatement(argstr, k)
                            if j < 0:
                                self.BadSyntax(argstr, k, "expected statement or '}'")
                            continue
                        d = self.directive(argstr, k)
                        if d >= 0:
                            j = self.checkDot(argstr, d)
                            if j < 0:
                                self.BadSyntax(argstr, k, "expected statement or '}'")
                            continue
                        frame.pos = k
                        if self._custom_statement:
                            ret = self.statement(argstr, k)
                        else:
                            returning = False
                            stack.append(_ParseFrame(_FRAME_STATEMENT, k))
                        break

                else:  # state == 5: list ( ... ) / ($ ... ) item return
                    if ret < 0:
                        self.BadSyntax(
                            argstr, frame.pos, "expected item in list or ')'"
                        )
                    frame.aux.append(self._store.intern(frame.aux3[0]))
                    k = self.skipSpace(argstr, ret)
                    if k < 0:
                        self.BadSyntax(argstr, k, "needed ')', found end.")
                    if argstr[k] == ")":
                        frame.res.append(frame.aux2(frame.aux, self._context))
                        ret = k + 1
                        stack.pop()
                        if not stack:
                            return ret
                        continue
                    list_item = []
                    frame.aux3 = list_item
                    frame.pos = k
                    if self._custom_item:
                        ret = self.item(argstr, k, list_item)
                    else:
                        returning = False
                        stack.append(_ParseFrame(_FRAME_PATH, k, list_item))

    def uriOf(self, sym: Union[Identifier, tuple[str, str]]) -> str:
        if isinstance(sym, tuple):
            return sym[1]  # old system for --pipe
        # return sym.uriref()  # cwm api
        return sym

    def strconst(self, argstr: str, i: int, delim: str) -> tuple[int, str]:
        """parse an N3 string constant delimited by delim.
        return index, val
        """
        delim1 = delim[0]
        delim2, delim3, delim4, delim5 = delim1 * 2, delim1 * 3, delim1 * 4, delim1 * 5

        j = i
        ustr = ""  # Empty unicode string
        startline = self.lines  # Remember where for error messages
        len_argstr = len(argstr)
        while j < len_argstr:
            if argstr[j] == delim1:
                if delim == delim1:  # done when delim is " or '
                    i = j + 1
                    return i, ustr
                if (
                    delim == delim3
                ):  # done when delim is """ or ''' and, respectively ...
                    if argstr[j : j + 5] == delim5:  # ... we have "" or '' before
                        i = j + 5
                        ustr += delim2
                        return i, ustr
                    if argstr[j : j + 4] == delim4:  # ... we have " or ' before
                        i = j + 4
                        ustr += delim1
                        return i, ustr
                    if argstr[j : j + 3] == delim3:  # current " or ' is part of delim
                        i = j + 3
                        return i, ustr

                    # we are inside of the string and current char is " or '
                    j += 1
                    ustr += delim1
                    continue

            m = interesting.search(argstr, j)  # was argstr[j:].
            # Note for pos param to work, MUST be compiled  ... re bug?
            if not m:
                # Ran off the end of the input without finding a closing quote:
                # the string literal is unterminated. Raise BadSyntax rather
                # than asserting, since an assert is the wrong error type for
                # malformed input and is skipped entirely under `python -O`.
                self.BadSyntax(argstr, j, "unterminated string literal")

            i = m.start()
            try:
                ustr += argstr[j:i]
            except UnicodeError:
                err = ""
                for c in argstr[j:i]:
                    err = err + (" %02x" % ord(c))
                streason = sys.exc_info()[1].__str__()
                raise BadSyntax(
                    self._thisDoc,
                    startline,
                    argstr,
                    j,
                    "Unicode error appending characters"
                    + " %s to string, because\n\t%s" % (err, streason),
                )

            # print "@@@ i = ",i, " j=",j, "m.end=", m.end()

            ch = argstr[i]
            if ch == delim1:
                j = i
                continue
            elif ch in {'"', "'"} and ch != delim1:
                ustr += ch
                j = i + 1
                continue
            elif ch in {"\r", "\n"}:
                if delim == delim1:
                    raise BadSyntax(
                        self._thisDoc,
                        startline,
                        argstr,
                        i,
                        "newline found in string literal",
                    )
                self.lines += 1
                ustr += ch
                j = i + 1
                self.startOfLine = j

            elif ch == "\\":
                j = i + 1
                if j >= len(argstr):
                    raise BadSyntax(
                        self._thisDoc,
                        startline,
                        argstr,
                        i,
                        "unterminated string literal (2)",
                    )
                ch = argstr[j]
                k = "abfrtvn\\\"'".find(ch)
                if k >= 0:
                    uch = "\a\b\f\r\t\v\n\\\"'"[k]
                    ustr += uch
                    j += 1
                elif ch == "u":
                    j, ch = self.uEscape(argstr, j + 1, startline)
                    ustr += ch
                elif ch == "U":
                    j, ch = self.UEscape(argstr, j + 1, startline)
                    ustr += ch
                else:
                    self.BadSyntax(argstr, i, "bad escape")

        self.BadSyntax(argstr, i, "unterminated string literal")

    def _unicodeEscape(
        self,
        argstr: str,
        i: int,
        startline: int,
        reg: Pattern[str],
        n: int,
        prefix: str,
    ) -> tuple[int, str]:
        if len(argstr) < i + n:
            raise BadSyntax(
                self._thisDoc, startline, argstr, i, "unterminated string literal(3)"
            )
        try:
            return i + n, reg.sub(unicodeExpand, "\\" + prefix + argstr[i : i + n])
        except Exception:
            raise BadSyntax(
                self._thisDoc,
                startline,
                argstr,
                i,
                "bad string literal hex escape: " + argstr[i : i + n],
            )

    def uEscape(self, argstr: str, i: int, startline: int) -> tuple[int, str]:
        return self._unicodeEscape(argstr, i, startline, unicodeEscape4, 4, "u")

    def UEscape(self, argstr: str, i: int, startline: int) -> tuple[int, str]:
        return self._unicodeEscape(argstr, i, startline, unicodeEscape8, 8, "U")

    def BadSyntax(self, argstr: str, i: int, msg: str) -> NoReturn:
        raise BadSyntax(self._thisDoc, self.lines, argstr, i, msg)


# If we are going to do operators then they should generate
# [  is  operator:plus  of (  \1  \2 ) ]


class BadSyntax(SyntaxError):  # noqa: N818
    def __init__(self, uri: str, lines: int, argstr: str, i: int, why: str):
        self._str = argstr.encode("utf-8")  # Better go back to strings for errors
        self._i = i
        self._why = why
        self.lines = lines
        self._uri = uri
        # SyntaxError tracebacks read msg. Without it they report
        # "<no detail available>" instead of this diagnostic.
        self.msg = str(self)

    def __str__(self) -> str:
        argstr = self._str
        i = self._i
        st = 0
        if i > 60:
            pre = "..."
            st = i - 60
        else:
            pre = ""
        if len(argstr) - i > 60:
            post = "..."
        else:
            post = ""

        # type error: On Python 3 formatting "b'abc'" with "%s" produces "b'abc'", not "abc"; use "%r" if this is desired behavior
        return (
            'at line %i of <%s>:\nBad syntax (%s) at ^ in:\n"%s%s^%s%s"'
            % (
                self.lines + 1,  # type: ignore[str-bytes-safe]
                self._uri,
                self._why,
                pre,
                argstr[st:i],
                argstr[i : i + 60],
                post,
            )
        )

    @property
    def message(self) -> str:
        return str(self)


###############################################################################
class Formula:
    number = 0

    def __init__(self, parent: Graph):
        self.uuid = uuid4().hex
        self.counter = 0
        Formula.number += 1
        self.number = Formula.number
        self.existentials: dict[str, BNode] = {}
        self.universals: dict[str, BNode] = {}

        self.quotedgraph = QuotedGraph(store=parent.store, identifier=self.id())

    def __str__(self) -> str:
        return "_:Formula%s" % self.number

    def id(self) -> BNode:
        return BNode("_:Formula%s" % self.number)

    def newBlankNode(self, uri: str | None = None, why: Any | None = None) -> BNode:
        if uri is None:
            self.counter += 1
            bn = BNode("f%sb%s" % (self.uuid, self.counter))
        else:
            bn = BNode(uri.split("#").pop().replace("_", "b"))
        return bn

    def newUniversal(self, uri: str, why: Any | None = None) -> Variable:
        return Variable(uri.split("#").pop())

    def declareExistential(self, x: str) -> None:
        self.existentials[x] = self.newBlankNode()

    def close(self) -> QuotedGraph:
        return self.quotedgraph


r_hibyte = re.compile(r"([\x80-\xff])")


class RDFSink:
    def __init__(self, graph: Graph):
        self.rootFormula: Formula | None = None
        self.uuid = uuid4().hex
        self.counter = 0
        self.graph = graph

    def newFormula(self) -> Formula:
        fa = getattr(self.graph.store, "formula_aware", False)
        if not fa:
            raise ParserError(
                "Cannot create formula parser with non-formula-aware store."
            )
        f = Formula(self.graph)
        return f

    def newGraph(self, identifier: Identifier) -> Graph:
        # The store already has the parent bindings. Keep QName caches local to each graph.
        return Graph(self.graph.store, identifier, bind_namespaces="none")

    def newSymbol(self, *args: str) -> URIRef:
        return URIRef(args[0])

    def newBlankNode(
        self,
        arg: Formula | Graph | Any | None = None,
        uri: str | None = None,
        why: Callable[[], None] | None = None,
    ) -> BNode:
        if isinstance(arg, Formula):
            return arg.newBlankNode(uri)
        elif isinstance(arg, Graph) or arg is None:
            self.counter += 1
            bn = BNode("n%sb%s" % (self.uuid, self.counter))
        else:
            bn = BNode(str(arg[0]).split("#").pop().replace("_", "b"))
        return bn

    def newLiteral(self, s: str, dt: URIRef | None, lang: str | None) -> Literal:
        if dt:
            return Literal(s, datatype=dt)
        else:
            return Literal(s, lang=lang)

    def newList(self, n: list[Any], f: Formula | None) -> IdentifiedNode:
        nil = self.newSymbol("http://www.w3.org/1999/02/22-rdf-syntax-ns#nil")
        if not n:
            return nil

        first = self.newSymbol("http://www.w3.org/1999/02/22-rdf-syntax-ns#first")
        rest = self.newSymbol("http://www.w3.org/1999/02/22-rdf-syntax-ns#rest")
        af = a = self.newBlankNode(f)

        for ne in n[:-1]:
            self.makeStatement((f, first, a, ne))
            an = self.newBlankNode(f)
            self.makeStatement((f, rest, a, an))
            a = an
        self.makeStatement((f, first, a, n[-1]))
        self.makeStatement((f, rest, a, nil))
        return af

    def newSet(self, *args: _AnyT) -> set[_AnyT]:
        return set(args)

    def setDefaultNamespace(self, *args: bytes) -> str:
        return ":".join(repr(n) for n in args)

    def makeStatement(
        self,
        quadruple: tuple[Formula | Graph | None, Node, Node, Node],
        why: Any | None = None,
    ) -> None:
        f, p, s, o = quadruple

        if hasattr(p, "formula"):
            raise ParserError("Formula used as predicate")

        # type error: Argument 1 to "normalise" of "RDFSink" has incompatible type "Union[Formula, Graph, None]"; expected "Optional[Formula]"
        s = self.normalise(f, s)  # type: ignore[arg-type]
        p = self.normalise(f, p)  # type: ignore[arg-type]
        o = self.normalise(f, o)  # type: ignore[arg-type]

        if f == self.rootFormula:
            # print s, p, o, '.'
            self.graph.add((s, p, o))
        elif isinstance(f, Formula):
            f.quotedgraph.add((s, p, o))
        else:
            # type error: Item "None" of "Optional[Graph]" has no attribute "add"
            f.add((s, p, o))  # type: ignore[union-attr]

        # return str(quadruple)

    def normalise(
        self,
        f: Optional[Formula],
        n: Union[tuple[int, str], bool, int, Decimal, sfloat, _AnyT],
    ) -> Union[URIRef, Literal, BNode, _AnyT]:
        if isinstance(n, tuple):
            return URIRef(str(n[1]))

        if isinstance(n, bool):
            s = Literal(str(n).lower(), datatype=BOOLEAN_DATATYPE)
            return s

        if isinstance(n, int) or isinstance(n, long_type):
            s = Literal(str(n), datatype=INTEGER_DATATYPE)
            return s

        if isinstance(n, Decimal):
            value = str(n)
            if value == "-0":
                value = "0"
            s = Literal(value, datatype=DECIMAL_DATATYPE)
            return s

        if isinstance(n, sfloat):
            s = Literal(str(n), datatype=DOUBLE_DATATYPE)
            return s

        if isinstance(f, Formula):
            if n in f.existentials:
                if TYPE_CHECKING:
                    assert isinstance(n, URIRef)
                return f.existentials[n]

        # if isinstance(n, Var):
        #    if f.universals.has_key(n):
        #       return f.universals[n]
        #    f.universals[n] = f.newBlankNode()
        #    return f.universals[n]
        # type error: Incompatible return value type (got "Union[int, _AnyT]", expected "Union[URIRef, Literal, BNode, _AnyT]")  [return-value]
        return n

    def intern(self, something: _AnyT) -> _AnyT:
        return something

    def bind(self, pfx, uri) -> None:
        pass  # print pfx, ':', uri

    def startDoc(self, formula: Formula | None) -> None:
        self.rootFormula = formula

    def endDoc(self, formula: Formula | None) -> None:
        pass


###################################################
#
#  Utilities
#


def hexify(ustr: str) -> bytes:
    """Use URL encoding to return an ASCII string
    corresponding to the given UTF8 string

    ```python
    >>> hexify("http://example/a b")
    b'http://example/a%20b'

    ```
    """
    # s1=ustr.encode('utf-8')
    s = ""
    for ch in ustr:  # .encode('utf-8'):
        if ord(ch) > 126 or ord(ch) < 33:
            ch = "%%%02X" % ord(ch)
        else:
            ch = "%c" % ord(ch)
        s = s + ch
    return s.encode("latin-1")


class TurtleParser(Parser):
    """An RDFLib parser for Turtle

    See http://www.w3.org/TR/turtle/
    """

    def __init__(self):
        pass

    def parse(
        self,
        source: InputSource,
        graph: Graph,
        encoding: str | None = "utf-8",
        turtle: bool = True,
    ) -> None:
        if encoding not in [None, "utf-8"]:
            raise ParserError(
                "N3/Turtle files are always utf-8 encoded, I was passed: %s" % encoding
            )

        sink = RDFSink(graph)

        baseURI = graph.absolutize(source.getPublicId() or source.getSystemId() or "")
        p = SinkParser(sink, baseURI=baseURI, turtle=turtle)
        # N3 parser prefers str stream
        stream: Reader[str] | Reader[bytes] | None = cast(
            "Reader[str]", source.getCharacterStream()
        )
        if not stream:
            stream = cast("Reader[bytes]", source.getByteStream())
        if not stream:
            raise Exception("No valid stream available for parsing.")
        p.loadStream(stream)

        for prefix, namespace in p._bindings.items():
            graph.bind(prefix, namespace)


class N3Parser(TurtleParser):
    """An RDFLib parser for Notation3

    See http://www.w3.org/DesignIssues/Notation3.html
    """

    def __init__(self):
        pass

    # type error: Signature of "parse" incompatible with supertype "TurtleParser"
    def parse(  # type: ignore[override]
        self, source: InputSource, graph: Graph, encoding: str | None = "utf-8"
    ) -> None:
        # we're currently being handed a Graph, not a ConjunctiveGraph
        # context-aware is this implied by formula_aware
        ca = getattr(graph.store, "context_aware", False)
        fa = getattr(graph.store, "formula_aware", False)
        if not ca:
            raise ParserError("Cannot parse N3 into non-context-aware store.")
        elif not fa:
            raise ParserError("Cannot parse N3 into non-formula-aware store.")

        conj_graph = Dataset(store=graph.store)
        conj_graph.default_graph = graph  # TODO: CG __init__ should have a
        # default_graph arg
        # TODO: update N3Processor so that it can use conj_graph as the sink
        conj_graph.namespace_manager = graph.namespace_manager

        TurtleParser.parse(self, source, conj_graph, encoding, turtle=False)
