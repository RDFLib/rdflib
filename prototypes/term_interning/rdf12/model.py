"""Disposable RDF 1.2 term model. No RDFLib imports or legacy class hierarchy."""

from __future__ import annotations

import builtins
import json
import re
import warnings
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Never, TypeAlias, final
from typing import Literal as Choice
from uuid import uuid4


class RDFTerm(ABC):
    __slots__ = ()

    @abstractmethod
    def n3(self) -> str: ...

    def __setattr__(self, name: str, value: object) -> Never:
        raise AttributeError("RDF terms are immutable")

    def __delattr__(self, name: str) -> Never:
        raise AttributeError("RDF terms are immutable")


class BasicRDFTerm(RDFTerm):
    __slots__ = ()


@final
class IRI(BasicRDFTerm, str):
    __slots__ = ()

    def __new__(cls, text: str) -> IRI:
        if isinstance(text, IRI):
            return text
        if type(text) is not str:
            raise TypeError("expected IRI text")
        # A minimal guard for the fixtures, not a complete RFC 3987 validator.
        if not re.fullmatch(
            r'[a-zA-Z][a-zA-Z0-9+.-]*:[^\x00-\x20<>"{}|^\\\x60]*', text
        ):
            raise ValueError("use an absolute IRI")
        return str.__new__(cls, text)

    def __eq__(self, other: builtins.object) -> bool:
        return type(other) is IRI and str.__eq__(self, other)

    def __ne__(self, other: builtins.object) -> bool:
        return not self == other

    __hash__ = str.__hash__

    def n3(self) -> str:
        return f"<{self}>"

    def __repr__(self) -> str:
        return f"IRI({str(self)!r})"

    def __reduce__(self) -> tuple[type[IRI], tuple[str]]:
        return IRI, (str(self),)


@final
class BNode(BasicRDFTerm, str):
    __slots__ = ()

    def __new__(cls, identifier: str | None = None) -> BNode:
        if identifier is None:
            identifier = "b" + uuid4().hex
        if isinstance(identifier, BNode):
            return identifier
        if type(identifier) is not str:
            raise TypeError("expected an assigned blank node identifier")
        if not re.fullmatch(r"[\w-]+", identifier):
            raise ValueError("unsupported blank node identifier in this demo")
        return str.__new__(cls, identifier)

    def __eq__(self, other: builtins.object) -> bool:
        return type(other) is BNode and str.__eq__(self, other)

    def __ne__(self, other: builtins.object) -> bool:
        return not self == other

    __hash__ = str.__hash__

    def n3(self) -> str:
        return "_:" + str(self)

    def __repr__(self) -> str:
        return f"BNode({str(self)!r})"

    def __reduce__(self) -> tuple[type[BNode], tuple[str]]:
        return BNode, (str(self),)


XSD_STRING = IRI("http://www.w3.org/2001/XMLSchema#string")
XSD_INTEGER = IRI("http://www.w3.org/2001/XMLSchema#integer")
LANG_STRING = IRI("http://www.w3.org/1999/02/22-rdf-syntax-ns#langString")
DIR_LANG_STRING = IRI("http://www.w3.org/1999/02/22-rdf-syntax-ns#dirLangString")
Direction: TypeAlias = Choice["ltr", "rtl"]


def _valid_direction(value: object) -> bool:
    return type(value) is str and value in ("ltr", "rtl")


