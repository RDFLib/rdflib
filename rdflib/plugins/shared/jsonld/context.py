"""
Implementation of the JSON-LD Context structure. See: http://json-ld.org/
"""

# https://github.com/RDFLib/rdflib-jsonld/blob/feature/json-ld-1.1/rdflib_jsonld/context.py
from __future__ import annotations

import re
from collections.abc import Generator, Set
from enum import Enum
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    NamedTuple,
    Optional,
    TypeAlias,
    TypedDict,
    Union,
)
from urllib.parse import urljoin, urlsplit

from .errors import (
    CYCLIC_IRI_MAPPING,
    INVALID_CONTAINER_MAPPING,
    INVALID_CONTEXT_ENTRY,
    INVALID_PREFIX_VALUE,
    INVALID_REMOTE_CONTEXT,
    INVALID_REVERSE_PROPERTY,
    INVALID_TERM_DEFINITION,
    INVALID_TYPE_MAPPING,
    RECURSIVE_CONTEXT_INCLUSION,
)
from .keys import (
    BASE,
    CONTAINER,
    CONTEXT,
    GRAPH,
    ID,
    IMPORT,
    INCLUDED,
    INDEX,
    JSON,
    KEYWORDS,
    LANG,
    LIST,
    NEST,
    NONE,
    PREFIX,
    PROPAGATE,
    PROTECTED,
    REV,
    SET,
    TYPE,
    VALUE,
    VERSION,
    VOCAB,
)
from .util import _SCHEME, norm_url, source_to_json, split_iri

NODE_KEYS = {GRAPH, ID, INCLUDED, JSON, LIST, NEST, NONE, REV, SET, TYPE, VALUE, LANG}

# The keywords a term definition's @type may be (Create Term Definition, 12.4).
_TYPE_KEYWORDS = (ID, JSON, NONE, VOCAB)

# The container mappings a term definition may have (Create Term Definition,
# 19.1), as sets of keywords.
_CONTAINERS = {
    frozenset(keys)
    for keys in (
        *((key,) for key in (GRAPH, ID, INDEX, LANG, LIST, SET, TYPE)),
        *((SET, key) for key in (GRAPH, ID, INDEX, LANG, TYPE)),
        (GRAPH, ID),
        (GRAPH, INDEX),
        (GRAPH, ID, SET),
        (GRAPH, INDEX, SET),
    )
}


# Following PEP 484, we define the UNDEF as an Enum member
# Ultimately this should become a PEP 661 sentinel.
class Defined(Enum):
    UNDEF = 0

    def __bool__(self) -> bool:
        # Ensure that UNDEF is falsy
        return False


UNDEF = Defined.UNDEF

# From <https://tools.ietf.org/html/rfc3986#section-2.2>
URI_GEN_DELIMS = (":", "/", "?", "#", "[", "]", "@")

# An absolute path without empty, "." or ".." segments, with an optional
# non-empty query and fragment. An RFC 3986 resolver gives such a reference
# back unchanged, so it needs no resolving to check (see Context.shrink_iri).
_PLAIN_ABSOLUTE_PATH = re.compile(
    r"(?:/(?!\.\.?(?:[/?#]|$))[^/?#]+)*/?(?:\?[^#]+)?(?:#.+)?"
)

# The form of a keyword, "@"1*ALPHA (JSON-LD 1.1 API, IRI Expansion, step 2).
_KEYWORD_FORM = re.compile(r"@[a-zA-Z]+")

_ContextSourceType = Union[
    list[Union[dict[str, Any], str, None]], dict[str, Any], str, None
]

#: A single @container keyword.
#: See https://www.w3.org/TR/json-ld11/#expanded-term-definition (§9.15.1)
_ContainerLiteral: TypeAlias = Literal[
    "@list", "@set", "@language", "@index", "@id", "@graph", "@type"
]
#: The value of @container in an expanded term definition: a keyword, an array
#: of keywords, or null (§9.15.1).
_ContainerType: TypeAlias = list[_ContainerLiteral] | _ContainerLiteral | None

#: An expanded term definition.
#: See https://www.w3.org/TR/json-ld11/#expanded-term-definition (§9.15.1)
_ExpandedTermDict = TypedDict(
    "_ExpandedTermDict",
    {
        "@id": str | None,
        "@type": str | None,
        "@container": _ContainerType,
        "@language": str | None,
        "@reverse": str,
        "@prefix": bool,
    },
    total=False,
)

#: Anything that is a valid JSON-LD term definition.
#: See https://www.w3.org/TR/json-ld11/#context-definitions (§9.15)
_TermSerialization: TypeAlias = _ExpandedTermDict | str | None


def _may_be_prefix(name: str) -> bool:
    """Whether a term with this name may be the prefix of a compact IRI.

    Only a term without ":" and "/" may (JSON-LD 1.1 Processing Algorithms and
    API, Create Term Definition, step 14.2.5). With a "/" before its first
    ":", a value such as "/a/:b" is a relative IRI reference, not a compact IRI.
    This is about values: a term's own name, such as "/a/:b" without an @id,
    takes the IRI of the term before its first ":" whatever that term is
    (step 15).
    """
    return ":" not in name and "/" not in name


