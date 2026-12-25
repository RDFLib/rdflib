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
from collections.abc import Iterable
from decimal import Decimal
from json.encoder import encode_basestring
from typing import TYPE_CHECKING, Any, Optional, Union

import rdflib.parser
from rdflib.graph import Dataset, Graph
from rdflib.namespace import RDF, XSD
from rdflib.parser import InputSource, URLInputSource
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef, _float_lexical

from ..shared.jsonld.context import UNDEF, Context, Term
from ..shared.jsonld.errors import JSONLDException
from ..shared.jsonld.keys import (
    BASE,
    CONTAINER,
    CONTEXT,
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
        super().__init__(store=sink.store, identifier=sink.identifier)
        assert self.store.context_aware, (
            "JSON-LD named graphs require a context-aware store."
        )
        self.context_aware = True
        self.default_union = True
        self._default_context = Graph(
            store=self.store,
            identifier=sink.identifier,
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
        context.load(context_data)
    parser = Parser(
        generalized_rdf=generalized_rdf,
        allow_lists_of_lists=allow_lists_of_lists,
        skolemize=skolemize,
    )
    return parser.parse(data, context, dataset)


class _KeepScoped(dict[str, Any]):
    """A map that keeps the type-scoped contexts of the node holding it.

    Expansion (section 5.1.2) reverts them for a map (step 7), but not for a
    value of an @index map, expanded with true for from map (step 13.8.3.6),
    nor for a list object that an @list term makes of an array or other value
    (steps 5.2.2 and 13.11).
    """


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
                # A context that does not propagate keeps the active context
                # as its previous context (Context Processing, step 3).
                context = context.subcontext(local_context)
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
        node_context: Context | None = None,
        term: Term | None = None,
    ) -> Optional[Node]:
        if not isinstance(node, dict):
            # type error: Return value expected
            return  # type: ignore[return-value]

        # A node object is read without the type-scoped contexts of the node
        # that holds it, but a node reference, a map whose only entry is @id,
        # keeps them (Expansion Algorithm, section 5.1.2, step 7). The
        # document's own context is processed after this step (step 9).
        if not topcontext:
            context = self._map_context(context, node_context, term, node)

        if CONTEXT in node and not topcontext:
            local_context = node[CONTEXT]
            if local_context:
                context = context.subcontext(local_context)
            else:
                context = Context(base=context.doc_base, version=context.version)

        if any(k in node for k in context.get_keys(VALUE)):
            # type error: Return value expected
            return  # type: ignore[return-value]

        # The values of @type are read in the context before the contexts
        # they select (steps 10 and 13.4.4.4).
        type_context = context
        context = context.get_context_for_type(node)
        # The @reverse map is read like a node object inside: without the
        # type-scoped contexts that do not propagate (step 7).
        reverse_context = context.reverted()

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
            dataset,
            graph,
            context,
            type_context,
            reverse_context,
            subj,
            node,
            nested_contexts,
            no_id=id_val is None,
        )
        return subj

    def _add_node_properties(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        type_context: Context,
        reverse_context: Context,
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
            elif key in context.get_keys(TYPE):
                self._key_to_graph(
                    dataset,
                    graph,
                    type_context,
                    subj,
                    TYPE,
                    obj,
                    nested_contexts,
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
                    type_context=type_context,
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
        type_context: Context | None = None,
    ) -> None:
        if isinstance(obj, list):
            obj_nodes = obj
        else:
            obj_nodes = [obj]

        term = context.terms.get(key)
        if term:
            term_id = term.id
            if term.type == JSON:
                obj_nodes = [self._to_typed_json_value(obj)]
            elif LIST in term.container:
                # Expansion drops a null value (step 13.10) before it makes a list.
                if obj is None:
                    return
                nodes = self._expand_nested_list(obj_nodes)
                # A map reverts (step 7), but a list made of an array or other
                # value does not.
                obj_nodes = [nodes if isinstance(obj, dict) else _KeepScoped(nodes)]
            elif isinstance(obj, dict):
                obj_nodes = self._parse_container(context, term, obj)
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
            nest_type_context = (
                type_context
                if subcontext is context and type_context is not None
                else subcontext
            )
            nest_reverse_context = subcontext.reverted()
            objs = obj if isinstance(obj, list) else [obj]
            for obj in objs:
                if not isinstance(obj, dict):
                    continue
                self._add_node_properties(
                    dataset,
                    graph,
                    subcontext,
                    nest_type_context,
                    nest_reverse_context,
                    subj,
                    obj,
                    nested_contexts,
                    no_id,
                )
            return

        pred_uri = term.id if term else context.expand(key)

        node_context = context
        context = context.get_context_for_term(term)

        # Flatten deep nested lists, with the context of each value.
        def flatten(
            n: Iterable[Any], ctx: Context, node_ctx: Context
        ) -> list[tuple[Any, Context, Context]]:
            flattened = []
            for obj in n:
                obj_ctx, obj_node_ctx = ctx, node_ctx
                if isinstance(obj, dict):
                    map_ctx = self._map_context(ctx, node_ctx, term, obj)
                    objs = map_ctx.get_set(obj)
                    if objs is not None:
                        obj_ctx = obj_node_ctx = map_ctx
                        obj = objs
                if isinstance(obj, list):
                    flattened += flatten(obj, obj_ctx, obj_node_ctx)
                    continue
                flattened.append((obj, obj_ctx, obj_node_ctx))
            return flattened

        obj_values = flatten(obj_nodes, context, node_context)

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

        for obj_node, obj_context, obj_node_context in obj_values:
            obj = self._to_object(
                dataset,
                graph,
                obj_context,
                term,
                obj_node,
                node_context=obj_node_context,
            )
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
                    obj_nodes.append(
                        _KeepScoped(node) if isinstance(node, dict) else node
                    )
            return obj_nodes

        return [obj]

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
        context: Context,
        term: Term | None,
        node: Any,
        inlist: bool = False,
        node_context: Context | None = None,
    ) -> Optional[Node]:
        # context has the scoped context of term applied; node_context is the
        # context of the node that holds term.
        if isinstance(node, tuple):
            value, lang = node
            if lang and " " in lang:
                # type error: Return value expected
                return  # type: ignore[return-value]
            return Literal(value, lang=lang)

        value_context = context
        if isinstance(node, dict):
            value_context = self._map_context(context, node_context, term, node)
            node_list = value_context.get_list(node)
            if node_list is not None:
                if inlist and not self.allow_lists_of_lists:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                item_node_context = (
                    node_context
                    if isinstance(node, _KeepScoped)
                    and term is not None
                    and LIST in term.container
                    else value_context
                )
                listref = self._add_list(
                    dataset,
                    graph,
                    value_context,
                    term,
                    node_list,
                    node_context=item_node_context,
                )
                if listref:
                    return listref

        else:  # expand compacted value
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

        lang = value_context.get_language(node)
        datatype = not lang and value_context.get_type(node) or None
        value = value_context.get_value(node)
        # type error: Unsupported operand types for in ("Optional[Any]" and "Generator[str, None, None]")
        if datatype in value_context.get_keys(JSON):  # type: ignore[operator]
            node = self._to_typed_json_value(value)
            datatype = value_context.get_type(node)
            value = value_context.get_value(node)

        if lang or any(k in node for k in value_context.get_keys(VALUE)):
            if value is None:
                return None
            if lang:
                if " " in lang:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                return Literal(value, lang=lang)
            elif datatype:
                return _typed_literal(value, value_context.expand(datatype))
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                return _number_literal(value)
            else:
                return Literal(value)
        else:
            return self._add_to_graph(
                dataset, graph, context, node, node_context=node_context, term=term
            )

    @staticmethod
    def _map_context(
        context: Context,
        node_context: Context | None,
        term: Term | None,
        node: dict[str, Any],
    ) -> Context:
        check_ctx = node_context if node_context is not None else context
        if (
            isinstance(node, _KeepScoped)
            or any(k in node for k in check_ctx.get_keys(VALUE))
            or (len(node) == 1 and next(iter(node)) in check_ctx.get_keys(ID))
        ):
            return context
        if node_context is None:
            return context.reverted()
        reverted = node_context.reverted()
        if reverted is node_context:
            return context
        return reverted.get_context_for_term(term)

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

    def _add_list(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        term: Term | None,
        node_list: Any,
        node_context: Context | None = None,
    ) -> IdentifiedNode:
        if not isinstance(node_list, list):
            node_list = [node_list]

        first_subj: Union[URIRef, BNode] = BNode()
        if self.skolemize and isinstance(first_subj, BNode):
            first_subj = first_subj.skolemize()

        rest: Union[URIRef, BNode, None]
        subj, rest = first_subj, None
        item_node_context = context if node_context is None else node_context

        for node in node_list:
            if node is None:
                continue

            obj = self._to_object(
                dataset,
                graph,
                context,
                term,
                node,
                inlist=True,
                node_context=item_node_context,
            )

            if obj is None:
                continue

            if rest:
                graph.add((subj, RDF.rest, rest))
                subj = rest

            graph.add((subj, RDF.first, obj))
            rest = BNode()
            if self.skolemize and isinstance(rest, BNode):
                rest = rest.skolemize()

        if rest:
            graph.add((subj, RDF.rest, RDF.nil))
            return first_subj
        else:
            return RDF.nil

    @staticmethod
    def _to_typed_json_value(value: Any) -> dict[str, str]:
        return {
            TYPE: RDF.JSON,
            VALUE: _json_lexical(value),
        }

    @classmethod
    def _expand_nested_list(cls, obj_nodes: list[Any]) -> dict[str, list[Any]]:
        result = [
            _KeepScoped(cls._expand_nested_list(o)) if isinstance(o, list) else o
            for o in obj_nodes
        ]
        return {LIST: result}