@final
class Literal(BasicRDFTerm):
    __slots__ = ("lexical", "language", "datatype", "direction")
    lexical: str
    language: str | None
    datatype: IRI
    direction: Direction | None

    def __new__(
        cls,
        value: str | int,
        lang: str | None = None,
        datatype: IRI | None = None,
        *,
        direction: Direction | None = None,
    ) -> Literal:
        if datatype is not None and not isinstance(datatype, IRI):
            raise TypeError("datatype must be an IRI")
        if type(value) is int:
            if lang is not None or (datatype is not None and datatype != XSD_INTEGER):
                raise TypeError("integer input requires xsd:integer")
            datatype = XSD_INTEGER
            value = str(value)
        if type(value) is not str:
            raise TypeError("supply explicit lexical text or an integer")
        if lang is not None and (
            type(lang) is not str
            or not re.fullmatch(r"[a-zA-Z]+(?:-[a-zA-Z0-9]+)*", lang)
        ):
            raise ValueError("unsupported language tag")
        if direction is not None and (lang is None or not _valid_direction(direction)):
            raise ValueError("direction requires a language and ltr or rtl")
        if lang is not None:
            implied = DIR_LANG_STRING if direction is not None else LANG_STRING
            if datatype is not None and datatype != implied:
                raise ValueError("inconsistent language and datatype")
            datatype = implied
        elif datatype in (LANG_STRING, DIR_LANG_STRING):
            raise ValueError("language metadata required")
        obj = object.__new__(cls)
        object.__setattr__(obj, "lexical", value)
        object.__setattr__(obj, "language", lang)
        object.__setattr__(
            obj, "datatype", datatype if datatype is not None else XSD_STRING
        )
        object.__setattr__(obj, "direction", direction)
        return obj

    def __str__(self) -> str:
        return self.lexical

    def _identity(self) -> tuple[str, IRI, str | None, Direction | None]:
        return (
            self.lexical,
            self.datatype,
            self.language.lower() if self.language else None,
            self.direction,
        )

    def __eq__(self, other: builtins.object) -> bool:
        return isinstance(other, Literal) and self._identity() == other._identity()

    def __hash__(self) -> int:
        return hash(self._identity())

    def n3(self) -> str:
        quoted = json.dumps(self.lexical, ensure_ascii=False)
        if self.language:
            suffix = "--" + self.direction if self.direction else ""
            return f"{quoted}@{self.language}{suffix}"
        if self.datatype == XSD_STRING:
            return quoted
        return f"{quoted}^^{self.datatype.n3()}"

    def toPython(self) -> int | str | Literal:  # noqa: N802
        if self.datatype == XSD_INTEGER and re.fullmatch(r"[+-]?[0-9]+", self.lexical):
            return int(self.lexical)
        if self.datatype == XSD_STRING:
            return self.lexical
        return self

    def __reduce__(
        self,
    ) -> tuple[object, tuple[str, IRI, str | None, Direction | None]]:
        return _literal, self._identity_for_pickle()

    def _identity_for_pickle(self) -> tuple[str, IRI, str | None, Direction | None]:
        return self.lexical, self.datatype, self.language, self.direction


def _literal(
    text: str, datatype: IRI, language: str | None, direction: Direction | None
) -> Literal:
    return Literal(text, lang=language, datatype=datatype, direction=direction)


Subject: TypeAlias = IRI | BNode
Predicate: TypeAlias = IRI
GraphName: TypeAlias = IRI | BNode


@final
class TripleTerm(RDFTerm):
    __slots__ = ("subject", "predicate", "object")
    subject: Subject
    predicate: Predicate
    object: Object

    def __new__(
        cls, subject: Subject, predicate: Predicate, object: Object
    ) -> TripleTerm:
        if not isinstance(subject, Subject):
            raise TypeError("subject must be an IRI or blank node")
        if not isinstance(predicate, IRI):
            raise TypeError("predicate must be an IRI")
        if not isinstance(object, Object):
            raise TypeError("object must be an RDF term")
        obj = builtins.object.__new__(cls)
        builtins.object.__setattr__(obj, "subject", subject)
        builtins.object.__setattr__(obj, "predicate", predicate)
        builtins.object.__setattr__(obj, "object", object)
        return obj

    def _parts(self) -> tuple[Subject, Predicate, Object]:
        return self.subject, self.predicate, self.object

    def __eq__(self, other: builtins.object) -> bool:
        return isinstance(other, TripleTerm) and self._parts() == other._parts()

    def __hash__(self) -> int:
        return hash(self._parts())

    def n3(self) -> str:
        return f"<<( {self.subject.n3()} {self.predicate.n3()} {self.object.n3()} )>>"

    def __reduce__(self) -> tuple[type[TripleTerm], tuple[Subject, Predicate, Object]]:
        return TripleTerm, self._parts()


Object: TypeAlias = IRI | BNode | Literal | TripleTerm
Triple: TypeAlias = tuple[Subject, Predicate, Object]

if TYPE_CHECKING:
    URIRef = IRI
else:

    def __getattr__(name: str) -> type[IRI]:
        if name == "URIRef":
            warnings.warn(
                "URIRef is deprecated in v8. Use IRI before v9.",
                DeprecationWarning,
                stacklevel=2,
            )
            return IRI
        raise AttributeError(name)