def _is_simple_prefix(name: str, iri: Any) -> bool:
    """Whether a simple term definition (a string) makes the term a prefix.

    Only if its IRI ends with a gen-delim or is a blank node identifier (Create
    Term Definition, step 14.2.5). An expanded term definition is a prefix only
    with "@prefix": true (step 25).
    """
    return (
        _may_be_prefix(name)
        and isinstance(iri, str)
        and (iri.endswith(URI_GEN_DELIMS) or iri.startswith("_:"))
    )


class Context:
    def __init__(
        self,
        source: _ContextSourceType = None,
        base: str | None = None,
        version: float | None = 1.1,
    ):
        self.version: float = version or 1.1
        self.language: Optional[str] = None
        self.vocab: str | None = None
        self._base: str | None
        self.base = base
        self.doc_base = base
        self.terms: dict[str, Any] = {}
        # _alias maps NODE_KEY to list of aliases
        self._alias: dict[str, list[str]] = {}
        self._lookup: dict[tuple[str | None, Any, Defined | str, bool], Term] = {}
        self._prefixes: dict[str, str] = {}
        self.active = False
        self.parent: Context | None = None
        self.propagate = True
        self._context_cache: dict[str, Any] = {}
        self._resolved_iris: dict[str, str | Defined | None] = {}
        if source:
            self.load(source)

    @property
    def base(self) -> str | None:
        return self._base

    @base.setter
    def base(self, base: str | None):
        if base:
            hash_index = base.find("#")
            if hash_index > -1:
                base = base[0:hash_index]
        self._base = (
            self.resolve_iri(base)
            if (hasattr(self, "_base") and base is not None)
            else base
        )
        self._basedomain = "%s://%s" % urlsplit(base)[0:2] if base else None
        # Whether an absolute path resolves against the base by taking the
        # scheme and authority that urlsplit reads from it. urlsplit drops
        # tabs and newlines, which the resolver keeps, and shrink_iri may skip
        # resolving only if both agree.
        self._base_joins_paths = bool(
            self._base
            and self._basedomain
            and norm_url(self._base, "/") == self._basedomain + "/"
        )

    def subcontext(self, source: Any, propagate: bool = True) -> Context:
        # IMPROVE: to optimize, implement SubContext with parent fallback support
        parent = self.parent if self.propagate is False else self
        # type error: Item "None" of "Optional[Context]" has no attribute "_subcontext"
        return parent._subcontext(source, propagate)  # type: ignore[union-attr]

    def _subcontext(
        self, source: Any, propagate: bool, override_protected: bool = False
    ) -> Context:
        ctx = Context(version=self.version)
        ctx.propagate = propagate
        ctx.parent = self
        ctx.language = self.language
        ctx.vocab = self.vocab
        ctx.base = self.base
        ctx.doc_base = self.doc_base
        ctx._alias = {k: l[:] for k, l in self._alias.items()}  # noqa: E741
        ctx.terms = self.terms.copy()
        ctx._lookup = self._lookup.copy()
        ctx._prefixes = self._prefixes.copy()
        ctx._context_cache = self._context_cache
        ctx.load(source, override_protected=override_protected)
        return ctx

    def _clear(self) -> None:
        self.language = None
        self.vocab = None
        self.terms = {}
        self._alias = {}
        self._lookup = {}
        self._prefixes = {}
        self.active = False
        self.propagate = True

    def get_context_for_term(self, term: Term | None) -> Context:
        if term and term.context is not UNDEF:
            # A property-scoped context may redefine protected terms.
            return self._subcontext(
                term.context, propagate=True, override_protected=True
            )
        return self

    def get_context_for_type(self, node: Any) -> Context | None:
        if self.version >= 1.1:
            rtype = self.get_type(node) if isinstance(node, dict) else None
            if not isinstance(rtype, list):
                rtype = [rtype] if rtype else []

            typeterm = None
            for rt in rtype:
                try:
                    typeterm = self.terms.get(rt)
                except TypeError:
                    # extra lenience, triggers if type is set to a literal
                    pass
                if typeterm is not None:
                    break

            if typeterm and typeterm.context:
                subcontext = self.subcontext(typeterm.context, propagate=False)
                if subcontext:
                    return subcontext

        return self.parent if self.propagate is False else self

    def get_id(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, ID)

    def get_type(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, TYPE)

    def get_language(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, LANG)

    def get_value(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, VALUE)

    def get_graph(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, GRAPH)

    def get_list(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, LIST)

    def get_set(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, SET)

    def get_rev(self, obj: dict[str, Any]) -> Any:
        return self._get(obj, REV)

    def _get(self, obj: dict[str, Any], key: str) -> Any:
        for alias in self._alias.get(key, []):
            if alias in obj:
                return obj.get(alias)
        return obj.get(key)

    # type error: Missing return statement
    def get_key(self, key: str) -> str:  # type: ignore[return]
        for alias in self.get_keys(key):
            return alias

    def get_keys(self, key: str) -> Generator[str, None, None]:
        if key in self._alias:
            for alias in self._alias[key]:
                yield alias
        yield key

    lang_key = property(lambda self: self.get_key(LANG))
    id_key = property(lambda self: self.get_key(ID))
    type_key = property(lambda self: self.get_key(TYPE))
    value_key = property(lambda self: self.get_key(VALUE))
    list_key = property(lambda self: self.get_key(LIST))
    rev_key = property(lambda self: self.get_key(REV))
    graph_key = property(lambda self: self.get_key(GRAPH))

    @staticmethod
    def _lookup_key(term: Term) -> tuple[str | None, Any, Defined | str, bool]:
        container_key: Defined | str
        for container_key in (LIST, LANG, SET):  # , INDEX, ID, GRAPH):
            if container_key in term.container:
                break
        else:
            container_key = UNDEF
        return (term.id, term.type or term.language, container_key, term.reverse)

    def add_term(
        self,
        name: str,
        idref: str,
        coercion: Union[Defined, str] = UNDEF,
        container: _ContainerType | Defined = UNDEF,
        index: Optional[str | Defined] = None,
        language: Optional[str | Defined] = UNDEF,
        reverse: bool = False,
        context: Any = UNDEF,
        prefix: bool | None = None,
        protected: bool = False,
        override_protected: bool = False,
    ):
        if prefix is None:
            prefix = _is_simple_prefix(name, idref)

        if not self._accept_term(name):
            return

        existing = self.terms.get(name)
        if existing is not None:
            if self.version >= 1.1 and not override_protected and existing.protected:
                return
            old_key = self._lookup_key(existing)
            if self._lookup.get(old_key) is existing:
                del self._lookup[old_key]
            if existing.id and self._prefixes.get(existing.id) == name:
                del self._prefixes[existing.id]

        container_set: set[_ContainerLiteral]
        if isinstance(container, (list, set, tuple)):
            container_set = set(container)
        elif container is not UNDEF and container is not None:
            container_set = {container}
        else:
            # "@container": null is the same as no container (§9.15.1)
            container_set = set()

        term = Term(
            idref,
            name,
            coercion,
            container_set,
            index,
            language,
            reverse,
            context,
            prefix,
            protected,
        )

        self.terms[name] = term

        self._lookup[self._lookup_key(term)] = term

        if term.prefix is True:
            self._prefixes[idref] = name

    def find_term(
        self,
        idref: str,
        coercion: str | Defined | None = None,
        container: Union[Defined, str] = UNDEF,
        language: str | None = None,
        reverse: bool = False,
    ):
        lu = self._lookup

        if coercion is None:
            coercion = language

        if coercion is not UNDEF and container:
            found = lu.get((idref, coercion, container, reverse))
            if found:
                return found

        if coercion is not UNDEF:
            found = lu.get((idref, coercion, UNDEF, reverse))
            if found:
                return found

        if container:
            found = lu.get((idref, coercion, container, reverse))
            if found:
                return found
        elif language:
            found = lu.get((idref, UNDEF, LANG, reverse))
            if found:
                return found
        else:
            found = lu.get((idref, coercion or UNDEF, SET, reverse))
            if found:
                return found

        return lu.get((idref, UNDEF, UNDEF, reverse))

    def resolve(self, curie_or_iri: str) -> str:
        iri = self.expand(curie_or_iri, False)
        # type error: Argument 1 to "isblank" of "Context" has incompatible type "Optional[str]"; expected "str"
        if self.isblank(iri):  # type: ignore[arg-type]
            # type error: Incompatible return value type (got "Optional[str]", expected "str")
            return iri  # type: ignore[return-value]
        # type error: Unsupported right operand type for in ("Optional[str]")
        if " " in iri:  # type: ignore[operator]
            return ""
        # type error: Argument 1 to "resolve_iri" of "Context" has incompatible type "Optional[str]"; expected "str"
        return self.resolve_iri(iri)  # type: ignore[arg-type]

    def resolve_iri(self, iri: str) -> str:
        # type error: Argument 1 to "norm_url" has incompatible type "Optional[str]"; expected "str"
        return norm_url(self._base, iri)  # type: ignore[arg-type]

    def isblank(self, ref: str) -> bool:
        return ref.startswith("_:")

    def expand(self, term_curie_or_iri: Any, use_vocab: bool = True) -> Optional[str]:
        if not isinstance(term_curie_or_iri, str):
            return term_curie_or_iri

        if not self._accept_term(term_curie_or_iri):
            return ""

        if use_vocab:
            term = self.terms.get(term_curie_or_iri)
            if term:
                return term.id

        is_term, pfx, local = self._prep_expand(term_curie_or_iri)
        if pfx == "_":
            return term_curie_or_iri

        if pfx is not None:
            ns = self.terms.get(pfx)
            # JSON-LD 1.0 expands a compact IRI with any term (IRI Expansion,
            # step 4.4); JSON-LD 1.1 only with a prefix (step 6.4).
            if (
                ns
                and ns.id
                and (ns.prefix or self.version < 1.1 and _may_be_prefix(pfx))
            ):
                return ns.id + local
            if use_vocab and self.vocab and not _SCHEME.match(term_curie_or_iri):
                # Neither a compact IRI nor an absolute IRI, such as "/a/:b":
                # like a term, it is relative to the vocabulary mapping (IRI
                # Expansion, step 7).
                return self.vocab + term_curie_or_iri
        elif is_term and use_vocab:
            if self.vocab:
                return self.vocab + term_curie_or_iri
            return None

        return self.resolve_iri(term_curie_or_iri)

    def shrink_iri(self, iri: str) -> str:
        ns, name = split_iri(str(iri))
        pfx = self._prefixes.get(ns)
        if pfx:
            compact = f"{pfx}:{name}"
            # Like a name from to_symbol, a compact IRI is only right if it
            # expands back to the IRI: the prefix may have been redefined.
            if self.expand(compact, use_vocab=False) == str(iri):
                return compact
        value = str(iri)
        if self._base and value == self._base:
            # The empty reference resolves to the base (RFC 3986, section
            # 5.2.2), which the base setter keeps without a fragment.
            return ""
        if (
            self._base
            and self._basedomain
            # The base's scheme and authority as written: urlsplit lowercases
            # the scheme, which resolving does not undo.
            and self._base.startswith(self._basedomain)
            # An absolute-path reference keeps the base's scheme and authority.
            and value.startswith(self._basedomain + "/")
            and not value.startswith(self._basedomain + "//")
        ):
            relative = value[len(self._basedomain) :]
            # A relative reference is only right if it resolves back to the IRI
            # (IRI Compaction, JSON-LD 1.1 Processing Algorithms and API,
            # section 6.2.2, step 10). A plain absolute path does; anything
            # else is resolved with this context's resolver, the one the
            # JSON-LD parser uses for relative references, to check.
            if (
                self._base_joins_paths
                and "://" not in relative
                and _PLAIN_ABSOLUTE_PATH.fullmatch(relative)
            ) or self.resolve_iri(relative) == value:
                return relative
        return iri

    def to_symbol(self, iri: str) -> str:
        iri = str(iri)
        term = self.find_term(iri)
        if term:
            return term.name
        ns, name = split_iri(iri)
        # An IRI equal to the vocabulary mapping or a prefix is not shortened
        # (IRI Compaction, section 6.2.2, steps 5 and 7: the IRI must be
        # longer). A keyword-shaped name would be read as that keyword.
        if not name or name.startswith("@"):
            return iri
        candidates = []
        if ns == self.vocab:
            candidates.append(name)
        pfx = self._prefixes.get(ns)
        if pfx:
            candidates.append(f"{pfx}:{name}")
        # A vocabulary-relative name or a compact IRI is only right if it
        # expands back to the IRI: the context can define it as a term for a
        # different IRI (IRI Compaction, JSON-LD 1.1 Processing Algorithms and
        # API, section 6.2.2, steps 5.1 and 7.3).
        for candidate in candidates:
            if self.expand(candidate) == iri:
                return candidate
        return iri

    def load(
        self,
        source: _ContextSourceType,
        base: str | None = None,
        referenced_contexts: set[Any] | None = None,
        override_protected: bool = False,
    ):
        self.active = True
        sources: list[tuple[str | None, dict[str, Any] | str | None]] = []
        # "Union[list[Union[dict[str, Any], str]], list[dict[str, Any]], list[str]]" : expression
        # "Union[list[dict[str, Any]], dict[str, Any], list[str], str]" : variable
        source = source if isinstance(source, list) else [source]
        referenced_contexts = referenced_contexts or set()
        self._prep_sources(base, source, sources, referenced_contexts)
        for source_url, source in sources:
            if source is None:
                self._clear()
            else:
                # type error: Argument 1 to "_read_source" of "Context" has incompatible type "Union[dict[str, Any], str]"; expected "dict[str, Any]"
                self._read_source(
                    source,  # type: ignore[arg-type]
                    source_url,
                    referenced_contexts,
                    override_protected,
                )

    def _accept_term(self, key: str) -> bool:
        if self.version < 1.1:
            return True
        if _KEYWORD_FORM.fullmatch(key):
            return key in NODE_KEYS
        else:
            return True

    def _prep_sources(
        self,
        base: str | None,
        inputs: list[dict[str, Any] | str | None] | list[str],
        sources: list[tuple[str | None, dict[str, Any] | str | None]],
        referenced_contexts: set[str],
        in_source_url: str | None = None,
    ):
        source: dict[str, Any] | str | None | list[Any]
        for source in inputs:
            source_url = in_source_url
            new_base = base
            if isinstance(source, str):
                source_url = source
                source_doc_base = base or self.doc_base
                new_ctx = self._fetch_context(
                    source, source_doc_base, referenced_contexts
                )
                if new_ctx is None:
                    continue
                else:
                    if base:
                        if TYPE_CHECKING:
                            # if base is not None, then source_doc_base won't be
                            # none due to how it is assigned.
                            assert source_doc_base is not None
                        new_base = urljoin(source_doc_base, source_url)
                    source = new_ctx

            if isinstance(source, dict):
                if CONTEXT in source:
                    source = source[CONTEXT]
                    # type ignore: Incompatible types in assignment (expression has type "list[Union[dict[str, Any], str, None]]", variable has type "Union[dict[str, Any], str, None]")
                    source = source if isinstance(source, list) else [source]

            if isinstance(source, list):
                # type error: Statement is unreachable
                self._prep_sources(
                    new_base, source, sources, referenced_contexts, source_url
                )
            else:
                sources.append((source_url, source))

    def _fetch_context(
        self, source: str, base: str | None, referenced_contexts: set[str]
    ):
        # type error: Value of type variable "AnyStr" of "urljoin" cannot be "Optional[str]"
        source_url = urljoin(base, source)  # type: ignore[type-var]

        if source_url in referenced_contexts:
            raise RECURSIVE_CONTEXT_INCLUSION

        # type error: Argument 1 to "add" of "set" has incompatible type "Optional[str]"; expected "str"
        referenced_contexts.add(source_url)  # type: ignore[arg-type]

        if source_url in self._context_cache:
            return self._context_cache[source_url]

        # type error: Incompatible types in assignment (expression has type "Optional[Any]", variable has type "str")
        source_json, _ = source_to_json(source_url)
        if source_json and CONTEXT not in source_json:
            raise INVALID_REMOTE_CONTEXT

        # type error: Invalid index type "Optional[str]" for "dict[str, Any]"; expected type "str"
        self._context_cache[source_url] = source_json  # type: ignore[index]

        return source_json

    def _read_source(
        self,
        source: dict[str, Any],
        source_url: str | None = None,
        referenced_contexts: set[str] | None = None,
        override_protected: bool = False,
    ):
        imports = source.get(IMPORT)
        if imports:
            if not isinstance(imports, str):
                raise INVALID_CONTEXT_ENTRY

            imported = self._fetch_context(
                imports, self.base, referenced_contexts or set()
            )
            if not isinstance(imported, dict):
                raise INVALID_CONTEXT_ENTRY

            imported = imported[CONTEXT]
            imported.update(source)
            source = imported

        self.version = source.get(VERSION, self.version)
        # @base goes first, since a relative @vocab can depend on it.
        if BASE in source and not source_url and not imports:
            self.base = source[BASE]
        if VOCAB in source:
            vocab = source[VOCAB]
            self.vocab = None if vocab is None else self._expand_vocab(vocab)
        protected = source.get(PROTECTED, False)

        prev_resolved = self._resolved_iris
        self._resolved_iris = {}
        try:
            for key, value in source.items():
                if key in {VOCAB, VERSION, IMPORT, PROTECTED, BASE}:
                    continue
                elif key == PROPAGATE and isinstance(value, bool):
                    self.propagate = value
                elif key == LANG:
                    self.language = value
                else:
                    self._read_term(source, key, value, protected, override_protected)
        finally:
            self._resolved_iris = prev_resolved

    def _expand_vocab(self, vocab: str) -> str:
        """
        Expands the value of `@vocab` like JSON-LD 1.1 does. A term or compact
        IRI is expanded, and a relative IRI reference is appended to the
        current vocabulary mapping, or resolved against the base IRI if there
        is no vocabulary mapping yet. So `"@vocab": ""` means the base IRI.

        See https://www.w3.org/TR/json-ld11/#default-vocabulary and
        https://www.w3.org/TR/json-ld11/#document-relative-vocabulary-mapping
        """
        iri = self.expand(vocab)
        if iri is None:
            # A relative IRI reference and no vocabulary mapping in scope.
            # Without a base IRI it's kept as is.
            return self.resolve_iri(vocab) if self._base else vocab
        return iri

    def _read_term(
        self,
        source: dict[str, Any],
        name: str,
        dfn: dict[str, Any] | str,
        protected: bool = False,
        override_protected: bool = False,
    ) -> None:
        # A keyword-shaped name is ignored before its definition is checked
        # (Create Term Definition, step 5).
        if not self._accept_term(name):
            return
        idref = None
        if isinstance(dfn, dict):
            # term = self._create_term(source, key, value)
            rev = dfn.get(REV)
            protected = dfn.get(PROTECTED, protected)

            coercion = dfn.get(TYPE, UNDEF)
            if coercion not in (UNDEF, None, *_TYPE_KEYWORDS):
                # Create Term Definition, step 12: any other type must expand
                # to an IRI. A keyword-shaped one expands to null (IRI
                # Expansion, step 2), not to an IRI relative to @vocab.
                if not isinstance(coercion, str) or _KEYWORD_FORM.fullmatch(coercion):
                    raise INVALID_TYPE_MAPPING
                coercion = self._expand_term_iri(source, name, coercion)
                if coercion not in _TYPE_KEYWORDS and not _SCHEME.match(coercion or ""):
                    raise INVALID_TYPE_MAPPING

            idref = rev or dfn.get(ID, UNDEF)
            if idref is not UNDEF:
                # An @id equal to the term is read as the term's own name
                # (Create Term Definition, steps 14 and 15); a @reverse isn't.
                idref = self._expand_term_iri(
                    source, name, idref, term_name=not rev and idref == name
                )
            elif ":" in name:
                idref = self._expand_term_iri(source, name, name, term_name=True)
            elif self.vocab:
                idref = self.vocab + name

            container = dfn.get(CONTAINER)
            # "@container": null is the same as no container (§9.15.1)
            if container is not None:
                keys = container if isinstance(container, list) else [container]
                # Create Term Definition, step 13.5
                if rev and not all(key in (INDEX, SET) for key in keys):
                    raise INVALID_REVERSE_PROPERTY
                # Create Term Definition, steps 19.1 and 19.2
                if self.version >= 1.1:
                    # [] is no container, as in pyld (w3c/json-ld-api#718)
                    valid = not keys or (
                        all(isinstance(key, str) for key in keys)
                        and len(set(keys)) == len(keys)
                        and frozenset(keys) in _CONTAINERS
                    )
                else:
                    valid = container in (INDEX, LANG, LIST, SET)
                if not valid:
                    raise INVALID_CONTAINER_MAPPING
                # Create Term Definition, step 19.4.2
                if TYPE in keys and coercion not in (UNDEF, None, ID, VOCAB):
                    raise INVALID_TYPE_MAPPING

            # Create Term Definition, steps 25.1 to 25.3; a reverse term
            # returns before them (step 13.7).
            if PREFIX in dfn and not rev:
                if not _may_be_prefix(name):
                    raise INVALID_TERM_DEFINITION
                if not isinstance(dfn[PREFIX], bool):
                    raise INVALID_PREFIX_VALUE
                if dfn[PREFIX] and idref in KEYWORDS:
                    raise INVALID_TERM_DEFINITION

            context = dfn.get(CONTEXT, UNDEF)

            self.add_term(
                name,
                idref,  # type: ignore[arg-type]
                coercion,
                dfn.get(CONTAINER, UNDEF),
                dfn.get(INDEX),
                dfn.get(LANG, UNDEF),
                bool(rev),
                context,
                # @prefix is a JSON-LD 1.1 feature (step 25).
                self.version >= 1.1 and not rev and dfn.get(PREFIX) is True,
                protected=protected,
                override_protected=override_protected,
            )
        else:
            if isinstance(dfn, str):
                if not self._accept_term(dfn):
                    return
                idref = self._expand_term_iri(source, name, dfn, term_name=dfn == name)
            # type error: Argument 2 to "add_term" of "Context" has incompatible type "Optional[str]"; expected "str"
            self.add_term(
                name,
                idref,  # type: ignore[arg-type]
                protected=protected,
                override_protected=override_protected,
            )

        if idref in NODE_KEYS:
            self._alias.setdefault(idref, []).append(name)
        else:
            # undo aliases that may have been inherited from parent context
            for v in self._alias.values():
                if name in v:
                    v.remove(name)

    def _expand_term_iri(
        self,
        source: dict[str, Any],
        term: str,
        expr: str | None,
        term_name: bool = False,
    ) -> str | None:
        """Expand ``expr`` in the definition of ``term`` in ``source``.

        Uses an explicit stack and per-source cache so arbitrarily long valid
        alias or prefix chains resolve in O(N) time and O(1) Python stack
        depth, while any cycle through ``@id``, ``@reverse``, prefixes, or
        ``@type`` raises ``CYCLIC_IRI_MAPPING`` (Create Term Definition,
        step 1).
        """
        resolved = self._resolved_iris
        in_progress: set[str] = {term}

        def prefix_allowed(pfx: str, iri: Any) -> bool:
            if not isinstance(iri, str) or iri in KEYWORDS:
                return False
            if self.version < 1.1:
                return _may_be_prefix(pfx)
            dfn = source[pfx]
            if isinstance(dfn, str):
                return _is_simple_prefix(pfx, iri)
            if isinstance(dfn, dict) and not dfn.get(REV) and dfn.get(PREFIX) is True:
                return _may_be_prefix(pfx)
            return False

        def plan_expr(
            val: Any, is_own_name: bool
        ) -> tuple[bool, str | None, str | None, str | None, bool]:
            """Return (done, immediate_or_fallback, dep_key, suffix, check_prefix_flag)."""
            if val is None or val in KEYWORDS:
                return True, val, None, None, False
            if not isinstance(val, str) or not self._accept_term(val):
                return True, None, None, None, False

            if is_own_name:
                _, pfx, local = self._prep_expand(val)
                if pfx:
                    if pfx == "_":
                        return True, val, None, None, False
                    if pfx in source and pfx not in KEYWORDS and self._accept_term(pfx):
                        return False, val, pfx, local, False
                    if pfx not in source:
                        t = self.terms.get(pfx)
                        if t is not None and isinstance(t.id, str):
                            return True, t.id + local, None, None, False
                    return True, val, None, None, False
                if ":" in val and not val.startswith(":"):
                    return True, val, None, None, False
                return (
                    True,
                    (self.vocab + val if self.vocab else val),
                    None,
                    None,
                    False,
                )

            # IRI Expansion steps 3-5: resolve terms (including null-mapped ones)
            # before splitting as a compact IRI or applying @vocab.
            if val in source and self._accept_term(val):
                return False, None, val, None, False
            if val not in source and val in self.terms:
                return True, self.terms[val].id, None, None, False

            is_term, pfx, local = self._prep_expand(val)
            if pfx == "_":
                return True, val, None, None, False
            if pfx:
                fallback = (
                    val
                    if (pfx + ":" == self.vocab or not self.vocab or _SCHEME.match(val))
                    else self.vocab + val
                )
                if pfx in source and pfx not in KEYWORDS and self._accept_term(pfx):
                    return False, fallback, pfx, local, True
                if pfx not in source:
                    t = self.terms.get(pfx)
                    if (
                        t is not None
                        and isinstance(t.id, str)
                        and t.id not in KEYWORDS
                        and (t.prefix or (self.version < 1.1 and _may_be_prefix(pfx)))
                    ):
                        return True, t.id + local, None, None, False
                return True, fallback, None, None, False

            if not is_term:
                if val.startswith(":") and self.vocab:
                    return True, self.vocab + val, None, None, False
                return True, val, None, None, False
            return True, (self.vocab + val if self.vocab else val), None, None, False

        def term_spec(key: str) -> tuple[bool, Any, bool, Any]:
            dfn = source[key]
            if isinstance(dfn, str):
                if not self._accept_term(dfn):
                    return False, UNDEF, False, UNDEF
                return True, dfn, dfn == key, UNDEF
            if isinstance(dfn, dict):
                coercion = dfn.get(TYPE, UNDEF)
                type_expr: Any = (
                    coercion
                    if isinstance(coercion, str)
                    and coercion not in _TYPE_KEYWORDS
                    and not _KEYWORD_FORM.fullmatch(coercion)
                    else UNDEF
                )
                rev = dfn.get(REV)
                if rev:
                    return True, rev, False, type_expr
                if ID in dfn:
                    idref = dfn[ID]
                    if idref is None:
                        return False, None, False, type_expr
                    return True, idref, idref == key, type_expr
                if ":" in key:
                    return True, key, True, type_expr
                return (
                    False,
                    (self.vocab + key if self.vocab else None),
                    False,
                    type_expr,
                )
            return False, None, False, UNDEF

        stack: list[list[Any]] = []
        pending: tuple[Any, bool] | None = (expr, term_name)
        result: Any = None

        while True:
            if pending is not None:
                p_expr, p_own = pending
                pending = None
                done, imm, dep, suffix, check_pfx = plan_expr(p_expr, p_own)
                if done:
                    result = imm
                else:
                    assert dep is not None
                    if dep in resolved:
                        dep_val = resolved[dep]
                        if suffix is None:
                            result = dep_val if dep_val is not UNDEF else None
                        elif check_pfx:
                            result = (
                                dep_val + suffix
                                if isinstance(dep_val, str)
                                and prefix_allowed(dep, dep_val)
                                else imm
                            )
                        elif isinstance(dep_val, str):
                            result = dep_val + suffix
                        else:
                            result = imm
                    else:
                        if dep in in_progress:
                            raise CYCLIC_IRI_MAPPING
                        in_progress.add(dep)
                        stack.append(["combine", dep, imm, suffix, check_pfx])
                        has_id, id_e, id_own, type_e = term_spec(dep)
                        if has_id:
                            stack.append(["term_id", dep, type_e])
                            pending = (id_e, id_own)
                        elif type_e is not UNDEF:
                            stack.append(["term_type", dep, id_e])
                            pending = (type_e, False)
                        else:
                            in_progress.remove(dep)
                            resolved[dep] = id_e
                            result = id_e
                        continue

            if not stack:
                return result if result is not UNDEF else None

            frame = stack.pop()
            kind = frame[0]
            if kind == "combine":
                _, dep_name, fallback, suffix, check_pfx = frame
                if suffix is None:
                    if result is UNDEF:
                        # Unaccepted string term definition acts as absent (UNDEF):
                        # fall back to compact IRI / @vocab expansion on dep_name.
                        is_t, pfx2, loc2 = self._prep_expand(dep_name)
                        if pfx2 == "_":
                            result = dep_name
                        elif not pfx2 and is_t and self.vocab:
                            result = self.vocab + dep_name
                        else:
                            result = dep_name
                elif check_pfx:
                    result = (
                        result + suffix
                        if prefix_allowed(dep_name, result)
                        else fallback
                    )
                elif isinstance(result, str):
                    result = result + suffix
                else:
                    result = fallback
            elif kind == "term_id":
                _, key, type_e = frame
                id_val = result
                if type_e is not UNDEF:
                    stack.append(["term_type", key, id_val])
                    pending = (type_e, False)
                else:
                    in_progress.remove(key)
                    resolved[key] = id_val
                    result = id_val
            elif kind == "term_type":
                _, key, id_val = frame
                in_progress.remove(key)
                resolved[key] = id_val
                result = id_val

    def _prep_expand(self, expr: str) -> tuple[bool, str | None, str]:
        if ":" not in expr:
            return True, None, expr
        pfx, local = expr.split(":", 1)
        if not local.startswith("//"):
            return False, pfx, local
        else:
            return False, None, expr

    def _term_dict(self, term: Term) -> _TermSerialization:
        """
        Converts a Term object into a term definition suitable for JSON-LD
        (§9.15, §9.15.1).

        If the term only has an ID, a simple term definition (the bare IRI) is
        returned instead of an expanded term definition.
        """
        tdict: _ExpandedTermDict = {}
        if term.type is not UNDEF:
            tdict["@type"] = term.type
        if term.container:
            container = list(term.container)
            tdict["@container"] = container[0] if len(container) == 1 else container
        if term.language != UNDEF:
            tdict["@language"] = term.language
        # @reverse cannot be null (§9.15.1), so a null id is always written as @id
        if term.reverse and term.id is not None:
            tdict["@reverse"] = term.id
        else:
            tdict["@id"] = term.id
        if tdict.keys() == {"@id"} and term.prefix == _is_simple_prefix(
            term.name, term.id
        ):
            # Return a simplified representation if the term only has an ID
            return tdict["@id"]
        # Only "@prefix": true makes an expanded term definition a prefix
        # (Create Term Definition, step 25).
        if term.prefix:
            tdict["@prefix"] = True
        return tdict

    def to_dict(self) -> dict[str, Any]:
        """
        Returns a dictionary representation of the context that can be
        serialized to JSON.

        Returns:
            a dictionary representation of the context.
        """
        referenced = {
            v
            for term in self.terms.values()
            for v in (term.id, term.type)
            if isinstance(v, str)
        }
        r: dict[str, _TermSerialization] = {
            name: self._term_dict(term)
            for name, term in self.terms.items()
            if not (term.id is None and name in referenced)
        }
        if self.base:
            r[BASE] = self.base
        if self.language:
            r[LANG] = self.language
        return r


