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
from typing import TYPE_CHECKING, Any, Optional, Union

import rdflib.parser
from rdflib.graph import Dataset, Graph
from rdflib.namespace import RDF, XSD
from rdflib.parser import InputSource, URLInputSource
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef, _float_lexical

from ..shared.jsonld.context import _KEYWORD_FORM, UNDEF, Context, Term
from ..shared.jsonld.errors import INVALID_TYPED_VALUE
from ..shared.jsonld.keys import (
    CONTEXT,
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
    _SCHEME,
    VOCAB_DELIMS,
    context_from_urlinputsource,
    json,
    number_datatype,
    source_to_json,
)

__all__ = ["JsonLDParser", "to_rdf"]

TYPE_TERM = Term(str(RDF.type), TYPE, VOCAB)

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


def _typed_literal(value: Any, datatype: str) -> Literal:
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
    digits = Decimal(repr(number).removesuffix(".0"))
    return format(digits, "f" if 1e-6 <= abs(number) < 1e21 else "e")


class _JsonClose:
    __slots__ = ("bracket", "container")

    def __init__(self, bracket: str, container: Any) -> None:
        self.bracket = bracket
        self.container = container


def _json_lexical(value: Any) -> str:
    """Write a JSON value in the value space of rdf:JSON (JSON-LD 1.1, 10.2).

    Numbers take the form of ECMAScript's Number::toString, and keys are
    sorted by UTF-16 code unit, as ECMAScript compares strings and RFC 8785
    sorts them.
    """

    def pending(item: Any) -> Any:
        # On the stack, a str is JSON text, a _JsonClose closes a container
        # and anything else is a value to write.
        return json.dumps(item, ensure_ascii=False) if isinstance(item, str) else item

    # A stack, not recursion, so any depth that json.loads reads can be written.
    stack: list[Any] = [pending(value)]
    parts: list[str] = []
    open_containers: set[int] = set()  # ids of the containers being written
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, _JsonClose):
            parts.append(item.bracket)
            open_containers.discard(id(item.container))
        elif isinstance(item, (dict, list, tuple)) and id(item) in open_containers:
            # Only a Python object passed to the parser can contain itself.
            raise ValueError("Circular reference detected")
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            parts.append(_ecmascript_number(item))
        elif isinstance(item, dict):
            members = sorted(
                item.items(),
                key=lambda kv: str(kv[0]).encode("utf-16-be", "surrogatepass"),
            )
            open_containers.add(id(item))
            stack.append(_JsonClose("}", item))
            for i, (k, v) in reversed(list(enumerate(members))):
                key = json.dumps(str(k), ensure_ascii=False)
                stack += [pending(v), ("," if i else "") + key + ":"]
            stack.append("{")
        elif isinstance(item, (list, tuple)):
            open_containers.add(id(item))
            stack.append(_JsonClose("]", item))
            for i, v in reversed(list(enumerate(item))):
                stack += [pending(v), "," if i else ""]
            stack.append("[")
        else:
            parts.append(json.dumps(item, ensure_ascii=False))
    return "".join(parts)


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
        graph: Graph,
        context: Context,
        node: Any,
        topcontext: bool = False,
    ) -> Optional[Node]:
        if not isinstance(node, dict) or context.get_value(node):
            # type error: Return value expected
            return  # type: ignore[return-value]

        if CONTEXT in node and not topcontext:
            local_context = node[CONTEXT]
            if local_context:
                context = context.subcontext(local_context)
            else:
                context = Context(base=context.doc_base)

        # type error: Incompatible types in assignment (expression has type "Optional[Context]", variable has type "Context")
        context = context.get_context_for_type(node)  # type: ignore[assignment]

        id_val = context.get_id(node)

        if id_val is None:
            nested_id = self._get_nested_id(context, node)
            if nested_id is not None and len(nested_id) > 0:
                id_val = nested_id

        if isinstance(id_val, str):
            subj = self._to_rdf_id(context, id_val)
        else:
            subj = BNode()
            if self.skolemize:
                subj = subj.skolemize()

        if subj is None:
            return None

        # NOTE: crude way to signify that this node might represent a named graph
        no_id = id_val is None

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
                        reverse=True,
                        no_id=no_id,
                    )
            else:
                self._key_to_graph(dataset, graph, context, subj, key, obj, no_id=no_id)

        return subj

    # type error: Missing return statement
    def _get_nested_id(self, context: Context, node: dict[str, Any]) -> str | None:  # type: ignore[return]
        for key, obj in node.items():
            if context.version >= 1.1 and key in context.get_keys(NEST):
                term = context.terms.get(key)
                if term and term.id is None:
                    continue
                objs = obj if isinstance(obj, list) else [obj]
                for obj in objs:
                    if not isinstance(obj, dict):
                        continue
                    id_val = context.get_id(obj)
                    if not id_val:
                        subcontext = context.get_context_for_term(
                            context.terms.get(key)
                        )
                        id_val = self._get_nested_id(subcontext, obj)
                    if isinstance(id_val, str):
                        return id_val

    def _key_to_graph(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        subj: Node,
        key: str,
        obj: Any,
        reverse: bool = False,
        no_id: bool = False,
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
                obj_nodes = [self._expand_nested_list(obj_nodes)]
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
            objs = obj if isinstance(obj, list) else [obj]
            for obj in objs:
                if not isinstance(obj, dict):
                    continue
                for nkey, nobj in obj.items():
                    # NOTE: we've already captured subject
                    if nkey in context.get_keys(ID):
                        continue
                    subcontext = context.get_context_for_type(obj)
                    # type error: Argument 3 to "_key_to_graph" of "Parser" has incompatible type "Optional[Context]"; expected "Context"
                    self._key_to_graph(dataset, graph, subcontext, subj, nkey, nobj)  # type: ignore[arg-type]
            return

        pred_uri = term.id if term else context.expand(key)

        context = context.get_context_for_term(term)

        # Flatten deep nested lists
        def flatten(n: Iterable[Any]) -> list[Any]:
            flattened = []
            for obj in n:
                if isinstance(obj, dict):
                    objs = context.get_set(obj)
                    if objs is not None:
                        obj = objs
                if isinstance(obj, list):
                    flattened += flatten(obj)
                    continue
                flattened.append(obj)
            return flattened

        obj_nodes = flatten(obj_nodes)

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

        for obj_node in obj_nodes:
            obj = self._to_object(dataset, graph, context, term, obj_node)
            if obj is None:
                continue
            if reverse:
                graph.add((obj, pred, subj))
            else:
                graph.add((subj, pred, obj))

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
            ]

        elif INDEX in term.container:
            obj_nodes = []
            for key, nodes in obj.items():
                if not isinstance(nodes, list):
                    nodes = [nodes]
                for node in nodes:
                    if v11 and term.index and key not in context.get_keys(NONE):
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

        coerced = False  # a value of a term with a type mapping
        if isinstance(node, dict):
            node_list = context.get_list(node)
            if node_list is not None:
                if inlist and not self.allow_lists_of_lists:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                listref = self._add_list(dataset, graph, context, term, node_list)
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
                node = {ID: context.expand(node) or context.resolve_iri(node)}
            elif term and term.type and term.type not in (ID, VOCAB, NONE):
                node = {TYPE: term.type, VALUE: node}
                coerced = True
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

        lang = context.get_language(node)
        datatype = None if lang else context.get_type(node)
        value = context.get_value(node)
        # type error: Unsupported operand types for in ("Optional[Any]" and "Generator[str, None, None]")
        if datatype in context.get_keys(JSON):  # type: ignore[operator]
            node = self._to_typed_json_value(value)
            datatype = context.get_type(node)
            value = context.get_value(node)

        if lang or context.get_key(VALUE) in node or VALUE in node:
            if value is None:
                return None
            # pyld reads an empty array of types as no @type.
            if datatype not in (None, []):
                # A value's @type is a string (JSON-LD 1.1 API, Expansion
                # Algorithm, step 13.4.4.1) that expands against @vocab, else
                # against the base (step 13.4.4.4). IRI Expansion returns a
                # keyword as is, and a string of its form or a term defined as
                # null as null, which leaves the value without a datatype
                # (section 5.2.2, steps 1, 2, 5, 7 and 8). A datatype that is
                # not an absolute IRI, keywords and arrays of strings included,
                # is an error (step 15.5); @json was handled above. A term's
                # type mapping expands without the base (Create Term
                # Definition, step 13.2), so a coerced value is not resolved here.
                if isinstance(datatype, list) and all(
                    isinstance(t, str) for t in datatype
                ):
                    raise INVALID_TYPED_VALUE
                if not isinstance(datatype, str):
                    return None
                if datatype in KEYWORDS:
                    raise INVALID_TYPED_VALUE
                if _KEYWORD_FORM.fullmatch(datatype):
                    datatype = None
                else:
                    iri = context.expand(datatype)
                    if not (iri or coerced or datatype in context.terms):
                        iri = context.resolve_iri(datatype)
                    datatype = iri
                if datatype is not None and not _SCHEME.match(datatype):
                    raise INVALID_TYPED_VALUE
            if lang:
                if " " in lang:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                return Literal(value, lang=lang)
            elif datatype:
                return _typed_literal(value, datatype)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                return _number_literal(value)
            else:
                return Literal(value)
        else:
            return self._add_to_graph(dataset, graph, context, node)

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
    ) -> IdentifiedNode:
        if not isinstance(node_list, list):
            node_list = [node_list]

        first_subj: Union[URIRef, BNode] = BNode()
        if self.skolemize and isinstance(first_subj, BNode):
            first_subj = first_subj.skolemize()

        rest: Union[URIRef, BNode, None]
        subj, rest = first_subj, None

        for node in node_list:
            if node is None:
                continue

            if rest:
                # type error: Statement is unreachable
                graph.add((subj, RDF.rest, rest))
                subj = rest

            obj = self._to_object(dataset, graph, context, term, node, inlist=True)

            if obj is None:
                continue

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
            cls._expand_nested_list(o) if isinstance(o, list) else o for o in obj_nodes
        ]
        return {LIST: result}
