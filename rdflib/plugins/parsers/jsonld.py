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

from ..shared.jsonld.context import _KEYWORD_FORM, NODE_KEYS, UNDEF, Context, Term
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
    KEYWORDS,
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
        graph: Graph | None,
        context: Context,
        node: Any,
        topcontext: bool = False,
    ) -> Optional[Node]:
        if not isinstance(node, dict):
            # type error: Return value expected
            return  # type: ignore[return-value]

        _, context = self._node_context(context, node, topcontext)

        if any(k in node for k in context.get_keys(VALUE)):
            return None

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

        self._add_node_properties(
            dataset, graph, context, subj, node, nested_contexts, no_id=id_val is None
        )
        return subj

    def _add_node_properties(
        self,
        dataset: Graph,
        graph: Graph | None,
        context: Context,
        subj: Node | None,
        node: dict[str, Any],
        nested_contexts: dict[tuple[Context, str], Context],
        no_id: bool,
    ) -> None:
        for key, obj in node.items():
            if key == CONTEXT or key in context.get_keys(ID):
                continue

            if key == REV or key in context.get_keys(REV):
                for rkey, robj in obj.items():
                    self._key_to_graph(
                        dataset,
                        graph,
                        context,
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
        graph: Graph | None,
        context: Context,
        subj: Node | None,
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

        term_context: Context | None = None
        term = context.terms.get(key)
        if term:
            term_id = term.id
            if LIST in term.container:
                term_context, obj_nodes = self._to_list_nodes(
                    context.get_context_for_term(term), term, obj
                )
            elif term.type == JSON:
                obj_nodes = [self._to_typed_json_value(obj)]
            elif isinstance(obj, dict):
                obj_nodes = self._parse_container(context, term, obj)
        else:
            term_id = None

        if TYPE in (key, term_id):
            term = TYPE_TERM

        if GRAPH in (key, term_id):
            # A graph whose name is not an IRI or blank node is dropped
            # (JSON-LD 1.1 API, Deserialize JSON-LD to RDF, step 1.1),
            # while separately named graphs inside it still emit their quads.
            subgraph: Graph | None
            if subj is None:
                subgraph = None
            elif no_id:
                subgraph = graph
            elif dataset.context_aware:
                # type error: "Graph" has no attribute "get_context"
                subgraph = dataset.get_context(subj)  # type: ignore[attr-defined]
            else:
                subgraph = dataset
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

        # An @list term's scoped context is already built above.
        if term_context is not None:
            context = term_context
        else:
            context = context.get_context_for_term(term)

        if not pred_uri or pred_uri in KEYWORDS:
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

        for item_context, obj_node in self._expand_array_items(
            context, term, obj_nodes
        ):
            if subj is None or graph is None:
                self._add_nested_nodes(dataset, graph, item_context, term, obj_node)
                continue
            obj = self._to_object(dataset, graph, item_context, term, obj_node)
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

    def _add_nested_nodes(
        self,
        dataset: Graph,
        graph: Graph | None,
        context: Context,
        term: Term | None,
        node: Any,
    ) -> None:
        """Add the triples of the nodes in a value of a dropped subject or graph.

        Node map generation still flattens nested nodes and separately named
        graphs in the value, lists included; only triples belonging to the
        dropped subject or graph, and its lists, are omitted (JSON-LD 1.1 API,
        sections 7.2 and 8.1).
        """
        list_value = self._list_value(context, node)
        if list_value is not None:
            list_context, members = list_value
            member_list = members if isinstance(members, list) else [members]
            for item_context, member in self._expand_array_items(
                list_context, term, member_list
            ):
                self._add_nested_nodes(dataset, graph, item_context, term, member)
        elif isinstance(node, dict):
            _, value_context = self._node_context(context, node)
            if not (
                value_context.get_language(node)
                or any(k in node for k in value_context.get_keys(VALUE))
            ):
                self._add_to_graph(dataset, graph, context, node)

    def _parse_container(
        self, context: Context, term: Term, obj: dict[str, Any]
    ) -> list[Any]:
        if LANG in term.container:
            obj_nodes = []
            for lang, values in obj.items():
                if not isinstance(values, list):
                    values = [values]
                if lang in context.get_keys(NONE):
                    # A string under @none is a value object without a language,
                    # so neither the default language nor term coercion applies.
                    # Other (invalid) items keep their old handling.
                    obj_nodes += [
                        (v, None) if isinstance(v, str) else v for v in values
                    ]
                else:
                    obj_nodes += [(v, lang) for v in values]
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
    def _local_context(context: Context, obj: dict[str, Any]) -> Context:
        """Return ``context`` with the ``@context`` of ``obj`` applied (step 9)."""
        if CONTEXT not in obj:
            return context
        if obj[CONTEXT]:
            return context.subcontext(obj[CONTEXT])
        return Context(base=context.doc_base, version=context.version)

    @classmethod
    def _node_context(
        cls,
        context: Context,
        node: dict[str, Any],
        topcontext: bool = False,
    ) -> tuple[Context, Context]:
        has_local = CONTEXT in node
        local_ctx = context if topcontext else cls._local_context(context, node)
        type_ctx = local_ctx.get_context_for_type(node)
        if type_ctx is None:
            return local_ctx, local_ctx
        if local_ctx.propagate is False and type_ctx is local_ctx.parent:
            if has_local or any(k in node for k in local_ctx.get_keys(VALUE)):
                return local_ctx, local_ctx
        return local_ctx, type_ctx

    @classmethod
    def _object_context(cls, context: Context, obj: dict[str, Any]) -> Context:
        _, obj_ctx = cls._node_context(context, obj)
        return obj_ctx

    @classmethod
    def _expands_to_null(cls, context: Context, obj: Any) -> bool:
        """Whether expansion turns ``obj`` into null (Expansion steps 15.3, 18)."""
        if not isinstance(obj, dict):
            return obj is None
        local_ctx, context = cls._node_context(context, obj)
        # Step 13.3 drops a key that is neither a keyword nor expands to an IRI;
        # step 13.4.9.1 drops @direction (and its aliases) in JSON-LD 1.0;
        # step 13.10 drops properties whose value expands to null (unless @type: @json).
        keys: set[str] = set()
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
                    and cls._expands_to_null(context.get_context_for_term(term), v)
                ):
                    continue
            keys.add(k)
        if keys & set(context.get_keys(VALUE)):
            value = context.get_value(obj)
            return local_ctx.get_type(obj) not in local_ctx.get_keys(JSON) and (
                value is None or value == []
            )
        if keys & set(context.get_keys(SET)):
            return cls._expands_to_null(context, context.get_set(obj))
        return bool(keys) and keys <= set(context.get_keys(LANG))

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
    ) -> Optional[Node]:
        if isinstance(node, tuple):
            value, lang = node
            if value is None:
                # type error: Return value expected
                return  # type: ignore[return-value]
            if lang and " " in lang:
                # type error: Return value expected
                return  # type: ignore[return-value]
            return Literal(value, lang=lang)

        list_value = self._list_value(context, node)
        if list_value is not None:
            if inlist and not self.allow_lists_of_lists:
                # type error: Return value expected
                return  # type: ignore[return-value]
            list_context, node_list = list_value
            return self._add_list(dataset, graph, list_context, term, node_list)

        if not isinstance(node, dict):  # expand compacted value
            if term and term.type == JSON:
                node = self._to_typed_json_value(node)
            elif node is None:
                # type error: Return value expected
                return  # type: ignore[return-value]
            elif term and term.type == ID and isinstance(node, str):
                # Expand the string only once: _to_rdf_id resolves it.
                return self._to_rdf_id(context, node)
            elif term and term.type == VOCAB and isinstance(node, str):
                return self._to_rdf_id(context, node, use_vocab=True)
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

        local_context, value_context = self._node_context(context, node)
        lang = value_context.get_language(node)
        datatype = not lang and local_context.get_type(node) or None
        value = value_context.get_value(node)
        if isinstance(datatype, str) and datatype in local_context.get_keys(JSON):
            node = self._to_typed_json_value(value)
            datatype = local_context.get_type(node)
            value = local_context.get_value(node)

        if lang or any(k in node for k in value_context.get_keys(VALUE)):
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
            return self._add_to_graph(dataset, graph, context, node)

    @staticmethod
    def _is_keyword(context: Context, value: str) -> bool:
        if context.version < 1.1:
            return value in _KEYWORDS_1_0
        return value in KEYWORDS or _KEYWORD_FORM.fullmatch(value) is not None

    def _to_rdf_id(
        self, context: Context, id_val: str, use_vocab: bool = False
    ) -> IdentifiedNode | None:
        # IRI expansion returns a keyword as is, also for a term that is an
        # alias of one, and in 1.1 drops a string of its form (JSON-LD 1.1 API,
        # section 5.2.2, steps 1, 2 and 4). None of these is an IRI, so the
        # node gives no triple.
        if self._is_keyword(context, id_val):
            return None
        if use_vocab:
            if id_val in context.terms:
                # Step 5: a null-mapped term expands to null and does not fall
                # back to @vocab or @base.
                term_id = context.terms[id_val].id
                if term_id is None:
                    return None
                uri = term_id
            else:
                expanded = context.expand(id_val)
                uri = expanded if expanded is not None else context.resolve(id_val)
        else:
            # A compact IRI whose prefix is a blank node identifier expands to one.
            uri = context.resolve(id_val)
        bid = self._get_bnodeid(uri)
        if bid:
            return self._to_bnode(bid)
        if self._is_keyword(context, uri) or " " in uri:
            return None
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
    ) -> IdentifiedNode:
        if not isinstance(node_list, list):
            node_list = [node_list]

        first_subj: Union[URIRef, BNode] = BNode()
        if self.skolemize and isinstance(first_subj, BNode):
            first_subj = first_subj.skolemize()

        rest: Union[URIRef, BNode, None]
        subj, rest = first_subj, None

        for item_context, node in self._expand_array_items(context, term, node_list):
            # A member that expansion drops (5.1.2, step 5.2.3) or a @vocab
            # keyword dropped by Node Map Generation gets no list cell; nor
            # does a list in a list when lists of lists are not allowed.
            if (
                self._expands_to_null(item_context, node)
                or (term and self._is_vocab_keyword(item_context, term, node))
                or (
                    not self.allow_lists_of_lists
                    and self._list_value(item_context, node) is not None
                )
            ):
                continue

            obj = self._to_object(dataset, graph, item_context, term, node, inlist=True)

            if rest:
                # type error: Statement is unreachable
                graph.add((subj, RDF.rest, rest))
                subj = rest

            # A member that gives no RDF term keeps its cell (8.3.2, step 3.3).
            if obj is not None:
                graph.add((subj, RDF.first, obj))
            rest = BNode()
            if self.skolemize and isinstance(rest, BNode):
                rest = rest.skolemize()

        if rest:
            graph.add((subj, RDF.rest, RDF.nil))
            return first_subj
        else:
            return RDF.nil

    @classmethod
    def _expand_array_items(
        cls, context: Context, term: Term | None, items: Iterable[Any]
    ) -> list[tuple[Context, Any]]:
        # Expansion (5.1.2) turns a set object into its value, even null (step
        # 17.2). An array item is a list under an @list term (step 5.2.2);
        # otherwise its items join the array (step 5.2.3).
        expanded: list[tuple[Context, Any]] = []
        for item in items:
            item_context, item = cls._set_value(context, item)
            if not isinstance(item, list) or (term and LIST in term.container):
                expanded.append((item_context, item))
            else:
                expanded += cls._expand_array_items(item_context, term, item)
        return expanded

    @staticmethod
    def _to_typed_json_value(value: Any) -> dict[str, str]:
        return {
            TYPE: RDF.JSON,
            VALUE: _json_lexical(value),
        }

    def _to_list_nodes(
        self, context: Context, term: Term, obj: Any
    ) -> tuple[Context, list[Any]]:
        # Expansion (5.1.2) expands the value first, ignores it if that gives
        # null (step 13.10), and makes a list of it unless it is one (13.11).
        if term.type == JSON:
            obj = self._to_typed_json_value(obj)
        else:
            context, obj = self._set_value(context, obj)
            if self._expands_to_null(context, obj):
                return context, []
            if isinstance(obj, dict):
                list_value = self._list_value(context, obj)
                if list_value is not None:
                    context, obj = list_value
        return context, [obj if isinstance(obj, list) else [obj]]

    @classmethod
    def _list_value(cls, context: Context, obj: Any) -> tuple[Context, Any] | None:
        if isinstance(obj, list):
            return context, obj
        if isinstance(obj, dict):
            local_context = cls._object_context(context, obj)
            if any(k in obj for k in local_context.get_keys(LIST)):
                return cls._set_value(local_context, local_context.get_list(obj))
        return None

    @classmethod
    def _set_value(cls, context: Context, obj: Any) -> tuple[Context, Any]:
        while isinstance(obj, dict):
            local_context = cls._object_context(context, obj)
            if not any(k in obj for k in local_context.get_keys(SET)):
                break
            context = local_context
            obj = local_context.get_set(obj)
        return context, obj
