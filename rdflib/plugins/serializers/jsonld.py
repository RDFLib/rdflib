"""This serialiser will output an RDF Graph as a JSON-LD formatted document.

Implements serialization for [JSON-LD version 1.1](https://www.w3.org/TR/json-ld11/).
For more information, see [json-ld.org](http://json-ld.org/).
Additional `args` supported by [`Graph.serialize`][rdflib.graph.Graph.serialize]
are described by
[`JsonLDSerializer.serialize`][rdflib.plugins.serializers.jsonld.JsonLDSerializer.serialize].

Example:
    ```python
    >>> from rdflib import Graph
    >>> testrdf = '''
    ... @prefix dc: <http://purl.org/dc/terms/> .
    ... <http://example.org/about>
    ...     dc:title "Someone's Homepage"@en .
    ... '''

    >>> g = Graph().parse(data=testrdf, format='n3')

    >>> print(g.serialize(format='json-ld', indent=2))
    [
      {
        "@id": "http://example.org/about",
        "http://purl.org/dc/terms/title": [
          {
            "@language": "en",
            "@value": "Someone's Homepage"
          }
        ]
      }
    ]

    ```
"""

# From: https://github.com/RDFLib/rdflib-jsonld/blob/feature/json-ld-1.1/rdflib_jsonld/serializer.py

# NOTE: This code writes the entire JSON object into memory before serialising,
# but we should consider streaming the output to deal with arbitrarily large
# graphs.

from __future__ import annotations

import copy
import math
import warnings
from collections import Counter
from typing import IO, Any, Optional

from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, Graph, _ObjectType
from rdflib.namespace import RDF, XSD
from rdflib.serializer import Serializer
from rdflib.term import (
    BNode,
    IdentifiedNode,
    Identifier,
    Literal,
    URIRef,
    _escape_surrogates,
)

from ..shared.jsonld.context import UNDEF, Context, Term
from ..shared.jsonld.keys import CONTEXT, GRAPH, ID, LANG, LIST, SET, TYPE, VALUE, VOCAB
from ..shared.jsonld.util import _HAS_ORJSON, json, number_datatype, orjson

__all__ = ["JsonLDSerializer", "from_rdf"]


PLAIN_LITERAL_TYPES = {XSD.boolean, XSD.integer, XSD.double, XSD.string}

"""List of RDF types, which correspond to a native JSON type."""

# The largest integer that JSON parsers agree on (RFC 8259, section 6).
_MAX_INTEROPERABLE_INTEGER = 2**53 - 1


def _written_datatype(o: Literal) -> str | None:
    """Return the datatype JSON-LD writes for a literal, if any.

    RDF to Object Conversion (JSON-LD 1.1 Processing Algorithms and API,
    section 8.5.2) gives a language-tagged string an `@language` and an
    `xsd:string` literal no `@type`; only other datatypes are written.
    """
    dt = o._written_datatype
    return None if dt is None else str(dt)


