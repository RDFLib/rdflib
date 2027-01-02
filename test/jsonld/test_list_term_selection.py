"""
A well-formed ``rdf:List`` is written as a list object, under the term that
JSON-LD 1.1 Term Selection picks for it (JSON-LD 1.1 Processing Algorithms
and API, 4.4, with the preferences of 6.2 IRI Compaction, step 4): a term
with an ``@list`` container before one without, and in each a term with
the type or language all the members share (``@id`` for node references)
before an untyped one. An empty list, ``rdf:nil``, fits a term of any type.
Each expected document is the one pyld 3.3.0 compacts the graph to, with
three exceptions: pyld writes the empty list under an ``"@type": "@json"``
term, which reads it back as a JSON literal; under an ``@index`` term it
writes index maps, which RDFLib does not write; and it writes a nested list
under a language term, whose plain members then read back with that
language.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.namespace import RDF
from rdflib.plugins.shared.jsonld.context import Context

EX = "http://example.org/"
PREFIX = "@prefix ex: <http://example.org/> .\n"
RDF_NIL = str(RDF.nil)
RDF_TYPE = str(RDF.type)


def _serialize(turtle: str, context: dict[str, Any]) -> dict[str, Any]:
    g = Graph().parse(data=PREFIX + turtle, format="turtle")
    data = g.serialize(format="json-ld", context=context)
    assert isomorphic(g, Graph().parse(data=data, format="json-ld"))
    doc = json.loads(data)
    del doc["@context"]
    return doc


def test_a_list_of_node_references_goes_under_an_id_term_not_a_vocab_list_term() -> (
    None
):
    """The preferred values for a list of node references are ``@id`` and
    ``@none``: an ``@list`` term typed ``@vocab`` does not match, and the
    ``@id`` term without a container does."""
    context = {
        "ref": {"@id": EX + "p", "@type": "@id"},
        "L": {"@id": EX + "p", "@type": "@vocab", "@container": "@list"},
    }

    doc = _serialize("ex:s ex:p (ex:a ex:b) .", context)

    assert doc == {
        "@id": EX + "s",
        "ref": {"@list": [{"@id": EX + "a"}, {"@id": EX + "b"}]},
    }


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        pytest.param(
            {
                "p": EX + "p",
                "items": {"@id": EX + "p", "@container": "@list"},
                "q": {"@id": EX + "q", "@type": "@id"},
                "refs": {"@id": EX + "q", "@type": "@id", "@container": "@list"},
            },
            {"items": [], "refs": []},
            id="list-terms",
        ),
        pytest.param(
            {
                "names": {"@id": EX + "p", "@language": "en", "@container": "@list"},
                "q": {"@id": EX + "q", "@type": "@vocab", "@container": "@list"},
            },
            {"names": [], "q": []},
            id="language-and-vocab-list-terms",
        ),
        pytest.param(
            {
                "p": {"@id": EX + "p", "@type": "@id"},
                "q": {"@id": EX + "q", "@type": "@vocab"},
            },
            {"p": {"@list": []}, "q": {"@list": []}},
            id="coercing-terms",
        ),
        pytest.param(
            {
                "p": {"@id": EX + "p", "@type": "@id", "@container": "@set"},
                "j": {"@id": EX + "q", "@type": "@json"},
            },
            {EX + "p": {"@list": []}, EX + "q": {"@list": []}},
            id="no-fitting-term",
        ),
        pytest.param(
            {
                "p": {"@id": EX + "p", "@container": "@index"},
                "q": {"@id": EX + "q", "@container": "@index"},
            },
            {EX + "p": {"@list": []}, EX + "q": {"@list": []}},
            id="index-term",
        ),
    ],
)
def test_the_empty_list_is_an_empty_list_object(
    context: dict[str, Any], expected: dict[str, Any]
) -> None:
    doc = _serialize("ex:s ex:p () ; ex:q () .", context)

    assert doc == {"@id": EX + "s", **expected}


@pytest.mark.parametrize("container", ["@set", ["@set"], ["@index", "@set"]], ids=str)
def test_a_list_with_a_literal_member_skips_a_vocab_set_term(
    container: Any,
) -> None:
    """Under the ``@vocab`` term the literal ``"x"`` would read back as an
    IRI. No term fits the list, so it goes under the property IRI."""
    context = {
        "@vocab": EX,
        "S": {"@id": EX + "p", "@type": "@vocab", "@container": container},
    }

    doc = _serialize('ex:s ex:p ("x" ex:a), ex:o .', context)

    assert doc == {
        "@id": EX + "s",
        "S": ["o"],
        "p": {"@list": ["x", {"@id": EX + "a"}]},
    }


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        pytest.param(
            {"kind": {"@id": "@type"}},
            {"kind": RDF_NIL},
            id="type-term",
        ),
        pytest.param(
            {"types": {"@id": RDF_TYPE, "@container": "@list"}},
            {"@type": RDF_NIL},
            id="type-list-term",
        ),
    ],
)
def test_rdf_nil_as_a_type_is_the_class_iri(
    context: dict[str, Any], expected: dict[str, Any]
) -> None:
    """A value of @type is an IRI, not a list object (JSON-LD 1.1 API, 5.1.2
    step 13.4.4); pyld gives the same."""
    doc = _serialize(f"ex:s a <{RDF_NIL}> .", context)

    assert doc == {"@id": EX + "s", **expected}


def test_empty_list_with_context_object_round_trips_exported_term() -> None:
    """An empty list only selects a term that Context.to_dict() exports."""
    ctx = Context(
        {
            "a": {"@id": EX + "p", "@container": "@list"},
            "longer": {"@id": EX + "p", "@container": "@list"},
        }
    )
    g = Graph().parse(data=PREFIX + "ex:s ex:p () .", format="turtle")
    ser = g.serialize(format="json-ld", context=ctx)
    assert isomorphic(g, Graph().parse(data=ser, format="json-ld"))


def test_empty_list_skips_term_with_scoped_context() -> None:
    """A scoped context redefining @list would corrupt an empty list on parse."""
    ctx = {
        "L": "@list",
        "items": {
            "@id": EX + "p",
            "@type": EX + "T",
            "@context": {"L": EX + "L"},
        },
    }
    g = Graph().parse(data=PREFIX + "ex:s ex:p () .", format="turtle")
    ser = g.serialize(format="json-ld", context=ctx)
    assert isomorphic(g, Graph().parse(data=ser, format="json-ld"))


def test_mixed_list_plain_term_fallback_skips_scoped_context() -> None:
    """_find_plain_term must not pick a scoped-context term that alters member literals."""
    ctx = {
        "@version": 1.1,
        "ex": EX,
        "items": {"@id": "ex:p", "@context": {"@language": "de"}},
    }
    g = Graph().parse(data=PREFIX + 'ex:s ex:p ("hello" ex:o) .', format="turtle")
    ser = g.serialize(format="json-ld", context=ctx)
    assert isomorphic(g, Graph().parse(data=ser, format="json-ld"))


XSD = "http://www.w3.org/2001/XMLSchema#"
NAMES = {"@id": EX + "p", "@language": "en", "@container": "@list"}
NUMBERS = {"@id": EX + "p", "@type": XSD + "integer", "@container": "@list"}


@pytest.mark.parametrize(
    ("turtle", "context", "expected"),
    [
        pytest.param(
            'ex:s ex:p ("a"@en "b"@en) .',
            {"p": EX + "p", "names": NAMES},
            {"names": ["a", "b"]},
            id="language",
        ),
        pytest.param(
            'ex:s ex:p ("a"@en ex:a) .',
            {"names": NAMES},
            {"names": ["a", {"@id": EX + "a"}]},
            id="language-and-node",
        ),
        pytest.param(
            "ex:s ex:p (1 2) .",
            {"p": EX + "p", "numbers": NUMBERS},
            {"numbers": ["1", "2"]},
            id="datatype",
        ),
        pytest.param(
            "ex:s ex:p (1 2) .",
            {
                "xsd": XSD,
                "numbers": {
                    "@id": EX + "p",
                    "@type": "xsd:integer",
                    "@container": "@list",
                },
            },
            {"numbers": ["1", "2"]},
            id="datatype-compact-iri",
        ),
    ],
)
def test_a_list_takes_the_list_term_with_its_members_language_or_datatype(
    turtle: str, context: dict[str, Any], expected: dict[str, Any]
) -> None:
    doc = _serialize(turtle, context)

    assert doc == {"@id": EX + "s", **expected}


@pytest.mark.parametrize(
    "members",
    [
        '"a"@en "b"@de',
        '"a"@en "b"',
        'ex:a "a"@en',
        '"a"@en ("b")',
        '1 "x"',
        "1 ex:a",
    ],
)
def test_a_list_without_that_language_or_datatype_skips_the_list_term(
    members: str,
) -> None:
    """A node reference first leaves no common language (6.2, step 4.7).
    Under the language term the plain ``"b"`` of a nested list would read
    back as ``"b"@en``, which pyld writes."""
    doc = _serialize(f"ex:s ex:p ({members}) .", {"names": NAMES, "numbers": NUMBERS})

    assert set(doc) == {"@id", EX + "p"}


@pytest.mark.parametrize(
    "original",
    [
        {"@id": EX + "p", "@container": "@list", "@type": EX + "T"},
        {"@id": EX + "p", "@container": "@set"},
        EX + "p",
    ],
)
def test_empty_list_ignores_a_redefined_term(original: Any) -> None:
    ctx = Context(
        [
            {"a": original},
            {"a": EX + "q"},
        ]
    )
    graph = Graph().parse(data=PREFIX + "ex:s ex:p () .", format="turtle")
    data = graph.serialize(format="json-ld", context=ctx)
    assert isomorphic(graph, Graph().parse(data=data, format="json-ld"))


def test_empty_list_skips_type_alias_with_use_rdf_type() -> None:
    graph = Graph().parse(data=PREFIX + f"ex:s a <{RDF_NIL}> .", format="turtle")
    data = graph.serialize(
        format="json-ld", context={"kind": {"@id": "@type"}}, use_rdf_type=True
    )
    doc = json.loads(data)
    assert "kind" not in doc
    assert doc[RDF_TYPE] == {"@list": []}
    assert isomorphic(graph, Graph().parse(data=data, format="json-ld"))


@pytest.mark.parametrize(
    ("turtle", "context", "expected"),
    [
        pytest.param(
            'ex:s ex:p ("a"@en "b") .',
            {
                "p": EX + "p",
                "items": {"@id": EX + "p", "@container": "@list", "@type": None},
            },
            {"items": [{"@language": "en", "@value": "a"}, "b"]},
            id="null-type-preserves-language-tag",
        ),
        pytest.param(
            'ex:s ex:p ("a" "b") .',
            {
                "@language": "en",
                "items": {"@id": EX + "p", "@container": "@list", "@type": None},
            },
            {"items": [{"@value": "a"}, {"@value": "b"}]},
            id="null-type-preserves-plain-literals-under-default-language",
        ),
        pytest.param(
            'ex:s ex:p ("a" "b") .',
            {
                "@language": "en",
                "items": {"@id": EX + "p", "@container": "@list", "@language": None},
            },
            {"items": ["a", "b"]},
            id="null-language-compacts-plain-literals-under-default-language",
        ),
    ],
)
def test_null_type_or_language_list_term_round_trips(
    turtle: str, context: dict[str, Any], expected: dict[str, Any]
) -> None:
    doc = _serialize(turtle, context)

    assert doc == {"@id": EX + "s", **expected}
