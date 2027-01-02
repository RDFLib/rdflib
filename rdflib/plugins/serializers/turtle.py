"""
Turtle RDF graph serializer for RDFLib.
See https://www.w3.org/TR/turtle/ for the Turtle 1.1 syntax specification.

"""

from __future__ import annotations

import warnings
from typing import (
    IO,
    Any,
)

from rdflib.compare import to_canonical_graph
from rdflib.exceptions import Error
from rdflib.graph import Graph, _TripleType
from rdflib.namespace import RDF
from rdflib.term import BNode, Literal, Node, URIRef

from .origturtle import RecursiveSerializer

__all__ = ["RecursiveSerializer", "TurtleSerializer"]

SUBJECT = 0
VERB = 1
OBJECT = 2

_GEN_QNAME_FOR_DT = False
_SPACIOUS_OUTPUT = False


class TurtleSerializer(RecursiveSerializer):
    """Default Turtle serialization format. Uses Turtle 1.1 conventions.

    When the optional parameter `canon` is set to `True`, the graph is canonicalized
    before serialization. This normalizes blank node identifiers and allows for
    deterministic serialization of the graph. Useful when consistent outputs are required.
    """

    short_name = "turtle"
    indent_string = "    "

    def __init__(self, store: Graph):
        self._canon = False
        self._ns_rewrite: dict[str, str] = {}
        super(TurtleSerializer, self).__init__(store)
        self.keywords: dict[Node, str] = {RDF.type: "a"}
        self.reset()
        self.stream = None
        self._spacious: bool = _SPACIOUS_OUTPUT

    def add_namespace(self, prefix, namespace):
        # Turtle does not support prefixes that start with _
        # if they occur in the graph, rewrite to p_blah
        # this is more complicated since we need to make sure p_blah
        # does not already exist. And we register namespaces as we go, i.e.
        # we may first see a triple with prefix _9 - rewrite it to p_9
        # and then later find a triple with a "real" p_9 prefix

        # so we need to keep track of ns rewrites we made so far.

        if (prefix > "" and prefix[0] == "_") or self.namespaces.get(
            prefix, namespace
        ) != namespace:
            if prefix not in self._ns_rewrite:
                p = "p" + prefix
                while p in self.namespaces:
                    p = "p" + p
                self._ns_rewrite[prefix] = p

            prefix = self._ns_rewrite.get(prefix, prefix)

        super(TurtleSerializer, self).add_namespace(prefix, namespace)
        return prefix

    def canonize(self):
        """Apply canonicalization to the store.

        This normalizes blank node identifiers and allows for deterministic
        serialization of the graph.
        """
        if not self._canon:
            return

        namespace_manager = self.store.namespace_manager
        # Canonicalize the same triples as non-canonical output; Dataset iterates quads.
        triples = Graph()
        triples += self.store.triples((None, None, None))
        store = to_canonical_graph(triples)
        content = store.serialize(format="application/n-triples")
        lines = content.split("\n")
        lines.sort()
        graph = Graph()
        graph.parse(
            data="\n".join(lines), format="application/n-triples", skolemize=True
        )
        graph = graph.de_skolemize()
        graph.namespace_manager = namespace_manager
        self.store = graph

    def reset(self):
        super(TurtleSerializer, self).reset()
        # typing as dict[None, None] because nothing seems to be using it
        self._shortNames: dict[None, None] = {}
        self._started = False
        self._ns_rewrite = {}
        self._work_stack: list[tuple[Any, ...]] | None = None
        cls = type(self)
        self._drain_predicate_list = (
            cls.predicate_list is not TurtleSerializer.predicate_list
        )
        self._drain_object_list = cls.object_list is not TurtleSerializer.object_list
        self._drain_do_list = cls.do_list is not TurtleSerializer.do_list
        self._drain_p_squared = (
            cls.p_squared is not TurtleSerializer.p_squared
            or cls.path is not TurtleSerializer.path
            or cls.verb is not TurtleSerializer.verb
        )
        self.canonize()

    def serialize(
        self,
        stream: IO[bytes],
        base: str | None = None,
        encoding: str | None = None,
        spacious: bool | None = None,
        **kwargs: Any,
    ) -> None:
        self._canon = kwargs.get("canon", False)
        self.reset()
        self.stream = stream
        # if base is given here, use, if not and a base is set for the graph use that
        if base is not None:
            self.base = base
        elif self.store.base is not None:
            self.base = self.store.base

        if spacious is not None:
            self._spacious = spacious

        self.preprocess()
        subjects_list = self.order_subjects()

        self.start_document()

        for subject in subjects_list:
            if self.is_done(subject):
                continue
            if self.statement(subject):
                self.write("\n")

        self.end_document()

        self.base = None

    def preprocess_triple(self, triple: _TripleType) -> None:
        super(TurtleSerializer, self).preprocess_triple(triple)
        for i, node in enumerate(triple):
            if i == VERB:
                if node in self.keywords:
                    # predicate is a keyword
                    continue
                if isinstance(node, URIRef) and str(self.relativize(node)) != str(node):
                    # The predicate will be written as a relative IRI.
                    continue
            # Don't use generated prefixes for subjects and objects
            self.get_pname(node, gen_prefix=(i == VERB))
            if isinstance(node, Literal) and node._written_datatype:
                self.get_pname(node._written_datatype, gen_prefix=_GEN_QNAME_FOR_DT)
        p = triple[1]
        if isinstance(p, BNode):  # hmm - when is P ever a bnode?
            self._references[p] += 1

    def get_pname(self, uri, gen_prefix=True):
        if not isinstance(uri, URIRef):
            return None

        try:
            parts = self.store.compute_qname(uri, generate=gen_prefix)
        except Exception:
            # is the uri a namespace in itself?
            pfx = self.store.store.prefix(uri)

            if pfx is not None:
                parts = (pfx, uri, "")
            else:
                # nothing worked
                return None

        prefix, namespace, local = parts

        # To understand treatment of % character refer to Productions for terminal PLX at
        # https://www.w3.org/TR/turtle/#grammar-production-PLX
        # Only % NOT followed by two hex chars requires manual backslash escaping
        local = local.replace(r"(", r"\(").replace(r")", r"\)")
        local = self.LOCALNAME_PECRENT_CHARACTER_REQUIRING_ESCAPE_REGEX.sub(
            "\\%", local
        )

        # PName cannot end with .
        if local.endswith("."):
            return None

        prefix = self.add_namespace(prefix, namespace)

        return "%s:%s" % (prefix, local)

    def getQName(self, uri, gen_prefix=True):
        warnings.warn(
            "TurtleSerializer.getQName is deprecated, use TurtleSerializer.get_pname instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.get_pname(uri, gen_prefix)

    def start_document(self):
        self._started = True
        ns_list = sorted(self.namespaces.items())

        if self.base:
            self.write(self.indent() + "BASE <%s>\n" % self.base)
        for prefix, uri in ns_list:
            self.write(self.indent() + "PREFIX %s: <%s>\n" % (prefix, uri))
        if ns_list and self._spacious:
            self.write("\n")

    def end_document(self):
        if self._spacious:
            self.write("\n")

    def statement(self, subject):
        self.subject_done(subject)
        return self.s_squared(subject) or self.s_default(subject)

    def s_default(self, subject):
        self.write("\n" + self.indent())
        self.path(subject, SUBJECT)
        self.write("\n" + self.indent())
        self.predicate_list(subject)
        self.write("\n.")
        return True

    def s_squared(self, subject):
        if (self._references[subject] > 0) or not isinstance(subject, BNode):
            return False
        self.write("\n" + self.indent() + "[]")
        self.predicate_list(subject, newline=False)
        self.write("\n.")
        return True

    def path(self, node, position, newline=False):
        if not (
            self.p_squared(node, position) or self.p_default(node, position, newline)
        ):
            raise Error("Cannot serialize node '%s'" % (node,))

    def p_default(self, node, position, newline=False):
        if position != SUBJECT and not newline:
            self.write(" ")
        self.write(self.label(node, position))
        return True

    def label(self, node, position):
        if node == RDF.nil:
            return "()"
        if position is VERB and node in self.keywords:
            return self.keywords[node]
        if isinstance(node, Literal):
            return node._literal_n3(
                use_plain=True,
                qname_callback=lambda dt: self.get_pname(dt, _GEN_QNAME_FOR_DT),
            )
        else:
            node = self.relativize(node)

            return self.get_pname(node, position == VERB) or node.n3()

    def p_squared(
        self,
        node,
        position,
    ):
        if (
            not isinstance(node, BNode)
            or node in self._serialized
            or self._references[node] > 1
            or position == SUBJECT
        ):
            return False

        if self.is_valid_list(node):
            # this is a list
            self.depth += 2
            self.write(" (\n")
            self.depth -= 2
            self._push_or_run(
                [
                    ("write_indent_suffix", "\n", 0, ")"),
                    ("do_list", node),
                ],
                drain=self._drain_p_squared,
            )
        else:
            # this is a Blank Node
            self.subject_done(node)
            self.write("\n" + self.indent(1) + "[\n")
            self.depth += 1
            self._push_or_run(
                [
                    ("write_indent_suffix", "\n", 1, "]"),
                    ("adjust_depth", -1),
                    ("predicate_list", node, False),
                ],
                drain=self._drain_p_squared,
            )

        return True

    def is_valid_list(self, l_):
        """
        Checks if l is a valid RDF list, i.e. no nodes have other properties,
        and no node in the list (including the head) is the object of more
        than one statement.

        The second condition matters because ``( … )`` collection syntax
        inlines the whole chain at a single reference: if some other
        statement also points at one of the list's cells, that statement
        would be left referring to a node that the inline form never writes
        out on its own, and the serialization would not round-trip.
        """
        try:
            if self.store.value(l_, RDF.first) is None:
                return False
        except Exception:
            return False
        while l_:
            if l_ != RDF.nil:
                if len(list(self.store.predicate_objects(l_))) != 2:
                    return False
                if len(list(self.store.subject_predicates(l_))) != 1:
                    return False
            l_ = self.store.value(l_, RDF.rest)
        return True

    def _drain_stack(self, stack: list[tuple[Any, ...]], target_len: int) -> None:
        while len(stack) > target_len:
            frame = stack.pop()
            kind = frame[0]
            if kind == "write":
                self.write(frame[1])
            elif kind == "write_indent":
                self.write(frame[1] + self.indent(frame[2]))
            elif kind == "write_indent_suffix":
                self.write(frame[1] + self.indent(frame[2]) + frame[3])
            elif kind == "adjust_depth":
                self.depth += frame[1]
            elif kind == "path":
                self.path(frame[1], frame[2], frame[3])
            elif kind == "verb":
                self.verb(frame[1], frame[2])
            elif kind == "object_list":
                self.object_list(frame[1])
            elif kind == "predicate_list":
                self.predicate_list(frame[1], frame[2])
            elif kind == "do_list":
                self.do_list(frame[1])
            elif kind == "do_list_step":
                self._do_list_step(frame[1], frame[2])
            elif kind == "do_list_next":
                self.subject_done(frame[1])
                rest = self.store.value(frame[1], RDF.rest)
                if rest:
                    stack.append(("do_list_step", rest, frame[2] + 1))

    def _push_or_run(self, frames: list[tuple[Any, ...]], drain: bool = False) -> None:
        if self._work_stack is not None:
            target_len = len(self._work_stack)
            self._work_stack.extend(frames)
            if drain:
                self._drain_stack(self._work_stack, target_len)
            return
        self._work_stack = frames
        try:
            self._drain_stack(self._work_stack, 0)
        finally:
            self._work_stack = None

    def _do_list_step(self, l_, i: int) -> None:
        assert self._work_stack is not None
        while l_:
            item = self.store.value(l_, RDF.first)
            if item is not None:
                if i == 0:
                    self.write(self.indent(1))
                else:
                    self.write("\n" + self.indent(1))
                self._work_stack.append(("do_list_next", l_, i))
                self._work_stack.append(("path", item, OBJECT, True))
                return
            l_ = self.store.value(l_, RDF.rest)
            i += 1

    def do_list(self, l_):
        self._push_or_run([("do_list_step", l_, 0)], drain=self._drain_do_list)

    def predicate_list(self, subject, newline=False):
        properties = self.build_predicate_hash(subject)
        propList = self.sort_properties(properties)
        if len(propList) == 0:
            return
        frames: list[tuple[Any, ...]] = [("write", " ;")]
        for predicate in reversed(propList[1:]):
            frames.append(("object_list", properties[predicate]))
            frames.append(("verb", predicate, True))
            frames.append(("write_indent", " ;\n", 1))
        frames.append(("object_list", properties[propList[0]]))
        frames.append(("verb", propList[0], True))
        self.write(self.indent(1))
        self._push_or_run(frames, drain=self._drain_predicate_list)

    def verb(self, node, newline=False):
        self.path(node, VERB, newline)

    def object_list(self, objects):
        count = len(objects)
        if count == 0:
            return
        depthmod = (count == 1) and 0 or 1
        self.depth += depthmod
        frames: list[tuple[Any, ...]] = []
        if depthmod:
            frames.append(("adjust_depth", -depthmod))
        for obj in reversed(objects[1:]):
            frames.append(("path", obj, OBJECT, True))
            if not isinstance(obj, BNode):
                frames.append(("write_indent", " ,\n", 1))
            else:
                frames.append(("write", " ,"))
        first_nl = False
        if count > 1:
            if not isinstance(objects[0], BNode):
                self.write("\n" + self.indent(1))
            else:
                self.write(" ")
            first_nl = True
        frames.append(("path", objects[0], OBJECT, first_nl))
        self._push_or_run(frames, drain=self._drain_object_list)
