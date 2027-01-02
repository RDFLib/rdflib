"""
This parser will interpret a JSON-LD document as an RDF Graph. See http://json-ld.org/

Example:
    ```python
    >>> from rdflib import Graph, URIRef, Literal
    >>> test_json = '''
    ... {
    ...     "@context": {
    ...         "dc": "http://purl.org/dc/terms/",
    ...         "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    ...         "rdfs": "http://www.w3.org/2000/01/rdf-schema#"
    ...     },
    ...     "@id": "http://example.org/about",
    ...     "dc:title": {
    ...         "@language": "en",
    ...         "@value": "Someone's Homepage"
    ...     }
    ... }
    ... '''
    >>> g = Graph().parse(data=test_json, format='json-ld')
    >>> list(g) == [(URIRef('http://example.org/about'),
    ...     URIRef('http://purl.org/dc/terms/title'),
    ...     Literal("Someone's Homepage", lang='en'))]
    True

    ```
"""

# From: https://github.com/RDFLib/rdflib-jsonld/blob/feature/json-ld-1.1/rdflib_jsonld/parser.py

# NOTE: This code reads the entire JSON object into memory before parsing, but
# we should consider streaming the input to deal with arbitrarily large graphs.
from __future__ import annotations

import math
import re
import secrets
import warnings
from collections.abc import Iterable, Iterator
from decimal import Decimal
from json.encoder import encode_basestring
from typing import TYPE_CHECKING, Any, Optional, Union

import rdflib.parser
from rdflib.graph import Dataset, Graph
from rdflib.namespace import RDF, XSD
from rdflib.parser import InputSource, URLInputSource
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef, _float_lexical

from ..shared.jsonld.context import NODE_KEYS, UNDEF, Context, Term
from ..shared.jsonld.errors import JSONLDException
from ..shared.jsonld.keys import (
    BASE,
    CONTAINER,
    CONTEXT,
    DIRECTION,
    GRAPH,
    ID,
    INCLUDED,
    INDEX,
    JSON,
    LANG,
    LIST,
    NEST,
    NONE,
    REV,
    SET,
    TYPE,
    VALUE,
    VOCAB,
)
from ..shared.jsonld.util import (
    VOCAB_DELIMS,
    context_from_urlinputsource,
    json,
    number_datatype,
    source_to_json,
)

__all__ = ["JsonLDParser", "to_rdf"]

TYPE_TERM = Term(str(RDF.type), TYPE, VOCAB)

# JSON-LD 1.0 reserves only its actual keywords.
_KEYWORDS_1_0 = {
    BASE,
    CONTAINER,
    CONTEXT,
    GRAPH,
    ID,
    INDEX,
    LANG,
    LIST,
    REV,
    SET,
    TYPE,
    VALUE,
    VOCAB,
}

# JSON-LD 1.1 reserves any string with the form of a keyword: "@" followed by ASCII letters.
_KEYWORD_FORM = re.compile(r"@[a-zA-Z]+")

ALLOW_LISTS_OF_LISTS = True  # NOTE: Not allowed in JSON-LD 1.0


def _number_literal(value: int | float) -> Literal:
    """Return the literal for a JSON number without a datatype.

    The datatype follows the value, not the Python type: `1.0` is the
    integer 1 (see `number_datatype`).
    """
    if number_datatype(value) == XSD.integer:
        return Literal(int(value))
    return Literal(_double_lexical(value), datatype=XSD.double)


def _double_lexical(value: int | float) -> str:
    """Return the canonical lexical form of `xsd:double` JSON-LD gives a number.

    Data Round Tripping (JSON-LD 1.1 Processing Algorithms and API, section
    8.6) rounds the mantissa to 15 digits after the decimal point, and
    writes it with one non-zero digit before the point, at least one after
    it and no trailing zeros, and the exponent without a plus sign or
    leading zeros: 2.5 is `2.5E0`, 0.1 is `1.0E-1` and 10^21 is `1.0E21`.
    The form matters under a datatype whose value is not a double, such as
    `xsd:string`: under `xsd:double` itself, Literal normalizes it. As in
    pyld, the rounding takes the largest doubles beyond the range of a
    double, so they read back as `INF`.
    """
    try:
        value = float(value)
    except OverflowError:
        # An integer beyond the range of a double, which a JavaScript reader
        # would also read as infinity.
        return "INF" if value > 0 else "-INF"
    if not math.isfinite(value):
        return _float_lexical(value)
    mantissa, exponent = f"{value:.15E}".split("E")
    mantissa = mantissa.rstrip("0")
    if mantissa.endswith("."):
        mantissa += "0"
    return f"{mantissa}E{int(exponent)}"


