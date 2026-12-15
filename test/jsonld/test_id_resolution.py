"""
IRI expansion of an ``@id`` value (JSON-LD 1.1 API, section 5.2.2).

Only ``"@"`` followed by ASCII letters has the form of a keyword (step 2), so
a string such as ``"@1"`` is a relative IRI reference. A term that is an alias
of a keyword expands to that keyword, also where *vocab* is false (step 4), so
it is no IRI. A string that is not an IRI, such as one with a space, gives no
node, also as the value of a ``"@type": "@id"`` term.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.plugins.shared.jsonld.context import Context

BASE = Namespace("http://base.org/")
EX = Namespace("http://ex.org/")
CONTEXT = {"@base": str(BASE), "p": {"@id": str(EX.p)}}
ID_TERM = {**CONTEXT, "p": {"@id": str(EX.p), "@type": "@id"}}


def _parse(doc: dict[str, Any]) -> set[tuple[Any, Any, Any]]:
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld")
    return set(g)


NOT_KEYWORD_FORM = ["@1", "@a1", "@foo.bar", "@é"]


@pytest.mark.parametrize("value", NOT_KEYWORD_FORM)
def test_at_string_not_of_keyword_form_resolves_as_object(value: str) -> None:
    doc = {"@context": CONTEXT, "@id": "s", "p": {"@id": value}}
    assert _parse(doc) == {(BASE.s, EX.p, URIRef(BASE + value))}


@pytest.mark.parametrize("value", NOT_KEYWORD_FORM)
def test_at_string_not_of_keyword_form_resolves_as_subject(value: str) -> None:
    doc = {"@context": CONTEXT, "@id": value, "p": "v"}
    assert _parse(doc) == {(URIRef(BASE + value), EX.p, Literal("v"))}


@pytest.mark.parametrize("value", NOT_KEYWORD_FORM)
def test_at_string_not_of_keyword_form_resolves_under_id_term(value: str) -> None:
    doc = {"@context": ID_TERM, "@id": "s", "p": value}
    assert _parse(doc) == {(BASE.s, EX.p, URIRef(BASE + value))}


def test_string_with_a_space_under_id_term_adds_no_triple() -> None:
    doc = {"@context": ID_TERM, "@id": "s", "p": ["a b", "o"]}
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


ALIASES: dict[str, Any] = {
    "id": "@id",
    "type": "@type",
    "idx": "@index",
    "idx_exp": {"@id": "@index"},
    "dir": "@direction",
    "dir_exp": {"@id": "@direction"},
    "base_kw": "@base",
    "base_exp": {"@id": "@base"},
    "vocab_kw": "@vocab",
    "vocab_exp": {"@id": "@vocab"},
}


@pytest.mark.parametrize("alias", ALIASES)
def test_keyword_alias_object_id_adds_no_triple(alias: str) -> None:
    doc = {
        "@context": {**CONTEXT, **ALIASES},
        "@id": "s",
        "p": [{"@id": alias}, {"@id": "o"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("alias", ALIASES)
def test_keyword_alias_with_vocab_object_id_adds_no_triple(alias: str) -> None:
    doc = {
        "@context": {**CONTEXT, "@vocab": str(EX), **ALIASES},
        "@id": "s",
        "p": [{"@id": alias}, {"@id": "o"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("alias", ALIASES)
def test_keyword_alias_subject_id_adds_no_node(alias: str) -> None:
    doc = {
        "@context": {**CONTEXT, **ALIASES},
        "@graph": [{"@id": alias, "p": "v"}, {"@id": "s", "p": "v"}],
    }
    assert _parse(doc) == {(BASE.s, EX.p, Literal("v"))}


@pytest.mark.parametrize("alias", ALIASES)
def test_keyword_alias_under_id_term_adds_no_triple(alias: str) -> None:
    doc = {"@context": {**ID_TERM, **ALIASES}, "@id": "s", "p": [alias, "o"]}
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize("alias", ["idx", "idx_exp", "dir", "dir_exp"])
def test_non_node_keyword_alias_as_key_adds_no_predicate_triple(alias: str) -> None:
    doc = {
        "@context": {**CONTEXT, **ALIASES},
        "@id": "s",
        alias: "ignored",
        "p": "v",
    }
    assert _parse(doc) == {(BASE.s, EX.p, Literal("v"))}


def test_keyword_alias_still_works_as_a_key() -> None:
    doc = {"@context": {**CONTEXT, "id": "@id"}, "id": "s", "p": {"id": "o"}}
    assert _parse(doc) == {(BASE.s, EX.p, BASE.o)}


@pytest.mark.parametrize(
    ("alias_def", "expected"),
    [
        ({"id": "@id"}, "@id"),
        ({"idx": "@index"}, "@index"),
        ({"idx": {"@id": "@index"}}, "@index"),
        ({"dir": "@direction"}, "@direction"),
        ({"dir": {"@id": "@direction"}}, "@direction"),
        ({"base_kw": {"@id": "@base"}}, "@base"),
    ],
)
def test_context_resolve_gives_the_keyword_of_an_alias(
    alias_def: dict[str, Any], expected: str
) -> None:
    name = next(iter(alias_def))
    context = Context({"@base": str(BASE), **alias_def})
    assert context.resolve(name) == expected


def test_rejected_protected_keyword_alias_override_keeps_alias() -> None:
    doc = {
        "@context": {"@protected": True, "id": "@id"},
        "@graph": [
            {
                "@context": {"id": "@type"},
                "id": "http://example.org/s",
                "http://example.org/p": "v",
            }
        ],
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert list(g) == [
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            Literal("v"),
        )
    ]