class JsonLDSerializer(Serializer):
    """JSON-LD RDF graph serializer."""

    def __init__(self, store: Graph):
        super(JsonLDSerializer, self).__init__(store)

    def serialize(
        self,
        stream: IO[bytes],
        base: str | None = None,
        encoding: str | None = "utf-8",
        context: dict[str, str] | Context | None = None,
        use_native_types: bool = False,
        use_rdf_type: bool = False,
        auto_compact: bool = False,
        indent: int = 2,
        separators: tuple[str, str] | None = (",", ": "),
        sort_keys: bool = True,
        ensure_ascii: bool = False,
        **kwargs: Any,
    ) -> None:
        """Serialize data from connected store as JSON-LD and print it to stream.

        Conforms to JSON-LD version 1.1

        Args:
            stream: Print data to this stream.
            base: Base used for relative IRIs.
                See [w3.org](https://www.w3.org/TR/json-ld11/#base-iri)
                for detailed description.
            encoding: Encoding used for stream. Use only "utf-8" or "utf-16",
                because JSON should be encoded as unicode.
            context: context data. Remote contexts it refers to, its scoped
                contexts given as URLs and the `@import`s in them are loaded
                as the parser loads them, when the serializer first uses them,
                so serializing can access the network or files, and fails if
                one cannot be loaded. Only URLs named in the given context are
                loaded; which ones depends on the terms and types the data
                uses.
                See the [security considerations](../security_considerations.md).
            use_native_types: Use JSON's native types instead of rdf types.
                Transforms all Literal with one of the types
                from [`PLAIN_LITERAL_TYPES`][rdflib.plugins.serializers.jsonld.PLAIN_LITERAL_TYPES]
                to a native type from JSON.
                If `context` is given as `Context`, will always be `true`, when
                `context.active`.
            use_rdf_type: Don't translate triples `(?x rdf:type ?class)`
                to JSON's `@type` key.
            auto_compact: Generate context if not given.
            indent: Indent used for JSON document
            separators: Separators used for JSON document.
                Same as separators used in `json.dumps`.
            sort_keys: Sort dictionaries by keys.
            ensure_ascii: Escape non-ASCII characters in JSON strings.
                Doesnt work with `orjson`.
        """
        if encoding is None:
            encoding = "utf-8"
        elif encoding not in ("utf-8", "utf-16"):
            warnings.warn(
                f"JSON should be encoded as unicode. Given encoding was: {encoding}"
            )

        obj = from_rdf(
            self.store,
            context,
            base,
            use_native_types,
            use_rdf_type,
            auto_compact=auto_compact,
        )
        if _HAS_ORJSON:
            option: int = orjson.OPT_NON_STR_KEYS
            if indent is not None:
                option |= orjson.OPT_INDENT_2
            if sort_keys:
                option |= orjson.OPT_SORT_KEYS
            if ensure_ascii:
                warnings.warn("Cannot use ensure_ascii with orjson")
            try:
                data_bytes = orjson.dumps(obj, option=option)
            except TypeError:
                # orjson rejects strings containing lone surrogates outright, so fall
                # back to the stdlib encoder, whose raw surrogate the escape below repairs
                data = json.dumps(
                    obj,
                    indent=indent,
                    separators=separators,
                    sort_keys=sort_keys,
                    ensure_ascii=ensure_ascii,
                )
                stream.write(_escape_surrogates(data).encode(encoding, "replace"))
            else:
                stream.write(data_bytes)
        else:
            data = json.dumps(
                obj,
                indent=indent,
                separators=separators,
                sort_keys=sort_keys,
                ensure_ascii=ensure_ascii,
            )
            stream.write(_escape_surrogates(data).encode(encoding, "replace"))


def from_rdf(
    graph: Graph,
    context_data: dict[str, str] | Context | None = None,
    base: str | None = None,
    use_native_types: bool = False,
    use_rdf_type: bool = False,
    auto_compact: bool = False,
    startnode=None,
    index=False,
):
    # TODO: docstring w. args and return value
    # TODO: support for index and startnode

    if not context_data and auto_compact:
        context_data = dict(
            (pfx, str(ns))
            for (pfx, ns) in graph.namespaces()
            if pfx and str(ns) != "http://www.w3.org/XML/1998/namespace"
        )

    if isinstance(context_data, Context):
        context = context_data
        context_data = context.to_dict()
    else:
        context = Context(context_data, base=base)

    converter = Converter(context, use_native_types, use_rdf_type)
    result = converter.convert(graph)

    if converter.context.active:
        if isinstance(result, list):
            result = {context.get_key(GRAPH): result}
        result[CONTEXT] = context_data

    return result


