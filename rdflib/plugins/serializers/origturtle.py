"""
Turtle RDF graph serializer for RDFLib.
See <http://www.w3.org/TeamSubmission/turtle/> for syntax specification.
"""

from __future__ import annotations

import re
import warnings
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import (
    IO,
    TYPE_CHECKING,
    Any,
    ClassVar,
    Optional,
    TypeVar,
    Union,
)

from rdflib.exceptions import Error
from rdflib.graph import Graph
from rdflib.namespace import RDF, RDFS
from rdflib.serializer import Serializer
from rdflib.term import BNode, Literal, Node, URIRef

_StrT = TypeVar("_StrT", bound=str)

if TYPE_CHECKING:
    from rdflib.graph import _PredicateType, _SubjectType, _TripleType

__all__ = ["RecursiveSerializer", "OrigTurtleSerializer"]


class RecursiveSerializer(Serializer):
    """Base class for recursive serializers."""

    top_classes = [RDFS.Class]
    predicate_order = [RDF.type, RDFS.label]
    max_depth = 10
    indent_string = "  "
    roundtrip_prefixes: tuple[Any, ...] = ()
    LOCALNAME_PECRENT_CHARACTER_REQUIRING_ESCAPE_REGEX = re.compile(
        r"%(?![0-9A-Fa-f]{2})"
    )

    def __init__(self, store: Graph):
        super(RecursiveSerializer, self).__init__(store)
        self.stream: Optional[IO[bytes]] = None
        self.reset()

    def add_namespace(self, prefix: str, uri: URIRef) -> None:
        if prefix in self.namespaces and self.namespaces[prefix] != uri:
            raise Exception(
                "Trying to override namespace prefix %s => %s, but it's already bound to %s"
                % (prefix, uri, self.namespaces[prefix])
            )
        self.namespaces[prefix] = uri

    def check_subject(self, subject: _SubjectType) -> bool:
        """Check to see if the subject should be serialized yet"""
        if (
            (self.is_done(subject))
            or (subject not in self._subjects)
            or ((subject in self._topLevels) and (self.depth > 1))
            or (isinstance(subject, URIRef) and (self.depth >= self.max_depth))
        ):
            return False
        return True

    def is_done(self, subject: _SubjectType) -> bool:
        """Return true if subject is serialized"""
        return subject in self._serialized

    def order_subjects(self) -> list[_SubjectType]:
        seen: dict[_SubjectType, bool] = {}
        subjects: list[_SubjectType] = []

        for class_uri in self.top_classes:
            members = list(self.store.subjects(RDF.type, class_uri))
            # type error: All overload variants of "sort" of "list" require at least one argument
            members.sort()  # type: ignore[call-arg]

            subjects.extend(members)
            for member in members:
                self._topLevels[member] = True
                seen[member] = True

        recursable = [
            (isinstance(subject, BNode), self._references[subject], subject)
            for subject in self._subjects
            if subject not in seen
        ]

        recursable.sort()
        subjects.extend([subject for (isbnode, refs, subject) in recursable])

        return subjects

    def preprocess(self) -> None:
        for triple in self.store.triples((None, None, None)):
            self.preprocess_triple(triple)

    def preprocess_triple(self, spo: _TripleType) -> None:
        s, p, o = spo
        self._references[o] += 1
        self._subjects[s] = True

    def reset(self) -> None:
        self.depth = 0
        # Typed none because nothing is using it ...
        self.lists: dict[None, None] = {}
        self.namespaces: dict[str, URIRef] = {}
        self._references: defaultdict[Node, int] = defaultdict(int)
        self._serialized: dict[_SubjectType, bool] = {}
        self._subjects: dict[_SubjectType, bool] = {}
        self._topLevels: dict[_SubjectType, bool] = {}

        if self.roundtrip_prefixes:
            if hasattr(self.roundtrip_prefixes, "__iter__"):
                for prefix, ns in self.store.namespaces():
                    if prefix in self.roundtrip_prefixes:
                        self.add_namespace(prefix, ns)
            else:
                for prefix, ns in self.store.namespaces():
                    self.add_namespace(prefix, ns)

    def build_predicate_hash(
        self, subject: _SubjectType
    ) -> Mapping[_PredicateType, list[Node]]:
        """
        Build a hash key by predicate to a list of objects for the given
        subject
        """
        properties: dict[_PredicateType, list[Node]] = {}
        for s, p, o in self.store.triples((subject, None, None)):
            o_list = properties.get(p, [])
            o_list.append(o)
            properties[p] = o_list
        return properties

    def sort_properties(
        self, properties: Mapping[_PredicateType, list[Node]]
    ) -> list[_PredicateType]:
        """Take a hash from predicate uris to lists of values.
        Sort the lists of values.  Return a sorted list of properties."""
        # Sort object lists
        for prop, objects in properties.items():
            # type error: All overload variants of "sort" of "list" require at least one argument
            objects.sort()  # type: ignore[call-arg]

        # Make sorted list of properties
        prop_list: list[_PredicateType] = []
        seen: dict[_PredicateType, bool] = {}
        for prop in self.predicate_order:
            if (prop in properties) and (prop not in seen):
                prop_list.append(prop)
                seen[prop] = True
        props = list(properties.keys())
        # type error: All overload variants of "sort" of "list" require at least one argument
        props.sort()  # type: ignore[call-arg]
        for prop in props:
            if prop not in seen:
                prop_list.append(prop)
                seen[prop] = True
        return prop_list

    def subject_done(self, subject: _SubjectType) -> None:
        """Mark a subject as done."""
        self._serialized[subject] = True

    def indent(self, modifier: int = 0) -> str:
        """Returns indent string multiplied by the depth"""
        return (self.depth + modifier) * self.indent_string

    def write(self, text: str) -> None:
        """Write text in given encoding."""
        # type error: Item "None" of "Optional[IO[bytes]]" has no attribute "write"
        self.stream.write(text.encode(self.encoding, "replace"))  # type: ignore[union-attr]

    def relativize(self, uri: _StrT) -> Union[_StrT, URIRef]:
        base = self.base
        if (
            base is not None
            and uri.startswith(base)
            and "#" not in uri.replace(base, "")
            and "/" not in uri.replace(base, "")
        ):
            return super().relativize(uri)
        return uri


