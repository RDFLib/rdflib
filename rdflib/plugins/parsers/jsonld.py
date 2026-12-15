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
from typing import TYPE_CHECKING, Any, Optional, Union

import rdflib.parser
from rdflib.graph import Dataset, Graph
from rdflib.namespace import RDF, XSD
from rdflib.parser import InputSource, URLInputSource
from rdflib.term import BNode, IdentifiedNode, Literal, Node, URIRef

from ..shared.jsonld.context import NODE_KEYS, UNDEF, Context, Term
from ..shared.jsonld.keys import (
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
    _HAS_ORJSON,
    VOCAB_DELIMS,
    context_from_urlinputsource,
    json,
    number_datatype,
    orjson,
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
    try:
        return Literal(float(value), datatype=XSD.double)
    except OverflowError:
        # An integer beyond the range of a double, which a JavaScript reader
        # would also read as infinity.
        return Literal(math.inf if value > 0 else -math.inf, datatype=XSD.double)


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

        # Expansion removes @set wrappers (step 17.2) before expand() step 8.1
        # unwraps a sole top-level @graph map into the default graph.
        default_graph = False
        if isinstance(data, dict):
            context, root, topcontext = self._unwrap_top_level_set(
                context, data, topcontext
            )
            default_graph = self._has_only_graph(context, root)
            resources = [root]
        for node in resources:
            self._add_to_graph(dataset, graph, context, node, topcontext, default_graph)

        return graph

    def _add_to_graph(
        self,
        dataset: Graph,
        graph: Graph,
        context: Context,
        node: Any,
        topcontext: bool = False,
        default_graph: bool = False,
        subj: IdentifiedNode | None = None,
    ) -> Optional[Node]:
        if not isinstance(node, dict):
            # type error: Return value expected
            return  # type: ignore[return-value]

        _, context = self._node_context(context, node, topcontext)

        # A value object, even with a falsy @value such as 0, is not a node.
        if any(k in node for k in context.get_keys(VALUE)):
            # type error: Return value expected
            return  # type: ignore[return-value]

        if subj is None:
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
                        default_graph=default_graph,
                    )
            else:
                self._key_to_graph(
                    dataset,
                    graph,
                    context,
                    subj,
                    key,
                    obj,
                    default_graph=default_graph,
                )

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
        default_graph: bool = False,
    ) -> None:
        if isinstance(obj, list):
            obj_nodes = obj
        else:
            obj_nodes = [obj]

        term = context.terms.get(key)
        if term:
            term_id = term.id
            if term_id is None and key not in (TYPE, GRAPH, SET, INCLUDED, NEST):
                return
            if term.type == JSON:
                obj_nodes = [self._to_typed_json_value(obj)]
            elif LIST in term.container:
                # Expansion drops a null value (step 13.10) before it makes a list.
                if obj is None:
                    return
                obj_nodes = [self._expand_nested_list(obj_nodes)]
            elif isinstance(obj, dict) and not (
                context.version >= 1.1 and GRAPH in term.container
            ):
                obj_nodes = self._parse_container(context, term, obj)
        else:
            term_id = None

        if TYPE in (key, term_id):
            term = TYPE_TERM

        if GRAPH in (key, term_id):
            if dataset.context_aware and not default_graph:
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
                    self._key_to_graph(
                        dataset,
                        graph,
                        subcontext,  # type: ignore[arg-type]
                        subj,
                        nkey,
                        nobj,
                        default_graph=default_graph,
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

        context = context.get_context_for_term(term)

        if (
            term
            and context.version >= 1.1
            and GRAPH in term.container
            and (ID in term.container or INDEX in term.container)
            and isinstance(obj, dict)
        ):
            # Expansion step 13.8.3.6 expands each map value before step
            # 13.8.3.7.1 wraps non-graph objects and step 13.8.3.7.4 adds @id.
            for k, values in obj.items():
                for item_ctx, o in self._flatten(
                    values if isinstance(values, list) else [values], context
                ):
                    if self._expands_to_null(item_ctx, o):
                        continue
                    is_graph, has_id = self._graph_object_info(item_ctx, o)
                    gobj = o if is_graph else {GRAPH: o}
                    graph_id: IdentifiedNode | None = None
                    if (
                        ID in term.container
                        and k not in context.get_keys(NONE)
                        and not has_id
                    ):
                        graph_id = self._to_rdf_id(context, k)
                        if graph_id is None:
                            continue
                    graph_node = self._add_to_graph(
                        dataset, graph, item_ctx, gobj, subj=graph_id
                    )
                    if graph_node is None:
                        continue
                    if reverse:
                        graph.add((graph_node, pred, subj))
                    else:
                        graph.add((subj, pred, graph_node))
            return

        obj_items = self._flatten(obj_nodes, context)

        if (
            term
            and context.version >= 1.1
            and GRAPH in term.container
            and ID not in term.container
            and INDEX not in term.container
        ):
            # Expansion step 13.12 makes each value a graph object, even
            # one that already is.
            obj_items = [
                (item_ctx, {GRAPH: o})
                for item_ctx, o in obj_items
                if not self._expands_to_null(item_ctx, o)
            ]

        for item_ctx, obj_node in obj_items:
            obj = self._to_object(dataset, graph, item_ctx, term, obj_node)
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

        if v11 and ID in term.container:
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
    def _local_context(context: Context, obj: dict[str, Any]) -> Context:
        """Return ``context`` with the ``@context`` of ``obj`` applied (step 9)."""
        if CONTEXT not in obj:
            return context
        if obj[CONTEXT]:
            return context.subcontext(obj[CONTEXT])
        return Context(base=context.doc_base)

    @classmethod
    def _node_context(
        cls,
        context: Context,
        node: dict[str, Any],
        topcontext: bool = False,
    ) -> tuple[Context, Context]:
        local_ctx = context if topcontext else cls._local_context(context, node)
        type_ctx = local_ctx.get_context_for_type(node)
        if type_ctx is None:
            return local_ctx, local_ctx
        if (
            local_ctx.propagate is False
            and type_ctx is local_ctx.parent
            and any(k in node for k in local_ctx.get_keys(VALUE))
        ):
            return local_ctx, local_ctx
        return local_ctx, type_ctx

    @classmethod
    def _flatten(
        cls, items: Iterable[Any], context: Context
    ) -> list[tuple[Context, Any]]:
        flattened: list[tuple[Context, Any]] = []
        for obj in items:
            if isinstance(obj, dict):
                local_ctx = cls._local_context(context, obj)
                if (
                    CONTEXT in obj
                    and local_ctx.propagate is False
                    and not local_ctx.get_type(obj)
                ):
                    set_ctx = local_ctx
                else:
                    set_ctx = local_ctx.get_context_for_type(obj) or local_ctx
                if any(k in obj for k in set_ctx.get_keys(SET)):
                    objs = set_ctx.get_set(obj)
                    if objs is None:
                        continue
                    flattened.extend(
                        cls._flatten(
                            objs if isinstance(objs, list) else [objs], set_ctx
                        )
                    )
                    continue
            if isinstance(obj, list):
                flattened.extend(cls._flatten(obj, context))
                continue
            flattened.append((context, obj))
        return flattened

    @classmethod
    def _expands_to_null(cls, context: Context, obj: Any) -> bool:
        """Whether expansion turns ``obj`` into null (Expansion steps 15.3, 18)."""
        if not isinstance(obj, dict):
            return obj is None
        local_ctx, context = cls._node_context(context, obj)
        # Step 13.3 drops a key that is neither a keyword nor expands to an IRI;
        # steps 13.4.6.1 and 13.4.9.1 drop @included and @direction in JSON-LD 1.0.
        keys = {
            k
            for k in obj
            if k != CONTEXT
            and not (
                context.version < 1.1
                and (
                    k in context.get_keys(INCLUDED) or k in context.get_keys(DIRECTION)
                )
            )
            and (k in NODE_KEYS or k == INDEX or k == DIRECTION or context.expand(k))
        }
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

    @classmethod
    def _inspect_graph_node(
        cls,
        context: Context,
        node: dict[str, Any],
        allowed: tuple[str, ...],
        in_reverse: bool = False,
    ) -> tuple[bool, bool, bool, Any]:
        has_graph = False
        has_id = False
        set_val: Any = UNDEF
        disallowed_keywords = (
            ID,
            TYPE,
            INDEX,
            LANG,
            VALUE,
            LIST,
            SET,
            *((INCLUDED, DIRECTION) if context.version >= 1.1 else ()),
        )
        for key, value in node.items():
            if key == CONTEXT:
                continue
            if key in context.get_keys(GRAPH):
                if GRAPH not in allowed:
                    return False, False, False, UNDEF
                has_graph = True
                continue
            if key in context.get_keys(SET):
                if SET not in allowed or set_val is not UNDEF:
                    return False, False, False, UNDEF
                set_val = value
                continue
            if context.version >= 1.1 and key in context.get_keys(NEST):
                # Nested entries become entries of the node itself (step 14).
                if in_reverse:
                    return False, False, False, UNDEF
                values = value if isinstance(value, list) else [value]
                for v in values:
                    if not isinstance(v, dict):
                        return False, False, False, UNDEF
                    ok, nested_graph, nested_id, nested_set = cls._inspect_graph_node(
                        context, v, allowed
                    )
                    if not ok:
                        return False, False, False, UNDEF
                    has_graph = has_graph or nested_graph
                    has_id = has_id or nested_id
                    if nested_set is not UNDEF:
                        if set_val is not UNDEF:
                            return False, False, False, UNDEF
                        set_val = nested_set
                continue
            if key in context.get_keys(REV):
                # @reverse adds an entry only for what its value keeps (step
                # 13.4.13).
                if in_reverse or not isinstance(value, dict):
                    return False, False, False, UNDEF
                ok, _, _, _ = cls._inspect_graph_node(
                    context, value, (), in_reverse=True
                )
                if not ok:
                    return False, False, False, UNDEF
                continue
            if key in context.get_keys(ID):
                if ID not in allowed:
                    return False, False, False, UNDEF
                has_id = True
                continue
            if any(key in context.get_keys(kw) for kw in allowed):
                continue
            if any(key in context.get_keys(kw) for kw in disallowed_keywords):
                return False, False, False, UNDEF
            if context.version < 1.1 and (
                key in context.get_keys(INCLUDED) or key in context.get_keys(DIRECTION)
            ):
                continue
            # Expansion drops a key that is neither a keyword nor expands to
            # an IRI (step 13.3); drop it before reading its value.
            if not context.expand(key):
                continue
            term = context.terms.get(key)
            # Expansion drops a null value (step 13.10), read with the term's
            # property-scoped context (steps 3 and 8); the value of a @json
            # term is a JSON literal as it is (steps 13.6, 15.2).
            if not (term and term.type == JSON) and cls._expands_to_null(
                context.get_context_for_term(term), value
            ):
                continue
            return False, False, False, UNDEF
        return True, has_graph, has_id, set_val

    @classmethod
    def _unwrap_top_level_set(
        cls,
        context: Context,
        node: dict[str, Any],
        topcontext: bool,
    ) -> tuple[Context, dict[str, Any], bool]:
        while True:
            if not topcontext and CONTEXT in node:
                context = cls._local_context(context, node)
                topcontext = True
            only_allowed, _, _, set_val = cls._inspect_graph_node(
                context, node, (SET, INDEX)
            )
            if not only_allowed or not isinstance(set_val, dict):
                return context, node, topcontext
            node = set_val
            topcontext = False

    @classmethod
    def _graph_object_info(cls, context: Context, obj: Any) -> tuple[bool, bool]:
        if not isinstance(obj, dict):
            return False, False
        if CONTEXT not in obj and context.propagate is False and context.parent:
            local_ctx = context.parent
        else:
            local_ctx = cls._local_context(context, obj)
        only_allowed, has_graph, has_id, _ = cls._inspect_graph_node(
            local_ctx, obj, (GRAPH, ID, INDEX)
        )
        if only_allowed and has_graph:
            return True, has_id
        return False, False

    @classmethod
    def _has_only_graph(cls, context: Context, node: dict[str, Any]) -> bool:
        """Whether expanding ``node`` leaves only its ``@graph`` entry
        (JsonLdProcessor expand() step 8.1)."""
        only_allowed, has_graph, _, _ = cls._inspect_graph_node(context, node, (GRAPH,))
        return only_allowed and has_graph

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

        local_ctx, value_ctx = self._node_context(context, node)
        lang = value_ctx.get_language(node)
        datatype = not lang and local_ctx.get_type(node) or None
        value = value_ctx.get_value(node)
        if isinstance(datatype, str) and datatype in local_ctx.get_keys(JSON):
            node = self._to_typed_json_value(value)
            datatype = node[TYPE]
            value = node[VALUE]

        if lang or any(k in node for k in value_ctx.get_keys(VALUE)):
            if value is None:
                return None
            if lang:
                if " " in lang:
                    # type error: Return value expected
                    return  # type: ignore[return-value]
                return Literal(value, lang=lang)
            elif datatype:
                return Literal(value, datatype=local_ctx.expand(datatype))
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
        if _HAS_ORJSON:
            val_string: str = orjson.dumps(
                value,
                option=orjson.OPT_SORT_KEYS | orjson.OPT_NON_STR_KEYS,
            ).decode("utf-8")
        else:
            val_string = json.dumps(
                value, separators=(",", ":"), sort_keys=True, ensure_ascii=False
            )
        return {
            TYPE: RDF.JSON,
            VALUE: val_string,
        }

    @classmethod
    def _expand_nested_list(cls, obj_nodes: list[Any]) -> dict[str, list[Any]]:
        result = [
            cls._expand_nested_list(o) if isinstance(o, list) else o for o in obj_nodes
        ]
        return {LIST: result}