class Converter:
    def __init__(self, context: Context, use_native_types: bool, use_rdf_type: bool):
        self.context = context
        self.use_native_types = context.active or use_native_types
        self.use_rdf_type = use_rdf_type
        # Statements per blank-node object, across every graph being converted.
        self._bnode_usages: Optional[Counter[Identifier]] = None
        # Graphs per blank-node subject, across every graph being converted.
        self._bnode_subject_graphs: Optional[Counter[Identifier]] = None
        self._pending_nodes: list[BNode] = []
        # Rejected prefixes are reusable only during a single graph conversion.
        self._rejected_lists: Optional[set[Identifier]] = None
        # Cells of the chains accepted as @list during a single graph conversion.
        self._list_cells: Optional[set[Identifier]] = None
        # Subjects given a node object during a single graph conversion.
        self._written_nodes: Optional[set[Identifier]] = None
        # The context list objects are written in; see _list_object.
        self._list_context = context
        # The node's context before a property-scoped context applies;
        # used to match Expansion step 7 in _map_context.
        self._node_context = context
        # Contexts with a property-scoped context applied, by base context
        # and term definition.
        self._scoped_contexts: dict[tuple[int, int], Context] = {}
        # Contexts with the type-scoped contexts applied, by type names.
        self._type_contexts: dict[tuple[str, ...], Context] = {}
        # Without scoped contexts, every value is written in `context`.
        self._has_scoped_contexts = any(
            term.context is not UNDEF for term in context.terms.values()
        )

    def convert(self, graph: Graph):
        if graph.context_aware:
            # type error: "Graph" has no attribute "contexts"
            all_contexts = list(graph.graphs())  # type: ignore[attr-defined]
            # type error: "Graph" has no attribute "default_graph"
            default_graph = graph.default_graph  # type: ignore[attr-defined]
            if default_graph.identifier == DATASET_DEFAULT_GRAPH_ID:
                # A Dataset, whose default graph is urn:x-rdflib:default: every
                # other graph is a named graph, whether an IRI or a blank node
                # names it (RDF 1.1 Concepts, section 4).
                graphs = [default_graph]
                graphs.extend(
                    g for g in all_contexts if g.identifier != DATASET_DEFAULT_GRAPH_ID
                )
            else:
                # TODO: bug in rdflib dataset parsing (nquads et al): plain
                # triples end up in separate unnamed graphs (rdflib issue #436).
                # A ConjunctiveGraph's default graph has a blank-node name like
                # those, so they are merged, into a new graph so that the input
                # is not changed.
                default_graph = Graph()
                graphs = [default_graph]
                for g in all_contexts:
                    if isinstance(g.identifier, URIRef):
                        graphs.append(g)
                    else:
                        default_graph += g
            default_graph_id = default_graph.identifier
        else:
            graphs = [graph]
            default_graph_id = graph.identifier

        self._bnode_usages = Counter(
            o for g in graphs for o in g.objects() if isinstance(o, BNode)
        )
        # A cell can be described in another graph only when there is one.
        self._bnode_subject_graphs = (
            Counter(
                s
                for g in graphs
                for s in g.subjects(unique=True)
                if isinstance(s, BNode)
            )
            if len(graphs) > 1
            else None
        )

        context = self.context

        objs: list[Any] = []
        # The default graph's nodes by "@id", for a graph named like one.
        default_nodes: dict[Any, dict[str, Any]] = {}
        for g in graphs:
            graphname = None
            if g.identifier != default_graph_id:
                if isinstance(g.identifier, URIRef):
                    graphname = context.shrink_iri(g.identifier)
                else:
                    graphname = g.identifier.n3()

            nodes = self.from_graph(g)

            # The name of a graph named by the base IRI shrinks to "".
            if graphname is None:
                # The default graph's nodes go into the result itself (Serialize
                # RDF as JSON-LD Algorithm, JSON-LD 1.1 Processing Algorithms
                # and API, section 8.4). Wrapped in "@graph" without "@id" they
                # would be a graph named by a new blank node (section 7.2.2).
                objs.extend(nodes)
                default_nodes.update((node[context.id_key], node) for node in nodes)
                continue
            if not nodes:
                continue
            # A named graph is written into the default graph's node of the
            # same name, if there is one, else into a node of its own.
            node = default_nodes.get(graphname)
            if node is None:
                node = {context.id_key: graphname}
                objs.append(node)
            node[context.graph_key] = nodes

        if len(objs) == 1 and self.context.active:
            objs = objs[0]

        return objs

    def from_graph(self, graph: Graph):
        nodemap: dict[Any, Any] = {}
        self._pending_nodes = []
        self._rejected_lists = set()
        list_cells: set[Identifier] = set()
        self._list_cells = list_cells
        written: set[Identifier] = set()
        self._written_nodes = written

        try:
            subjects = list(graph.subjects(unique=True))
            for s in subjects:
                ## only iri:s and unreferenced (rest will be promoted to top if needed)
                if isinstance(s, URIRef) or (
                    isinstance(s, BNode) and not any(graph.subjects(None, s))
                ):
                    self.process_subject(graph, s, nodemap)
            self._process_pending_nodes(graph, nodemap)

            # Blank nodes that only refer to each other have no entry point
            # above. Every subject is written (section 8.4), so start from each
            # one not yet written; its cycle follows through the references.
            # Cells of the chains accepted so far are inlined already. The
            # other cells come last, so that a node owning a list is written
            # before its cells whatever order the store yields them in, unless
            # that node is a list cell itself. A cell written here before its
            # referrer is refused by to_collection, so the referrer writes a
            # reference to it instead.
            cells = set(graph.subjects(RDF.first))
            for s in sorted(subjects, key=cells.__contains__):
                if isinstance(s, BNode) and s not in list_cells and s not in written:
                    self.process_subject(graph, s, nodemap)
                    self._process_pending_nodes(graph, nodemap)

            return list(nodemap.values())
        finally:
            self._rejected_lists = None
            self._list_cells = None
            self._written_nodes = None

    def _process_pending_nodes(self, graph: Graph, nodemap: dict[Any, Any]) -> None:
        # Explicit blank-node chains can be arbitrarily long. Process their
        # descriptions iteratively instead of recursing through each reference.
        while self._pending_nodes:
            self.process_subject(graph, self._pending_nodes.pop(), nodemap)

    def process_subject(self, graph: Graph, s: IdentifiedNode, nodemap):
        if isinstance(s, URIRef):
            node_id = self.context.shrink_iri(s)
        elif isinstance(s, BNode):
            node_id = s.n3()
        else:
            # This does not seem right, this probably should be an error.
            node_id = None

        # used_as_object = any(graph.subjects(None, s))
        if node_id in nodemap:
            return None

        node = {}
        node[self.context.id_key] = node_id
        nodemap[node_id] = node
        if self._written_nodes is not None:
            self._written_nodes.add(s)

        writer = self
        if self._has_scoped_contexts:
            writer = self._node_converter(graph, s)
        type_key = None if writer is self else self._shared_type_key(writer.context)
        for p, o in graph.predicate_objects(s):
            # The types are read before the contexts they select.
            if writer is not self and p == RDF.type and isinstance(o, (URIRef, BNode)):
                self.add_to_node(
                    graph, s, RDF.type, o, node, nodemap, type_key=type_key
                )
            else:
                # type error: Argument 3 to "add_to_node" of "Converter" has incompatible type "Node"; expected "IdentifiedNode"
                # type error: Argument 4 to "add_to_node" of "Converter" has incompatible type "Node"; expected "Identifier"
                writer.add_to_node(graph, s, p, o, node, nodemap)  # type: ignore[arg-type]

        return node

    def _shared_type_key(self, node_context: Context) -> str:
        """Return a key expanding to `@type` in both outer and node contexts."""
        node_keys = set(node_context.get_keys(TYPE))
        for key in self.context.get_keys(TYPE):
            if key in node_keys:
                return key
        return TYPE

    def _node_converter(self, graph: Graph, s: IdentifiedNode) -> Converter:
        """Return the converter for the properties of `s`.

        A reader applies the type-scoped context of each term `@type` holds,
        in lexicographical order, to the properties of the node (Expansion
        Algorithm, JSON-LD 1.1 Processing Algorithms and API, section 5.1.2,
        step 11). These contexts do not propagate, unless they set
        `@propagate` to true: list objects are read in the context the
        result reverts to (step 7).
        """
        if self.use_rdf_type or self._find_node_term(RDF.type, None) is not None:
            return self
        types = tuple(
            sorted(
                {
                    self.context.to_symbol(o)
                    for o in graph.objects(s, RDF.type)
                    if isinstance(o, URIRef)
                }
            )
        )
        context = self._type_contexts.get(types)
        if context is None:
            # The parser's own step, so that the output reads back alike.
            node = {self.context.type_key: list(types)}
            context = self.context.get_context_for_type(node)
            self._type_contexts[types] = context
        return self._with_context(context, context.reverted(), context)

    def _with_context(
        self,
        context: Context,
        list_context: Context,
        node_context: Context | None = None,
    ) -> Converter:
        """Return a converter that writes values in `context`.

        It writes list objects in `list_context`, checks map-entry reversion
        against `node_context`, and shares the state of this converter.
        """
        if node_context is None:
            node_context = context
        if (
            context is self.context
            and list_context is self._list_context
            and node_context is self._node_context
        ):
            return self
        converter = copy.copy(self)
        converter.context = context
        converter._list_context = list_context
        converter._node_context = node_context
        return converter

    def _scoped(self, context: Context, term: Term) -> Context:
        """Return `context` with the property-scoped context of `term` applied."""
        if term.context is UNDEF:
            return context
        # Kept alive by the contexts that hold them, the ids are unique.
        key = (id(context), id(term))
        scoped = self._scoped_contexts.get(key)
        if scoped is None:
            scoped = context.get_context_for_term(term)
            self._scoped_contexts[key] = scoped
        return scoped

    def add_to_node(
        self,
        graph: Graph,
        s: IdentifiedNode,
        p: IdentifiedNode,
        o: Identifier,
        s_node: dict[str, Any],
        nodemap,
        type_key: str | None = None,
    ):
        context = self.context

        collection = None
        if isinstance(o, Literal):
            datatype = _written_datatype(o)
            language = o.language
            term = context.find_term(str(p), datatype, language=language)
        else:
            term = self._find_node_term(p, None)
            if graph.value(o, RDF.first) is not None:
                # find_term ranks terms differently for LIST: it can return an
                # @list term, and it skips @set terms. That choice applies only
                # to a chain that can be written as @list. Walk the chain only
                # when the choice differs, or when the term coerces to @vocab,
                # which a list object under it would apply to its members. So
                # explicitly written cells do not rescan their suffixes.
                list_term = self._find_node_term(p, LIST)
                if list_term is not None and (
                    list_term is not term or list_term.type == VOCAB
                ):
                    collection = self.to_collection(graph, o)
                    if collection is not None:
                        term = self._find_list_term(graph, p, list_term, collection)
                        # An @list container term holds one list: its value
                        # is the list. Only a list is written under its key,
                        # so a key already present holds one. A further list
                        # goes under a plain term, or under the IRI or compact
                        # IRI, as a list object.
                        if (
                            term is not None
                            and LIST in term.container
                            and term.name in s_node
                        ):
                            term = self._find_plain_term(p)

        node = None
        use_set = not context.active
        writer = self

        if term:
            p_key = term.name
            # The value is read in the scoped context of the term (Expansion
            # Algorithm, section 5.1.2, steps 3, 4.2 and 8).
            if term.context is not UNDEF:
                writer = self._with_context(
                    self._scoped(context, term),
                    self._scoped(self._list_context, term),
                    context,
                )

            if term.type:
                # A chain written as a list is not coerced: its term was
                # chosen for its members.
                if collection is None:
                    node = writer.type_coerce(o, term.type)
            # type error: "Identifier" has no attribute "language"
            elif term.language and o.language == term.language:  # type: ignore[attr-defined]
                node = str(o)
            # type error: Right operand of "and" is never evaluated
            elif (
                writer.context.language
                and isinstance(o, Literal)
                and (term.language is None and o.language is None)
            ):
                node = str(o)

            if LIST in term.container and collection is not None:
                node = []
                for v in collection:
                    member = writer.type_coerce(v, term.type)
                    if member is None:
                        member = writer.to_raw_value(graph, s, v, nodemap)
                    node.append(member)
                if term.type == ID:
                    self._pending_nodes.extend(
                        v
                        for v in collection
                        if isinstance(v, BNode) and any(graph.predicate_objects(v))
                    )
            elif LANG in term.container and language:
                self._add_value(
                    s_node.setdefault(p_key, {}),
                    language,
                    str(o),
                    SET in term.container,
                )
                return
            elif SET in term.container:
                use_set = True

        else:
            p_key = context.to_symbol(p)
            # TODO: for coercing curies - quite clumsy; unify to_symbol and find_term?
            key_term = context.terms.get(p_key)
            # A term named like the key reads the value with its own type,
            # container, direction, language or scoped context, so the value
            # goes under the full IRI instead.
            if key_term and (
                key_term.type
                or key_term.container
                or key_term.reverse
                or key_term.language is not UNDEF
                or key_term.context is not UNDEF
            ):
                p_key = p
            # Only an IRI or a blank node identifier can be a value of "@type"
            # (section 8.4.2, step 5.7.5); a literal stays under rdf:type.
            if (
                not term
                and p == RDF.type
                and not self.use_rdf_type
                and isinstance(o, (URIRef, BNode))
            ):
                node = context.to_symbol(o) if isinstance(o, URIRef) else o.n3()
                p_key = type_key or context.type_key

        if node is None:
            if collection is not None:
                # The chain is walked already; write it without a second walk.
                node = writer._list_object(graph, s, collection, nodemap)
            else:
                node = writer.to_raw_value(graph, s, o, nodemap)
        elif isinstance(o, BNode) and not (term and LIST in term.container):
            # Coercion and "@type" emit only the reference; preserve its
            # description too.
            if any(graph.predicate_objects(o)):
                self._pending_nodes.append(o)

        self._add_value(s_node, p_key, node, use_set)

    @staticmethod
    def _add_value(obj: dict[str, Any], key: str, value: Any, as_array: bool) -> None:
        """Add `value` to the values of `key` in `obj`.

        This is the add value step that the Compaction Algorithm uses (JSON-LD
        1.1 Processing Algorithms and API, section 1.4.1). Whether `key`
        already has a value is a question about the key: the value can be
        falsy, such as 0, "" or false written as a bare JSON value, a falsy
        typed literal, or "" for an IRI equal to the base.
        """
        if key in obj:
            values = obj[key]
            if not isinstance(values, list):
                obj[key] = values = [values]
            values.append(value)
        elif as_array:
            obj[key] = [value]
        else:
            obj[key] = value

    def _find_node_term(self, p: IdentifiedNode, container: Optional[str]):
        """Return the context term for `p` with a node object, or None."""
        for coercion in (ID, VOCAB, UNDEF):
            # type error: Argument 2 to "find_term" of "Context" has incompatible type "object"; expected "Union[str, Defined, None]"
            # type error: Argument 3 to "find_term" of "Context" has incompatible type "Optional[str]"; expected "Union[Defined, str]"
            term = self.context.find_term(str(p), coercion, container)  # type: ignore[arg-type]
            if term:
                return term
        return None

    def _find_plain_term(self, p: IdentifiedNode) -> Optional[Term]:
        """Return the context term for `p` that can hold a list object, or None.

        A list object fits a term without a type whose container is at most
        `@set`: a coercing term would apply its coercion to the members, and
        a map container (`@index`, `@id`, `@type` or `@graph`) would read the
        list object as a map.
        """
        term = self.context.find_term(str(p), UNDEF, UNDEF)
        if term is not None and not term.type and term.container <= {SET}:
            return term
        return None

    def _find_list_term(
        self,
        graph: Graph,
        p: IdentifiedNode,
        list_term: Term,
        members: list[_ObjectType],
    ) -> Optional[Term]:
        """Return the context term for `p` to write a list of `members` under.

        `list_term` is the term `find_term` ranks first for the `@list`
        container: by coercion, `@id`, then `@vocab`, then none, and with or
        without `@list`. A term that coerces to `@id` or `@vocab` fits a list
        of node references only: a literal member written under it would be
        read back as an IRI. A nested list keeps the list off such a term
        too: under `@vocab` its own literal members would take the coercion,
        and under `@id` it would be written as a reference to explicit cells.
        Any other list takes an `@list` term without a type, else a plain
        term, else none, so that it is written under the property IRI.
        """
        if not list_term.type or all(
            isinstance(member, URIRef)
            or (isinstance(member, BNode) and graph.value(member, RDF.first) is None)
            for member in members
        ):
            return list_term
        term = self.context.find_term(str(p), UNDEF, LIST)
        if term is not None and LIST in term.container:
            return term
        return self._find_plain_term(p)

    def type_coerce(self, o: Identifier, coerce_type: str):
        if coerce_type == ID:
            if isinstance(o, URIRef):
                return self.context.shrink_iri(o)
            elif isinstance(o, BNode):
                return o.n3()
            else:
                return o
        elif coerce_type == VOCAB and isinstance(o, URIRef):
            return self.context.to_symbol(o)
        elif isinstance(o, Literal) and _written_datatype(o) == coerce_type:
            return o
        else:
            return None

    def _map_context(self, keyword: str) -> tuple[Context, str]:
        """Return `(context, key)` for a node reference or value object.

        Mirrors Expansion steps 7 and 8: if `key` is not recognized as
        `keyword` in `self._node_context`, the parser reverts the type-scoped
        context before applying the property-scoped context, reading the map
        in `self._list_context`.
        """
        context = self.context
        key = context.get_key(keyword)
        if context is self._list_context or key in self._node_context.get_keys(keyword):
            return context, key
        if key in self._list_context.get_keys(keyword):
            return self._list_context, key
        return context, keyword

    def _reverted_key(
        self, context: Context, keyword: str, *blocked_keywords: str
    ) -> str:
        """Return a key for `keyword` in `context` that does not block reversion."""
        if context is self.context:
            return context.get_key(keyword)
        blocked = {
            k for kw in blocked_keywords for k in self._node_context.get_keys(kw)
        }
        for key in context.get_keys(keyword):
            if key not in blocked:
                return key
        return keyword

    def to_raw_value(
        self, graph: Graph, s: IdentifiedNode, o: Identifier, nodemap: dict[str, Any]
    ):
        context = self.context
        coll = self.to_collection(graph, o)
        if coll is not None:
            return self._list_object(graph, s, coll, nodemap)
        elif isinstance(o, BNode):
            self._pending_nodes.append(o)
            _, id_key = self._map_context(ID)
            return {id_key: o.n3()}
        elif isinstance(o, URIRef):
            # TODO: embed if o != startnode (else reverse)
            map_context, id_key = self._map_context(ID)
            return {id_key: map_context.shrink_iri(o)}
        elif isinstance(o, Literal):
            # TODO: if compact
            native = (
                self.use_native_types
                and o.datatype in PLAIN_LITERAL_TYPES
                and self._reads_back_as_itself(o)
            )
            if native:
                v = o.toPython()
            else:
                v = str(o)
            if _written_datatype(o):
                if native and self.context.active:
                    return v
                map_context, value_key = self._map_context(VALUE)
                type_key = self._reverted_key(map_context, TYPE, VALUE)
                return {
                    type_key: map_context.to_symbol(o.datatype),
                    value_key: v,
                }
            elif o.language and o.language != context.language:
                map_context, value_key = self._map_context(VALUE)
                lang_key = self._reverted_key(map_context, LANG, VALUE)
                return {lang_key: o.language, value_key: v}
            # type error: Right operand of "and" is never evaluated
            elif not context.active or context.language and not o.language:
                _, value_key = self._map_context(VALUE)
                return {value_key: v}
            else:
                return v

    @staticmethod
    def _reads_back_as_itself(o: Literal) -> bool:
        """Whether `o`, written as a native JSON value, is read back unchanged.

        A reader types a JSON number by its value (see `number_datatype`): the
        double 1.0 would come back as the integer 1. Many JSON parsers read
        numbers as doubles, so an integer beyond 2^53 - 1 in magnitude would
        lose digits (RFC 8259, section 6). A JSON-LD reader rounds a double
        to 16 significant digits, so a double that needs 17 would come back
        as another one. An ill-typed literal, or a number that is not finite,
        has no such JSON form. Any of these is written with its lexical form
        instead.
        """
        if o.ill_typed:
            return False
        if o.datatype in (XSD.integer, XSD.double):
            value = o.toPython()
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            if number_datatype(value) != o.datatype:
                return False
            if isinstance(value, int):
                return abs(value) <= _MAX_INTEROPERABLE_INTEGER
            # A reader rounds a double to 15 digits after the point (JSON-LD
            # 1.1 API, section 8.6), as the parser's _double_lexical does.
            return math.isfinite(value) and float(f"{value:.15E}") == value
        return True

    def _list_object(
        self,
        graph: Graph,
        s: IdentifiedNode,
        members: list[_ObjectType],
        nodemap: dict[str, Any],
    ) -> dict[str, Any]:
        """Return a list object holding the raw values of `members`."""
        writer = self._with_context(self._list_context, self._list_context)
        list_key = self._reverted_key(writer.context, LIST, ID, VALUE)
        return {
            list_key: [
                # type error: Argument 3 to "to_raw_value" of "Converter" has incompatible type "Node"; expected "Identifier"
                writer.to_raw_value(graph, s, member, nodemap)  # type: ignore[arg-type]
                for member in members
            ]
        }

    def _usages(self, graph: Graph, node: Identifier) -> int:
        """Count the statements whose object is `node`.

        Inside `convert` this covers every graph being converted; called on
        its own, `graph` is taken to be the whole input.
        """
        if self._bnode_usages is None:
            return len(list(graph.subject_predicates(node)))
        return self._bnode_usages[node]

    def _is_subject_in_several_graphs(self, node: Identifier) -> bool:
        """Whether `node` is a subject in more than one graph being converted.

        `convert` counts this for a dataset with more than one graph. For a
        single graph nothing is counted, and the answer is False.
        """
        if self._bnode_subject_graphs is None:
            return False
        return self._bnode_subject_graphs[node] > 1

    def to_collection(self, graph: Graph, l_: Identifier):
        """Return the members of the `rdf:List` headed by `l_`, or None.

        None means the chain must not be written as `@list`. Besides a
        malformed or cyclic chain, that includes a chain any of whose cells,
        the head included, is the object of more than one statement in any of
        the graphs being converted. `@list` inlines the cells at a single
        reference and writes them nowhere else, so another reference would be
        left pointing at a node the output never defines. This is the
        "referenced once" condition of the Serialize RDF as JSON-LD Algorithm
        (JSON-LD 1.1 Processing Algorithms and API, section 8.4).

        A cell that is the subject of a statement in another graph is refused
        for the same reason: parsing `@list` creates fresh cells, so that
        statement would end up describing a node that is no longer the cell.
        Section 8.4 checks a cell's entries within its own graph only, but
        explicit `rdf:first`/`rdf:rest` is always valid, so nothing is lost by
        refusing.

        During a graph conversion the cells of every accepted chain are
        recorded: such a chain is written inline, so its cells need no node
        objects of their own. A cell that already has a node object, because
        a cycle led to it before its referrer, is refused, and the referrer
        writes a reference to it.
        """
        rejected = self._rejected_lists
        if rejected is None:
            rejected = set()
        written = self._written_nodes
        if written is None:
            written = set()
        if l_ in rejected:
            return None
        if l_ != RDF.nil and graph.value(l_, RDF.first) is None:
            return None
        list_nodes: list[_ObjectType] = []
        chain: set[Identifier] = set()
        while True:
            if l_ == RDF.nil:
                if self._list_cells is not None:
                    self._list_cells.update(chain)
                return list_nodes
            if (
                l_ in chain
                or l_ in rejected
                or l_ in written
                or isinstance(l_, URIRef)
                or self._usages(graph, l_) != 1
                or self._is_subject_in_several_graphs(l_)
            ):
                break
            chain.add(l_)
            entries = self._list_cell_entries(graph, l_)
            if entries is None:
                break
            first, rest = entries
            list_nodes.append(first)
            # type error: Incompatible types in assignment (expression has type "Node", variable has type "Identifier")
            l_ = rest  # type: ignore[assignment]

        # Every visited prefix reaches the same invalid suffix. Remember only
        # these rejections, so explicit cells do not repeatedly scan that suffix.
        rejected.update(chain)
        return None

    @staticmethod
    def _list_cell_entries(
        graph: Graph, cell: Identifier
    ) -> Optional[tuple[_ObjectType, _ObjectType]]:
        """Return the `rdf:first` and `rdf:rest` values of a list cell, or None.

        A cell has exactly one `rdf:first` and one `rdf:rest`, and nothing else
        besides `rdf:type rdf:List` (Serialize RDF as JSON-LD Algorithm,
        JSON-LD 1.1 Processing Algorithms and API, section 8.4). The entries
        are tested for presence, not their values for truth: 0, "" and false
        are members like any other.
        """
        first: Optional[_ObjectType] = None
        rest: Optional[_ObjectType] = None
        for p, o in graph.predicate_objects(cell):
            if p == RDF.first and first is None:
                first = o
            elif p == RDF.rest and rest is None:
                rest = o
            elif p != RDF.type or o != RDF.List:
                return None
        if first is None or rest is None:
            return None
        return first, rest