def _typed_literal(value: Any, datatype: str | None) -> Literal:
    """Return the literal for a JSON-LD value with a datatype.

    Object to RDF Conversion (JSON-LD 1.1 Processing Algorithms and API,
    section 8.2.2) turns a native value into a string before it applies the
    datatype: a boolean into `true` or `false` (step 9); a number with a
    non-zero fractional part or an absolute value of 10^21 or more, or any
    number under `xsd:double`, into the canonical form of an `xsd:double`
    (step 10, see `_double_lexical`); and any other number into an
    `xsd:integer` (step 11). The literal is built from that
    string, so its value follows the datatype: `1` under `xsd:float` is the
    float 1.0, not the integer 1.
    """
    if datatype is None:
        # The datatype did not expand to an IRI; keep the literal as before.
        return Literal(value)
    if isinstance(value, bool):
        return Literal("true" if value else "false", datatype=datatype)
    if isinstance(value, (int, float)):
        # context.expand() gives a str, and a URIRef never equals a str.
        if URIRef(datatype) == XSD.double or number_datatype(value) == XSD.double:
            lexical = _double_lexical(value)
        else:
            lexical = str(int(value))
        return Literal(lexical, datatype=datatype)
    return Literal(value, datatype=datatype)


def _ecmascript_number(value: int | float) -> str:
    """Write a number as ECMAScript's Number::toString does (ECMA-262, 7.1.12.1).

    JSON.parse reads every number as a double. repr gives the shortest digits
    that read back to it, which Number::toString also uses.
    """
    try:
        number = float(value)
    except OverflowError:
        number = math.inf  # as JSON.parse reads it
    if not math.isfinite(number):
        # JSON has no NaN or Infinity (RFC 8259, section 6).
        raise ValueError("a number in an rdf:JSON literal must be a finite double")
    if number == 0:
        return "0"
    text = repr(number).removesuffix(".0")
    if "e" not in text:
        return text
    digits = Decimal(text)
    return format(digits, "f" if 1e-6 <= abs(number) < 1e21 else "e")


class _JsonClose:
    __slots__ = ("bracket", "container")

    def __init__(self, bracket: str, container: Any) -> None:
        self.bracket = bracket
        self.container = container


def _json_key(key: Any) -> str:
    """Convert a Python dict key to its JSON member name like ``json.dumps``."""
    if isinstance(key, str):
        return key
    if key is None:
        return "null"
    if isinstance(key, bool):
        return "true" if key else "false"
    if isinstance(key, (int, float)):
        return json.dumps(key)
    raise TypeError(
        f"keys must be str, int, float, bool or None, not {type(key).__name__}"
    )


def _json_lexical(value: Any) -> str:
    """Write a JSON value in the value space of rdf:JSON (JSON-LD 1.1, 10.2).

    Numbers take the form of ECMAScript's Number::toString, and keys are
    sorted by UTF-16 code unit, as ECMAScript compares strings and RFC 8785
    sorts them.
    """

    encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))

    def plain(item: Any) -> bool:
        return (
            item is None
            or type(item) in (str, bool)
            or (type(item) is int and -(2**53) <= item <= 2**53)
        )

    def pending(item: Any) -> Any:
        # Strings on the stack contain JSON text, including punctuation.
        if isinstance(item, str):
            return encode_basestring(item)
        if item is None:
            return "null"
        if item is True:
            return "true"
        if item is False:
            return "false"
        if type(item) is int and -(2**53) <= item <= 2**53:
            return str(item)
        if isinstance(item, (int, float)):
            return _ecmascript_number(item)
        return item

    # A stack, not recursion, so any depth that json.loads reads can be written.
    stack: list[Any] = [pending(value)]
    parts: list[str] = []
    open_containers: set[int] = set()
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, _JsonClose):
            parts.append(item.bracket)
            open_containers.remove(id(item.container))
        elif isinstance(item, (dict, list, tuple)) and id(item) in open_containers:
            raise ValueError("Circular reference detected")
        elif isinstance(item, dict):
            members = sorted(
                ((_json_key(k), v) for k, v in item.items()),
                key=lambda kv: kv[0].encode("utf-16-be", "surrogatepass"),
            )
            open_containers.add(id(item))
            stack.append(_JsonClose("}", item))
            for i in range(len(members) - 1, -1, -1):
                k, v = members[i]
                stack.extend(
                    (pending(v), ("," if i else "") + encode_basestring(k) + ":")
                )
            parts.append("{")
        elif isinstance(item, (list, tuple)):
            # Encode a flat array in bulk when every value already has its
            # canonical spelling. Larger integers may need binary64 rounding.
            if all(map(plain, item)):
                parts.append(encoder.encode(item))
                continue
            open_containers.add(id(item))
            stack.append(_JsonClose("]", item))
            for i in range(len(item) - 1, -1, -1):
                stack.extend((pending(item[i]), "," if i else ""))
            parts.append("[")
        else:
            parts.append(encoder.encode(item))
    text = "".join(parts)
    # JSON.stringify escapes lone surrogate code units. A direct Python
    # input can contain these even when the JSON reader rejects them.
    if not text.isascii():
        return text.encode("utf-8", "backslashreplace").decode("utf-8")
    return text