class Term(NamedTuple):
    """
    Describes how a JSON key should be interpreted when parsed as RDF.

    This is the parsed form of a term definition.
    See https://www.w3.org/TR/json-ld11/#context-definitions (§9.15)
    """

    #: Typically the expanded IRI of the term.
    #: Can also be a keyword if the term is a keyword alias (§4.1.6),
    #: or None if the term was defined as null to decouple it from @vocab (§9.15).
    id: str | None
    #: The name of the term, ie the JSON key that is an alias for the id.
    name: str
    #: The type coercion of values of this term: an IRI, or one of @id, @json,
    #: @none or @vocab. None if @type was explicitly null.
    #: See https://www.w3.org/TR/json-ld11/#type-coercion (§4.2.3)
    type: Defined | str | None = UNDEF
    #: The container type(s): any of @graph, @id, @index, @language, @list, @set or @type. See:
    #: https://www.w3.org/TR/json-ld11/#syntax-tokens-and-keywords (§1.7) and the sections it references
    container: Set[_ContainerLiteral] = frozenset()
    #: A predicate IRI that should be used to interpret keys of this object,
    #: when used alongside `@container: @index`.
    #: See https://www.w3.org/TR/json-ld11/#property-based-data-indexing (§4.6.1.1)
    #: Ideally this wouldn't be called 'index' as it overrides the tuple's builtin index() method
    #: Hence the type ignore comment
    index: str | Defined | None = None  # type: ignore[assignment]
    #: The language of string values of this term.
    #: None if @language was explicitly null, ie the values have no language.
    #: See https://www.w3.org/TR/json-ld11/#string-internationalization (§4.2.4)
    language: str | Defined | None = UNDEF
    #: Indicates that this term is a reverse property (defined with @reverse
    #: instead of @id), so subject and object are swapped.
    #: See https://www.w3.org/TR/json-ld11/#reverse-properties (§4.8)
    reverse: bool = False
    #: A scoped context used inside values that use this term.
    #: See https://www.w3.org/TR/json-ld11/#scoped-contexts (§4.1.8)
    context: Any = UNDEF
    #: If true, this term may be used as the prefix of a compact IRI when
    #: expanding or compacting. If false, it may not, although it can still be
    #: used as a term in its own right.
    #: See https://www.w3.org/TR/json-ld11/#compact-iris (§4.1.5)
    prefix: bool | None = None
    #: If true, marks the term as protected, meaning a later context cannot
    #: redefine it unless the new definition is identical.
    #: See https://www.w3.org/TR/json-ld11/#protected-term-definitions (§4.1.11)
    protected: bool = False