SUBJECT = 0
VERB = 1
OBJECT = 2

_GEN_QNAME_FOR_DT = False
_SPACIOUS_OUTPUT = False


class OrigTurtleSerializer(RecursiveSerializer):
    """The original RDFLib Turtle RDF graph serializer."""

    short_name = "turtle"
    indent_string = "    "
    LOCALNAME_PECRENT_CHARACTER_REQUIRING_ESCAPE_REGEX = re.compile(
        r"%(?![0-9A-Fa-f]{2})"
    )
    _iterative_path_impls: ClassVar[tuple[Any, ...]] = ()

    def __init__(self, store: Graph):
        self._ns_rewrite: dict[str, str] = {}
        super(OrigTurtleSerializer, self).__init__(store)
        self.keywords: dict[Node, str] = {RDF.type: "a"}
        self.reset()
        self.stream = None
        self._spacious = _SPACIOUS_OUTPUT

    # type error: Return type "str" of "addNamespace" incompatible with return type "None" in supertype "RecursiveSerializer"
    def add_namespace(self, prefix: str, namespace: URIRef) -> str:  # type: ignore[override]
        # Turtle does not support prefix that start with _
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

        super(OrigTurtleSerializer, self).add_namespace(prefix, namespace)
        return prefix

    def reset(self) -> None:
        super(OrigTurtleSerializer, self).reset()
        # typing as dict[None, None] because nothing seems to be using it
        self._shortNames: dict[None, None] = {}
        self._started = False
        self._ns_rewrite = {}
        self._work_stack: list[tuple[Any, ...]] | None = None
        cls = type(self)
        self._drain_predicate_list = (
            cls.predicate_list is not OrigTurtleSerializer.predicate_list
        )
        self._drain_object_list = (
            cls.object_list is not OrigTurtleSerializer.object_list
        )
        self._drain_do_list = cls.do_list is not OrigTurtleSerializer.do_list
        self._drain_p_squared = (
            cls.p_squared is not OrigTurtleSerializer.p_squared
            or cls.path not in cls._iterative_path_impls
            or cls.verb is not OrigTurtleSerializer.verb
        )

    def serialize(
        self,
        stream: IO[bytes],
        base: Optional[str] = None,
        encoding: Optional[str] = None,
        spacious: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        self.reset()
        self.stream = stream
        # if base is given here, use that, if not and a base is set for the graph use that
        if base is not None:
            self.base = base
        elif self.store.base is not None:
            self.base = self.store.base

        if spacious is not None:
            self._spacious = spacious

        self.preprocess()
        subjects_list = self.order_subjects()

        self.start_document()

        first_time = True
        for subject in subjects_list:
            if self.is_done(subject):
                continue
            if first_time:
                first_time = False
            if self.statement(subject) and not first_time:
                self.write("\n")

        self.end_document()
        stream.write("\n".encode("latin-1"))

        self.base = None

    def preprocess_triple(self, triple: _TripleType) -> None:
        super(OrigTurtleSerializer, self).preprocess_triple(triple)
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

    # Refer to Productions for terminals PNAME_NS and PNAME_LN https://www.w3.org/TR/turtle/#sec-grammar-grammar
    def get_pname(self, uri: Node, gen_prefix: bool = True) -> Optional[str]:
        if not isinstance(uri, URIRef):
            return None

        parts = None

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

    def getQName(  # noqa: N802
        self, uri: Node, gen_prefix: bool = True
    ) -> Optional[str]:
        warnings.warn(
            "OrigTurtleSerializer.getQName is deprecated, use OrigTurtleSerializer.get_pname instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.get_pname(uri, gen_prefix)

    def start_document(self) -> None:
        self._started = True
        ns_list = sorted(self.namespaces.items())

        if self.base:
            self.write(self.indent() + "@base <%s> .\n" % self.base)
        for prefix, uri in ns_list:
            self.write(self.indent() + "@prefix %s: <%s> .\n" % (prefix, uri))
        if ns_list and self._spacious:
            self.write("\n")

    def end_document(self) -> None:
        if self._spacious:
            self.write("\n")

    def statement(self, subject: _SubjectType) -> bool:
        self.subject_done(subject)
        return self.s_squared(subject) or self.s_default(subject)

    def s_default(self, subject: _SubjectType) -> bool:
        self.write("\n" + self.indent())
        self.path(subject, SUBJECT)
        self.predicate_list(subject)
        self.write(" .")
        return True

    def s_squared(self, subject: _SubjectType) -> bool:
        if (self._references[subject] > 0) or not isinstance(subject, BNode):
            return False
        self.write("\n" + self.indent() + "[]")
        self.predicate_list(subject)
        self.write(" .")
        return True

    def path(self, node: Node, position: int, newline: bool = False) -> None:
        if not (
            self.p_squared(node, position, newline)
            or self.p_default(node, position, newline)
        ):
            raise Error("Cannot serialize node '%s'" % (node,))

    def p_default(self, node: Node, position: int, newline: bool = False) -> bool:
        if position != SUBJECT and not newline:
            self.write(" ")
        self.write(self.label(node, position))
        return True

    def label(self, node: Node, position: int) -> str:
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
            node = self.relativize(node)  # type: ignore[type-var]

            return self.get_pname(node, position == VERB) or node.n3()

    def p_squared(self, node: Node, position: int, newline: bool = False) -> bool:
        if (
            not isinstance(node, BNode)
            or node in self._serialized
            or self._references[node] > 1
            or position == SUBJECT
        ):
            return False

        if not newline:
            self.write(" ")

        if self.is_valid_list(node):
            # this is a list
            self.write("(")
            self.depth += 1  # 2
            self._push_or_run(
                [
                    ("write", " )"),
                    ("adjust_depth", -1),
                    ("do_list", node),
                ],
                drain=self._drain_p_squared,
            )
        else:
            self.subject_done(node)
            self.depth += 2
            # self.write('[\n' + self.indent())
            self.write("[")
            self.depth -= 1
            self._push_or_run(
                [
                    ("adjust_depth", -1),
                    ("write", " ]"),
                    ("predicate_list", node, False),
                ],
                drain=self._drain_p_squared,
            )

        return True

    def is_valid_list(self, l_: Node) -> bool:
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
            # type error: Incompatible types in assignment (expression has type "Optional[Node]", variable has type "Node")
            l_ = self.store.value(l_, RDF.rest)  # type: ignore[assignment]
        return True

    def _drain_stack(self, stack: list[tuple[Any, ...]], target_len: int) -> None:
        while len(stack) > target_len:
            frame = stack.pop()
            kind = frame[0]
            if kind == "write":
                self.write(frame[1])
            elif kind == "write_indent":
                self.write(frame[1] + self.indent(frame[2]))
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
                self._do_list_step(frame[1])
            elif kind == "do_list_next":
                self.subject_done(frame[1])
                rest = self.store.value(frame[1], RDF.rest)
                if rest:
                    stack.append(("do_list_step", rest))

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

    def _do_list_step(self, l_: Optional[Node]) -> None:
        assert self._work_stack is not None
        while l_:
            item = self.store.value(l_, RDF.first)
            if item is not None:
                self._work_stack.append(("do_list_next", l_))
                self._work_stack.append(("path", item, OBJECT, False))
                return
            l_ = self.store.value(l_, RDF.rest)

    def do_list(self, l_: Node) -> None:
        self._push_or_run([("do_list_step", l_)], drain=self._drain_do_list)

    def predicate_list(self, subject: Node, newline: bool = False) -> None:
        properties = self.build_predicate_hash(subject)
        prop_list = self.sort_properties(properties)
        if len(prop_list) == 0:
            return
        frames: list[tuple[Any, ...]] = []
        for predicate in reversed(prop_list[1:]):
            frames.append(("object_list", properties[predicate]))
            frames.append(("verb", predicate, True))
            frames.append(("write_indent", " ;\n", 1))
        frames.append(("object_list", properties[prop_list[0]]))
        frames.append(("verb", prop_list[0], newline))
        self._push_or_run(frames, drain=self._drain_predicate_list)

    def verb(self, node: Node, newline: bool = False) -> None:
        self.path(node, VERB, newline)

    def object_list(self, objects: Sequence[Node]) -> None:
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
            frames.append(("write_indent", ",\n", 1))
        frames.append(("path", objects[0], OBJECT, False))
        self._push_or_run(frames, drain=self._drain_object_list)


OrigTurtleSerializer._iterative_path_impls = (OrigTurtleSerializer.path,)