class _ContextAwareGraph(Graph):
    """Context-aware graph view used while parsing JSON-LD into a Graph sink."""

    def __init__(self, sink: Graph):
        super().__init__(
            store=sink.store,
            identifier=sink.identifier,
            namespace_manager=sink.namespace_manager,
        )
        assert self.store.context_aware, (
            "JSON-LD named graphs require a context-aware store."
        )
        self.context_aware = True
        self.default_union = True
        self._default_context = Graph(
            store=self.store,
            identifier=sink.identifier,
            namespace_manager=self.namespace_manager,
        )

    @property
    def default_context(self) -> Graph:
        return self._default_context

    def get_context(
        self,
        identifier: Optional[Union[IdentifiedNode, str]],
        quoted: bool = False,
        base: Optional[str] = None,
    ) -> Graph:
        return Graph(
            store=self.store,
            identifier=identifier,
            namespace_manager=self.namespace_manager,
            base=base,
        )


class JsonLDParser(rdflib.parser.Parser):
    def __init__(self):
        super(JsonLDParser, self).__init__()

    def parse(
        self,
        source: InputSource,
        sink: Graph,
        version: float = 1.1,
        skolemize: bool = False,
        encoding: str | None = "utf-8",
        base: str | None = None,
        context: list[dict[str, Any] | str | None] | dict[str, Any] | str | None = None,
        generalized_rdf: bool | None = False,
        extract_all_scripts: bool | None = False,
        **kwargs: Any,
    ) -> None:
        """Parse JSON-LD from a source document.

        The source document can be JSON or HTML with embedded JSON script
        elements (type attribute = `application/ld+json`). To process as HTML
        `source.content_type` must be set to "text/html" or
        `application/xhtml+xml.

        Args:
            source: InputSource with JSON-formatted data (JSON or HTML)
            sink: Graph to receive the parsed triples
            version: parse as JSON-LD version, defaults to 1.1
            skolemize: whether to skolemize blank nodes, defaults to False
            encoding: character encoding of the JSON (should be "utf-8"
            base: JSON-LD [Base IRI](https://www.w3.org/TR/json-ld/#base-iri), defaults to None
            context: JSON-LD [Context](https://www.w3.org/TR/json-ld/#the-context), defaults to None
            generalized_rdf: parse as [Generalized RDF](https://www.w3.org/TR/json-ld/#relationship-to-rdf), defaults to False
            extract_all_scripts: if source is an HTML document then extract
                script element). This is ignored if `source.system_id` contains
                a fragment identifier, in which case only the script element with
                matching id attribute is extracted.
        """
        if encoding not in ("utf-8", "utf-16"):
            warnings.warn(
                "JSON should be encoded as unicode. Given encoding was: %s" % encoding
            )

        if not base:
            base = sink.absolutize(source.getPublicId() or source.getSystemId() or "")

        context_data = context
        if not context_data and hasattr(source, "url") and hasattr(source, "links"):
            if TYPE_CHECKING:
                assert isinstance(source, URLInputSource)
            context_data = context_from_urlinputsource(source)

        try:
            version = float(version)
        except ValueError:
            version = 1.1

        # Get the optional fragment identifier
        if (_fragment_id := source.getSystemId()) is None:
            fragment_id = None
        else:
            fragment_id = URIRef(_fragment_id).fragment

        data, html_base = source_to_json(source, fragment_id, extract_all_scripts)
        if html_base is not None:
            base = URIRef(html_base, base=base)

        # Graph.parse passes a non-context-aware Graph sink to parsers. JSON-LD
        # needs a context-aware view to preserve named graphs, but Dataset would
        # additionally require a graph-aware store. Use a minimal internal view
        # that preserves the existing context-aware store contract.
        context_sink: Graph
        if not sink.context_aware:
            context_sink = _ContextAwareGraph(sink)
        else:
            context_sink = sink

        to_rdf(
            data,
            context_sink,
            base,
            context_data,
            version,
            bool(generalized_rdf),
            skolemize=skolemize,
        )


def to_rdf(
    data: Any,
    dataset: Graph,
    base: str | None = None,
    context_data: (
        list[dict[str, Any] | str | None] | dict[str, Any] | str | None
    ) = None,
    version: float | None = None,
    generalized_rdf: bool = False,
    allow_lists_of_lists: bool | None = None,
    skolemize: bool = False,
):
    # TODO: docstring w. args and return value
    context = Context(base=base, version=version)
    if context_data:
        context = context.subcontext(context_data)
    parser = Parser(
        generalized_rdf=generalized_rdf,
        allow_lists_of_lists=allow_lists_of_lists,
        skolemize=skolemize,
    )
    return parser.parse(data, context, dataset)


