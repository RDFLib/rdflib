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

from ..shared.jsonld.context import UNDEF, Context, Defined, Term
from ..shared.jsonld.keys import (
    CONTEXT,
    GRAPH,
    ID,
    JSON,
    LANG,
    LIST,
    NONE,
    SET,
    VOCAB,
)
from ..shared.jsonld.util import _HAS_ORJSON, json, number_datatype, orjson

__all__ = ["JsonLDSerializer", "from_rdf"]


PLAIN_LITERAL_TYPES = {XSD.boolean, XSD.integer, XSD.double, XSD.string}

"""List of RDF types, which correspond to a native JSON type."""

# The largest integer that JSON parsers agree on (RFC 8259, section 6).
_MAX_INTEROPERABLE_INTEGER = 2**53 - 1

# Avoid a namespace lookup for every node reference.
_RDF_NIL = RDF.nil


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
            context: context data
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
        # Term for an empty list, by context and property IRI; built on
        # first use. Keyed by the context object, which it keeps alive.
        self._empty_list_index: dict[Context, dict[str, Term]] = {}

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

        for p, o in graph.predicate_objects(s):
            # type error: Argument 3 to "add_to_node" of "Converter" has incompatible type "Node"; expected "IdentifiedNode"
            # type error: Argument 4 to "add_to_node" of "Converter" has incompatible type "Node"; expected "Identifier"
            self.add_to_node(graph, s, p, o, node, nodemap)  # type: ignore[arg-type]

        return node

    def add_to_node(
        self,
        graph: Graph,
        s: IdentifiedNode,
        p: IdentifiedNode,
        o: Identifier,
        s_node: dict[str, Any],
        nodemap,
    ):
        context = self.context

        collection = None
        if isinstance(o, Literal):
            datatype = _written_datatype(o)
            language = o.language
            term = context.find_term(str(p), datatype, language=language)
        else:
            # rdf:nil as a type is the class IRI, written under @type.
            empty = o == _RDF_NIL and (p != RDF.type or self.use_rdf_type)
            if empty or graph.value(o, RDF.first) is not None:
                # A well-formed list, the empty one included, is written as a
                # list object (JSON-LD 1.1 API, 8.4 step 6.4), under the term
                # chosen for its members.
                collection = self.to_collection(graph, o)
            if collection is None:
                term = self._find_node_term(p)
            else:
                term = self._find_list_term(graph, p, collection)
                # An @list container term holds one list: its value
                # is the list. Only a list is written under its key,
                # so a key already present holds one. A further list
                # goes under a plain term, or under the IRI or compact
                # IRI, as a list object.
                if term is not None and LIST in term.container and term.name in s_node:
                    term = self._find_plain_term(p)
                # The inverse lookup may still contain a redefined term.
                if term and context.terms.get(term.name) is not term:
                    term = None

        node = None
        use_set = not context.active

        if term:
            p_key = term.name

            if term.type:
                # A chain written as a list is not coerced: its term was
                # chosen for its members.
                if collection is None:
                    node = self.type_coerce(o, term.type)
            elif (
                isinstance(o, Literal) and term.language and o.language == term.language
            ):
                node = str(o)
            # type error: Right operand of "and" is never evaluated
            elif (
                context.language
                and isinstance(o, Literal)
                and (term.language is None and o.language is None)
            ):
                node = str(o)

            if LIST in term.container and collection is not None:
                node = []
                for v in collection:
                    member = None
                    if term.type:
                        member = self.type_coerce(v, term.type)
                    elif (
                        isinstance(v, Literal)
                        and term.language
                        and v.language == term.language
                    ):
                        member = str(v)
                    elif (
                        context.language
                        and isinstance(v, Literal)
                        and term.language is None
                        and v.language is None
                        and not _written_datatype(v)
                    ):
                        member = str(v)
                    if member is None:
                        member = self.to_raw_value(graph, s, v, nodemap)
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
                or (collection is not None and key_term.id != str(p))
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
                p_key = context.type_key

        if node is None:
            if collection is not None:
                # The chain is walked already; write it without a second walk.
                node = self._list_object(graph, s, collection, nodemap)
            else:
                node = self.to_raw_value(graph, s, o, nodemap)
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

    def _find_node_term(self, p: IdentifiedNode) -> Optional[Term]:
        """Return the context term for `p` with a node object, or None."""
        for coercion in (ID, VOCAB, UNDEF):
            term = self.context.find_term(str(p), coercion)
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
        if (
            term is not None
            and not term.type
            and term.container <= {SET}
            and term.context is UNDEF
        ):
            return term
        return None

    def _find_list_term(
        self, graph: Graph, p: IdentifiedNode, members: list[_ObjectType]
    ) -> Optional[Term]:
        """Return the context term for `p` to write a list of `members` under.

        This is Term Selection (JSON-LD 1.1 API, 4.4) for a list object, with
        the preferences IRI Compaction (6.2, step 4) gives it: the `@list`
        container, then none; in each, a term with the type or language all
        members share (see `_common_type_or_language`), then a term without a
        type. Node references share `@id`; literals share their datatype or
        language. Members of different types or languages, or a nested list,
        leave none: under `@id` a nested list would be written as a reference
        to explicit cells. An empty list fits a term of any type (`@any`).

        Where no term fits, a list of node references takes a term typed
        `@vocab`, which reads it back the same, and any list takes a plain
        term (see `_find_plain_term`); else it goes under the property IRI.
        """
        if not members:
            term = self._empty_list_terms().get(str(p))
            return term if term is not None else self._find_plain_term(p)
        common = self._common_type_or_language(graph, members)
        values = dict.fromkeys((common, UNDEF))
        candidates: list[tuple[str | Defined, str | Defined | None]] = [
            (c, v) for c in (LIST, UNDEF) for v in values
        ]
        if common == ID:
            candidates += [(LIST, VOCAB), (UNDEF, VOCAB)]
        for container, value in candidates:
            term = self.context.find_term(str(p), value, container)
            # find_term falls back to other terms; take only an exact match.
            if (
                term is not None
                and (term.type or term.language) == value
                and term.container == ({LIST} if container else set())
                # A scoped context would be read for the members, which are
                # not written in it.
                and term.context is UNDEF
            ):
                return term
        return self._find_plain_term(p)

    def _empty_list_terms(self) -> dict[str, Term]:
        """Return the term for an empty list, by property IRI.

        Any type fits an empty list (`@any`), so this is the first term with
        `@list`, else without a container; like the inverse context (4.3),
        the shortest name, then the least. A JSON literal term would read
        the list as JSON. The index is built once for each context.
        """
        index = self._empty_list_index.get(self.context)
        if index is None:

            def rank(term: Term) -> tuple[bool, int, str]:
                return LIST not in term.container, len(term.name), term.name

            index = {}
            for term in self.context._lookup.values():
                if (
                    term.id is None
                    # Redefining a name can leave its old inverse lookup entry.
                    or self.context.terms.get(term.name) is not term
                    # Object-form @type aliases are stored as rdf:type with
                    # @vocab coercion. A list object is not a valid @type.
                    or (term.id == str(RDF.type) and term.type == VOCAB)
                    or term.reverse
                    or term.type == JSON
                    or term.context is not UNDEF
                    or term.container not in ({LIST}, set())
                ):
                    continue
                best = index.get(term.id)
                if best is None or rank(term) < rank(best):
                    index[term.id] = term
            self._empty_list_index[self.context] = index
        return index

    @staticmethod
    def _common_type_or_language(
        graph: Graph, members: list[_ObjectType]
    ) -> str | Defined | None:
        """Return the type or language that all `members` share, as the key
        `Context.find_term` takes, or UNDEF if they share none.

        This is step 4.7 of IRI Compaction (JSON-LD 1.1 API, 6.2): a node
        reference has the type `@id`, a literal its datatype, or else its
        language, or else none (`@null`, the key None). Only a literal can
        conflict with the common language. A nested list leaves no common
        type or language: its own members would take the term's coercion.
        """
        common_type: Optional[str] = None
        common_language: Optional[str] = None
        for member in members:
            item_type = item_language = NONE
            if isinstance(member, Literal):
                datatype = _written_datatype(member)
                if member.language:
                    item_language = member.language
                elif datatype:
                    item_type = datatype
                else:
                    item_language = "@null"
            elif (
                isinstance(member, BNode) and graph.value(member, RDF.first) is not None
            ):
                return UNDEF
            else:
                item_type = ID
            if common_language is None:
                common_language = item_language
            elif item_language != common_language and isinstance(member, Literal):
                common_language = NONE
            if common_type is None:
                common_type = item_type
            elif item_type != common_type:
                common_type = NONE
            if common_language == NONE and common_type == NONE:
                break
        common = common_type if common_type != NONE else common_language
        if common == NONE:
            return UNDEF
        return None if common == "@null" else common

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
        elif (
            coerce_type
            and isinstance(o, Literal)
            and _written_datatype(o) == coerce_type
        ):
            return o
        else:
            return None

    def to_raw_value(
        self, graph: Graph, s: IdentifiedNode, o: Identifier, nodemap: dict[str, Any]
    ):
        context = self.context
        coll = self.to_collection(graph, o)
        if coll is not None:
            return self._list_object(graph, s, coll, nodemap)
        elif isinstance(o, BNode):
            self._pending_nodes.append(o)
            return {context.id_key: o.n3()}
        elif isinstance(o, URIRef):
            # TODO: embed if o != startnode (else reverse)
            return {context.id_key: context.shrink_iri(o)}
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
                return {
                    context.type_key: context.to_symbol(o.datatype),
                    context.value_key: v,
                }
            elif o.language and o.language != context.language:
                return {context.lang_key: o.language, context.value_key: v}
            # type error: Right operand of "and" is never evaluated
            elif not context.active or context.language and not o.language:
                return {context.value_key: v}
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
        return {
            self.context.list_key: [
                # type error: Argument 3 to "to_raw_value" of "Converter" has incompatible type "Node"; expected "Identifier"
                self.to_raw_value(graph, s, member, nodemap)  # type: ignore[arg-type]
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
        if l_ != _RDF_NIL and graph.value(l_, RDF.first) is None:
            return None
        list_nodes: list[_ObjectType] = []
        chain: set[Identifier] = set()
        while True:
            if l_ == _RDF_NIL:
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

    def _list_cell_entries(
        self, graph: Graph, cell: Identifier
    ) -> Optional[tuple[_ObjectType, _ObjectType]]:
        """Return the `rdf:first` and `rdf:rest` values of a list cell, or None.

        A cell has exactly one `rdf:first` and one `rdf:rest`, and nothing else
        besides an `@type` of `rdf:List` (Serialize RDF as JSON-LD Algorithm,
        JSON-LD 1.1 Processing Algorithms and API, section 8.4). With
        `use_rdf_type`, `rdf:type` is a property rather than `@type`, so a
        typed cell is not a list cell. The entries are tested for presence,
        not their values for truth: 0, "" and false are members like any other.
        """
        first: Optional[_ObjectType] = None
        rest: Optional[_ObjectType] = None
        for p, o in graph.predicate_objects(cell):
            if p == RDF.first and first is None:
                first = o
            elif p == RDF.rest and rest is None:
                rest = o
            elif self.use_rdf_type or p != RDF.type or o != RDF.List:
                return None
        if first is None or rest is None:
            return None
        return first, rest