# An expanded item retains the contexts before and after type scoping,
# the value coercion, and the value. A list value contains expanded items.
_Expanded = tuple[Context, Context, Term | None, Any]


class _ExpandedList:
    """Distinguish a list object from an array of values during expansion."""

    def __init__(self, members: Iterable[_Expanded]):
        self.members = members


class _PropertyScope:
    """Share a property context across adjacent array items (Expansion steps 4, 8)."""

    def __init__(self, term: Term):
        self.term = term
        self.contexts: dict[Context, Context] = {}

    def apply(self, context: Context) -> Context:
        if context not in self.contexts:
            self.contexts[context] = context.get_context_for_term(self.term)
        return self.contexts[context]


class Parser:
    def __init__(
        self,
        generalized_rdf: bool = False,
        allow_lists_of_lists: bool | None = None,
        skolemize: bool = False,
    ):
        self.skolemize = skolemize
        self.generalized_rdf = generalized_rdf
        self.allow_lists_of_lists = (
            allow_lists_of_lists
            if allow_lists_of_lists is not None
            else ALLOW_LISTS_OF_LISTS
        )
        self.invalid_uri_to_bnode: dict[str, BNode] = {}
        self.bnodes: dict[str, BNode] = {}

    def parse(self, data: Any, context: Context, dataset: Graph) -> Graph:
        topcontext = False
        resources: Union[dict[str, Any], list[Any]]
        if isinstance(data, list):
            resources = data
        elif isinstance(data, dict):
            local_context = data.get(CONTEXT)
            if local_context:
                # Preserve the previous context for Expansion step 7.
                context = context.subcontext([])
                context.load(local_context, context.base)
                topcontext = True
            resources = data
            # type error: Subclass of "dict[str, Any]" and "list[Any]" cannot exist: would have incompatible method signatures
            if not isinstance(resources, list):  # type: ignore[unreachable]
                resources = [resources]

        if context.vocab:
            dataset.bind(None, context.vocab)
        for name, term in context.terms.items():
            if term.id and term.id.endswith(VOCAB_DELIMS):
                dataset.bind(name, term.id)

        if isinstance(dataset, Dataset):
            graph = dataset.default_graph
        elif dataset.context_aware:
            # type error: "Graph" has no attribute "default_context"
            graph = dataset.default_context  # type: ignore[attr-defined]
        else:
            graph = dataset

        for node in resources:
            self._add_to_graph(dataset, graph, context, node, topcontext)

        return graph

    def _add_to_graph(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        node: Any,
        topcontext: bool = False,
    ) -> Optional[Node]:
        if not isinstance(node, dict):
            # type error: Return value expected
            return  # type: ignore[return-value]

        _, context = self._node_context(context, node, topcontext)
        if not node.keys().isdisjoint(context.get_keys(VALUE)):
            return None
        return self._add_node(dataset, graph, context, node)

    def _add_node(
        self, dataset: Graph, graph: Graph, context: Context, node: dict[str, Any]
    ) -> Optional[Node]:
        """Add a node with its local and type-scoped contexts already applied."""
        id_context = context
        id_val = context.get_id(node)

        # The ID search and property expansion visit the same @nest terms.
        # Reuse their scoped contexts only within this node.
        nested_contexts: dict[tuple[Context, str], Context] = {}
        if id_val is None:
            nested_id = self._get_nested_id(context, node, nested_contexts)
            if nested_id is not None:
                id_context, id_val = nested_id

        if isinstance(id_val, str):
            subj = self._to_rdf_id(id_context, id_val)
        else:
            subj = BNode()
            if self.skolemize:
                subj = subj.skolemize()

        if subj is None:
            return None

        self._add_node_properties(
            dataset, graph, context, subj, node, nested_contexts, no_id=id_val is None
        )
        return subj

    def _add_node_properties(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        subj: Node,
        node: dict[str, Any],
        nested_contexts: dict[tuple[Context, str], Context],
        no_id: bool,
    ) -> None:
        for key, obj in node.items():
            if key == CONTEXT or key in context.get_keys(ID):
                continue

            if key == REV or key in context.get_keys(REV):
                # Only propagating contexts apply inside the @reverse map
                # (JSON-LD 1.1 Expansion steps 13.4.13.2 and 7).
                reverse_context = context
                if context.propagate is False and context.parent is not None:
                    reverse_context = context.parent
                for rkey, robj in obj.items():
                    self._key_to_graph(
                        dataset,
                        graph,
                        reverse_context,
                        subj,
                        rkey,
                        robj,
                        nested_contexts,
                        reverse=True,
                        no_id=no_id,
                    )
            else:
                self._key_to_graph(
                    dataset,
                    graph,
                    context,
                    subj,
                    key,
                    obj,
                    nested_contexts,
                    no_id=no_id,
                )

    def _get_nested_id(
        self,
        context: Context,
        node: dict[str, Any],
        nested_contexts: dict[tuple[Context, str], Context],
    ) -> tuple[Context, str] | None:
        for key, obj in node.items():
            if context.version >= 1.1 and key in context.get_keys(NEST):
                term = context.terms.get(key)
                if term and term.id is None:
                    continue
                subcontext = context.get_context_for_term(term)
                nested_contexts[context, key] = subcontext
                objs = obj if isinstance(obj, list) else [obj]
                for obj in objs:
                    if not isinstance(obj, dict):
                        continue
                    id_val = subcontext.get_id(obj)
                    if isinstance(id_val, str):
                        return subcontext, id_val
                    nested_id = self._get_nested_id(subcontext, obj, nested_contexts)
                    if nested_id is not None:
                        return nested_id
        return None

    def _key_to_graph(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        subj: Node,
        key: str,
        obj: Any,
        nested_contexts: dict[tuple[Context, str], Context],
        reverse: bool = False,
        no_id: bool = False,
    ) -> None:
        if isinstance(obj, list):
            obj_nodes = obj
        else:
            obj_nodes = [obj]

        from_map = False
        term = context.terms.get(key)
        if term:
            term_id = term.id
            if term.type == JSON:
                obj_nodes = [self._to_typed_json_value(obj)]
            elif LIST not in term.container and isinstance(obj, dict):
                obj_nodes = self._parse_container(context, term, obj)
                # Expansion 13.8.3.5 keeps the active context for index and
                # id map entries. Type maps use the previous context first.
                from_map = INDEX in term.container or (
                    context.version >= 1.1 and ID in term.container
                )
        else:
            term_id = None

        if TYPE in (key, term_id):
            term = TYPE_TERM

        if GRAPH in (key, term_id):
            if dataset.context_aware and not no_id:
                # type error: "Graph" has no attribute "get_context"
                subgraph = dataset.get_context(subj)  # type: ignore[attr-defined]
            else:
                subgraph = graph
            for onode in obj_nodes:
                self._add_to_graph(dataset, subgraph, context, onode)
            return

        if SET in (key, term_id):
            for onode in obj_nodes:
                self._add_to_graph(dataset, graph, context, onode)
            return

        if INCLUDED in (key, term_id):
            for onode in obj_nodes:
                self._add_to_graph(dataset, graph, context, onode)
            return

        if context.version >= 1.1 and key in context.get_keys(NEST):
            term = context.terms.get(key)
            if term and term.id is None:
                return
            # JSON-LD 1.1 Expansion step 14: a @nest value is expanded in the
            # active context of its containing node, with the nesting term's
            # property-scoped context layered on top if it has one. The
            # containing node's type-scoped context is already active here;
            # get_context_for_term applies the nesting term's scoped context.
            subcontext = nested_contexts.get((context, key))
            if subcontext is None:
                subcontext = context.get_context_for_term(term)
            objs = obj if isinstance(obj, list) else [obj]
            for obj in objs:
                if not isinstance(obj, dict):
                    continue
                self._add_node_properties(
                    dataset, graph, subcontext, subj, obj, nested_contexts, no_id
                )
            return

        pred_uri = term.id if term else context.expand(key)

        if not pred_uri:
            return

        if term and term.reverse:
            reverse = not reverse

        pred: IdentifiedNode
        bid = self._get_bnodeid(pred_uri)
        if bid:
            if not self.generalized_rdf:
                return
            pred = self._to_bnode(bid)
        else:
            pred = URIRef(pred_uri)

        items: Iterable[_Expanded]
        if term and LIST in term.container:
            # Expand the value before wrapping it, unless it is already a list
            # (Expansion steps 13.10–11). Null and an empty array differ here.
            value = obj_nodes[0] if term.type == JSON else obj
            result = self._expand_value(context, key, term, value)
            if result is None:
                return
            if isinstance(result, tuple) and isinstance(result[3], _ExpandedList):
                items = [result]
            else:
                members = [result] if isinstance(result, tuple) else result
                items = [(context, context, term, _ExpandedList(members))]
        else:
            items = self._expand_array(context, key, term, obj_nodes, from_map)
        for item in items:
            obj = self._to_object(dataset, graph, *item)
            if obj is None:
                continue
            if reverse:
                graph.add((obj, pred, subj))
            else:
                graph.add((subj, pred, obj))

    @staticmethod
    def _is_vocab_keyword(context: Context, term: Term, value: Any) -> bool:
        if term.type != VOCAB or not isinstance(value, str):
            return False
        if context.version < 1.1:
            return value in _KEYWORDS_1_0
        return _KEYWORD_FORM.fullmatch(value) is not None

    def _parse_container(
        self, context: Context, term: Term, obj: dict[str, Any]
    ) -> list[Any]:
        if LANG in term.container:
            obj_nodes = []
            for lang, values in obj.items():
                if not isinstance(values, list):
                    values = [values]
                # A string under @none is a value object without a language,
                # so neither the default language nor term coercion applies.
                language = None if lang in context.get_keys(NONE) else lang
                for v in values:
                    if v is None:
                        continue
                    if not isinstance(v, str):
                        raise JSONLDException("invalid language map value")
                    obj_nodes.append((v, language))
            return obj_nodes

        v11 = context.version >= 1.1

        # Anonymous graph-map entries need an ID to keep their contents in
        # a named graph instead of the default graph.
        if v11 and GRAPH in term.container and ID in term.container:
            return [
                (
                    dict({ID: BNode().n3(), GRAPH: o})
                    if k in context.get_keys(NONE)
                    else dict({ID: k, GRAPH: o})
                    if isinstance(o, dict)
                    else o
                )
                for k, values in obj.items()
                for o in (values if isinstance(values, list) else [values])
                if o is not None
            ]

        elif v11 and GRAPH in term.container and INDEX in term.container:
            return [
                dict({ID: BNode().n3(), GRAPH: o})
                for values in obj.values()
                for o in (values if isinstance(values, list) else [values])
                if o is not None
            ]

        elif v11 and GRAPH in term.container:
            return [dict({GRAPH: obj})]

        elif v11 and ID in term.container:
            return [
                (
                    dict({ID: k}, **o)
                    if isinstance(o, dict) and k not in context.get_keys(NONE)
                    else o
                )
                for k, values in obj.items()
                for o in (values if isinstance(values, list) else [values])
            ]

        elif v11 and TYPE in term.container:
            return [
                (
                    self._add_type(
                        context,
                        (
                            {ID: context.expand(o) if term.type == VOCAB else o}
                            if isinstance(o, str)
                            else o
                        ),
                        k,
                    )
                    if isinstance(o, (dict, str)) and k not in context.get_keys(NONE)
                    else o
                )
                for k, values in obj.items()
                for o in (values if isinstance(values, list) else [values])
                if not self._is_vocab_keyword(context, term, o)
            ]

        elif INDEX in term.container:
            obj_nodes = []
            for key, nodes in obj.items():
                if not isinstance(nodes, list):
                    nodes = [nodes]
                for node in nodes:
                    if v11 and term.index and key not in context.get_keys(NONE):
                        if self._is_vocab_keyword(context, term, node):
                            continue
                        if not isinstance(node, dict):
                            node = {ID: node}
                        values = node.get(term.index, [])
                        if not isinstance(values, list):
                            values = [values]
                        values.append(key)
                        node[term.index] = values
                    obj_nodes.append(node)
            return obj_nodes

        return [obj]

    @staticmethod
    def _layer_context(context: Context, source: Any, propagate: bool) -> Context:
        # Context Processing steps 1–3 preserve an existing previous context
        # while adding definitions for the same node.
        if context.propagate:
            return context.subcontext(source, propagate=propagate)
        layer = context._subcontext(source, propagate=propagate)
        # A null in the source discards the previous context (step 5.1.2).
        if layer.parent is not None:
            layer.propagate = False
            layer.parent = context.parent
        return layer

    @classmethod
    def _node_context(
        cls,
        context: Context,
        node: dict[str, Any],
        topcontext: bool = False,
        scope: _PropertyScope | None = None,
        from_map: bool = False,
    ) -> tuple[Context, Context]:
        # Expansion step 7 precedes property, local and type scopes (8–11).
        # A node reference or value still uses the enclosing context.
        if (
            not context.propagate
            and context.parent is not None
            and not topcontext
            and not from_map
            and node.keys().isdisjoint(context.get_keys(VALUE))
            and not (len(node) == 1 and context.get_id(node) is not None)
        ):
            context = context.parent
        if scope:
            context = scope.apply(context)
        if not topcontext and CONTEXT in node:
            context = (
                cls._layer_context(context, node[CONTEXT], propagate=True)
                if node[CONTEXT] is not None
                else Context(base=context.doc_base, version=context.version)
            )
        source = context._type_context_source(node)
        if source is None:
            return context, context
        return context, cls._layer_context(context, source, propagate=False)

    @classmethod
    def _expands_to_null(
        cls, context: Context, obj: dict[str, Any], local_ctx: Context
    ) -> bool:
        """Whether expansion turns ``obj`` into null (Expansion steps 15.3, 18)."""
        if len(obj) == 1 and ID in obj:
            return False
        if not obj.keys().isdisjoint(context.get_keys(VALUE)):
            value = context.get_value(obj)
            return local_ctx.get_type(obj) not in local_ctx.get_keys(JSON) and (
                value is None or value == []
            )
        # Only a language-only object can still disappear (step 18).
        # Avoid repeatedly walking subtrees of ordinary nested list members.
        if obj.keys().isdisjoint(context.get_keys(LANG)):
            return False
        # Step 13.3 drops a key that is neither a keyword nor expands to an IRI;
        # step 13.4.9.1 drops @direction (and its aliases) in JSON-LD 1.0;
        # step 13.10 drops properties whose value expands to null (unless @type: @json).
        for k, v in obj.items():
            if k == CONTEXT:
                continue
            expanded = (
                k if k in NODE_KEYS or k in (INDEX, DIRECTION) else context.expand(k)
            )
            if not expanded:
                continue
            if expanded == DIRECTION and context.version < 1.1:
                continue
            term = context.terms.get(k)
            if expanded not in (VALUE, LANG, INDEX, DIRECTION) and not (
                term and term.type == JSON
            ):
                if v is None:
                    continue
                is_map_container = bool(
                    term
                    and isinstance(v, dict)
                    and (
                        LANG in term.container
                        or INDEX in term.container
                        or (
                            context.version >= 1.1
                            and (ID in term.container or TYPE in term.container)
                        )
                    )
                )
                if (
                    expanded not in NODE_KEYS
                    and not is_map_container
                    and isinstance(v, dict)
                    and cls._expand_value(context, k, term, v) is None
                ):
                    continue
            if expanded != LANG:
                return False
        return True

    @staticmethod
    def _add_type(context: Context, o: dict[str, Any], k: str) -> dict[str, Any]:
        otype = context.get_type(o) or []
        if otype and not isinstance(otype, list):
            otype = [otype]
        otype.append(k)
        o[TYPE] = otype
        return o

    def _to_object(
        self,
        dataset: Graph,
        graph: Graph,
        local_context: Context,
        context: Context,
        term: Term | None,
        node: Any,
    ) -> Optional[Node]:
        if isinstance(node, tuple):
            value, lang = node
            if lang and " " in lang:
                # type error: Return value expected
                return  # type: ignore[return-value]
            return Literal(value, lang=lang)

        if (
            isinstance(node, dict)
            and len(node) == 1
            and ID in node
            and isinstance(node[ID], str)
        ):
            return self._to_rdf_id(context, node[ID])

        if isinstance(node, _ExpandedList):
            objects = []
            for local, active, coercion, value in node.members:
                if not self.allow_lists_of_lists and isinstance(value, _ExpandedList):
                    continue
                # Node map generation drops keywords after list wrapping.
                if coercion and self._is_vocab_keyword(active, coercion, value):
                    continue
                objects.append(
                    self._to_object(dataset, graph, local, active, coercion, value)
                )
            return self._add_list(graph, objects)

        if not isinstance(node, dict):  # expand compacted value
            if term and term.type == JSON:
                node = self._to_typed_json_value(node)
            elif node is None:
                # type error: Return value expected
                return  # type: ignore[return-value]
            elif term and term.type == ID and isinstance(node, str):
                node = {ID: context.resolve(node)}
            elif term and term.type == VOCAB and isinstance(node, str):
                # IRI expansion returns a keyword as is and drops a
                # keyword-shaped string (JSON-LD 1.1 API, section 5.2.2,
                # steps 1 and 2); neither is an IRI, so no triple follows.
                if self._is_vocab_keyword(context, term, node):
                    return None
                node = {ID: context.expand(node) or context.resolve_iri(node)}
            elif term and term.type and term.type not in (ID, VOCAB, NONE):
                node = {TYPE: term.type, VALUE: node}
            else:
                if node is None:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                if isinstance(node, (int, float)) and not isinstance(node, bool):
                    return _number_literal(node)

                if term and not term.type and term.language is not UNDEF:
                    lang = term.language
                else:
                    lang = context.language
                return Literal(node, lang=lang)

            local_context, context = self._node_context(context, node)
        lang = context.get_language(node)
        datatype = not lang and local_context.get_type(node) or None
        value = context.get_value(node)
        if isinstance(datatype, str) and datatype in local_context.get_keys(JSON):
            node = self._to_typed_json_value(value)
            datatype = local_context.get_type(node)
            value = local_context.get_value(node)

        if lang or not node.keys().isdisjoint(context.get_keys(VALUE)):
            if value is None:
                return None
            if lang:
                if " " in lang:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                return Literal(value, lang=lang)
            elif datatype:
                return _typed_literal(value, local_context.expand(datatype))
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                return _number_literal(value)
            else:
                return Literal(value)
        else:
            return self._add_node(dataset, graph, context, node)

    def _to_rdf_id(self, context: Context, id_val: str) -> IdentifiedNode | None:
        bid = self._get_bnodeid(id_val)
        if bid:
            return self._to_bnode(bid)
        else:
            uri = context.resolve(id_val)
            if not self.generalized_rdf and ":" not in uri:
                return None
            node: IdentifiedNode = URIRef(uri)
            if not str(node):
                if id_val not in self.invalid_uri_to_bnode:
                    self.invalid_uri_to_bnode[id_val] = BNode(secrets.token_urlsafe(20))
                node = self.invalid_uri_to_bnode[id_val]
            return node

    def _to_bnode(self, bid: str) -> IdentifiedNode:
        if self.skolemize:
            # Skolem IRIs keep the label, as in the N-Triples family of parsers.
            return BNode(bid).skolemize()
        # Otherwise a label only has meaning inside the document that uses it.
        if bid not in self.bnodes:
            self.bnodes[bid] = BNode()
        return self.bnodes[bid]

    def _get_bnodeid(self, ref: str) -> str | None:
        if not ref.startswith("_:"):
            # type error: Return value expected
            return  # type: ignore[return-value]
        bid = ref.split("_:", 1)[-1]
        return bid or None

    def _add_list(self, graph: Graph, objects: Iterable[Node | None]) -> IdentifiedNode:
        """Write a collection from the RDF terms left after expansion."""
        head: IdentifiedNode = RDF.nil
        previous: IdentifiedNode | None = None
        for obj in objects:
            cell: IdentifiedNode = BNode().skolemize() if self.skolemize else BNode()
            if previous is None:
                head = cell
            else:
                graph.add((previous, RDF.rest, cell))
            # An expanded item without an RDF term still gets a cell
            # (List to RDF Conversion, 8.3.2 step 3.3).
            if obj is not None:
                graph.add((cell, RDF.first, obj))
            previous = cell
        if previous is not None:
            graph.add((previous, RDF.rest, RDF.nil))
        return head

    @classmethod
    def _expand_array(
        cls,
        context: Context,
        key: str,
        term: Term | None,
        values: list[Any],
        from_map: bool = False,
        scope: _PropertyScope | None = None,
    ) -> Iterator[_Expanded]:
        # Step 5.2 uses the original container for nested arrays. Apply the
        # property scope to each scalar or map, not to the array itself.
        if scope is None and term and term.context is not UNDEF:
            scope = _PropertyScope(term)
        # Flatten ordinary nested arrays iteratively. Yield each expanded
        # member immediately so its local context can be released.
        stack = [iter(values)]
        while stack:
            for value in stack[-1]:
                if scope is None and isinstance(value, str):
                    yield context, context, term, value
                    continue
                if isinstance(value, list) and not (term and LIST in term.container):
                    stack.append(iter(value))
                    break
                item = cls._expand_value(context, key, term, value, from_map, scope)
                if item is None:
                    continue
                if isinstance(item, tuple):
                    yield item
                elif term and LIST in term.container:
                    yield context, context, term, _ExpandedList(item)
                else:
                    yield from item
            else:
                stack.pop()

    @classmethod
    def _expand_value(
        cls,
        context: Context,
        key: str,
        term: Term | None,
        value: Any,
        from_map: bool = False,
        scope: _PropertyScope | None = None,
    ) -> _Expanded | Iterator[_Expanded] | None:
        """Expand one property value, keeping arrays distinct from list objects."""
        if value is None:
            return None
        if isinstance(value, list):
            return cls._expand_array(context, key, term, value, from_map, scope)
        if scope is None and term and term.context is not UNDEF:
            scope = _PropertyScope(term)
        if not isinstance(value, dict):
            if scope:
                context = scope.apply(context)
                term = context.terms.get(key)
            return context, context, term, value

        # A lone @value has no local or type scope. Keep it explicit so
        # scalar coercion and the default language do not apply.
        if scope is None and len(value) == 1 and VALUE in value:
            if value[VALUE] is None or value[VALUE] == []:
                return None
            return context, context, term, value

        local, active = cls._node_context(
            context, value, scope=scope, from_map=from_map
        )
        # Step 13.4 recurses with the same active property. Its definition may
        # have changed, and its scope applies again, even for a singleton.
        # @type has no term definition to look up.
        inner = term if term is TYPE_TERM else active.terms.get(key)
        if not value.keys().isdisjoint(active.get_keys(SET)):
            return cls._expand_value(active, key, inner, active.get_set(value))
        if not value.keys().isdisjoint(active.get_keys(LIST)):
            body = cls._expand_value(active, key, inner, active.get_list(value))
            members = [body] if isinstance(body, tuple) else body or ()
            return local, active, term, _ExpandedList(members)
        if cls._expands_to_null(active, value, local):
            return None
        return local, active, term, value

    @staticmethod
    def _to_typed_json_value(value: Any) -> dict[str, str]:
        return {
            TYPE: RDF.JSON,
            VALUE: _json_lexical(value),
        }
