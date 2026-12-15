"""
A JSON-LD value with a language tag that is not well-formed, such as
``"en_US"``, gives no triple, and the rest of the document is read
(https://www.w3.org/TR/json-ld11-api/#object-to-rdf-conversion step 7).
The parser warns about the dropped value, as expansion SHOULD warn about the
tag. Before, ``Literal`` raised ``ValueError`` and the whole parse failed.
In a list, the member keeps its cell, without ``rdf:first``
(https://www.w3.org/TR/json-ld11-api/#list-to-rdf-conversion step 3.3).
"""

from __future__ import annotations

import json
import warnings
from typing import Any

import pytest

from rdflib import RDF, XSD, BNode, Graph, Literal, Namespace
from rdflib.compare import isomorphic

NS = Namespace("http://example.org/")
BAD = {"@value": "x", "@language": "en_US"}
C1, C2, C3 = BNode(), BNode(), BNode()


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        pytest.param(
            {
                "@id": str(NS.s),
                str(NS.p): BAD,
                str(NS.q): "ok",
            },
            [(NS.s, NS.q, Literal("ok"))],
            id="value-object",
        ),
        pytest.param(
            {
                "@context": {"@language": "en_US"},
                "@id": str(NS.s),
                str(NS.p): "x",
                str(NS.q): {"@id": str(NS.o)},
            },
            [(NS.s, NS.q, NS.o)],
            id="default-language",
        ),
        pytest.param(
            {
                "@context": {"p": {"@id": str(NS.p), "@language": "en_US"}},
                "@id": str(NS.s),
                "p": "x",
                str(NS.q): "ok",
            },
            [(NS.s, NS.q, Literal("ok"))],
            id="term-language",
        ),
        pytest.param(
            {
                "@context": {"p": {"@id": str(NS.p), "@container": "@language"}},
                "@id": str(NS.s),
                "p": {"en_US": "x", "en": "y"},
            },
            [(NS.s, NS.p, Literal("y", lang="en"))],
            id="language-map-key",
        ),
        pytest.param(
            {"@id": str(NS.s), str(NS.p): {"@list": ["a", BAD, "b"]}},
            [
                (NS.s, NS.p, C1),
                (C1, RDF.first, Literal("a")),
                (C1, RDF.rest, C2),
                (C2, RDF.rest, C3),
                (C3, RDF.first, Literal("b")),
                (C3, RDF.rest, RDF.nil),
            ],
            id="list-member",
        ),
        pytest.param(
            {"@id": str(NS.s), str(NS.p): {"@list": [BAD]}},
            [(NS.s, NS.p, C1), (C1, RDF.rest, RDF.nil)],
            id="only-list-member",
        ),
    ],
)
def test_ill_formed_language_tag_drops_only_its_value(
    doc: dict[str, Any], expected: list[Any]
) -> None:
    with pytest.warns(UserWarning, match="ill-formed language tag 'en_US'"):
        g = Graph().parse(data=json.dumps(doc), format="json-ld")

    want = Graph()
    for triple in expected:
        want.add(triple)
    assert isomorphic(g, want)


@pytest.mark.parametrize(
    ("context", "key"),
    [
        ({"@language": "en_US"}, str(NS.p)),
        ({"p": {"@id": str(NS.p), "@language": "en_US"}}, "p"),
    ],
    ids=["default-language", "term-language"],
)
def test_a_boolean_ignores_an_ill_formed_language(
    context: dict[str, Any], key: str
) -> None:
    # A language applies to strings only (Value Expansion step 5).
    doc = {"@context": context, "@id": str(NS.s), key: True}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(g) == {(NS.s, NS.p, Literal("true", datatype=XSD.boolean))}


@pytest.mark.parametrize(
    "doc",
    [
        pytest.param(
            {"@id": str(NS.s), str(NS.p): {"@value": "hi", "@language": ""}},
            id="empty-value-language",
        ),
        pytest.param(
            {
                "@context": {"l": {"@id": str(NS.p), "@container": "@language"}},
                "@id": str(NS.s),
                "l": {"": "hi"},
            },
            id="empty-language-map-key",
        ),
        pytest.param(
            {"@id": str(NS.s), str(NS.p): {"@value": "hi", "@language": 123}},
            id="non-string-value-language",
        ),
        pytest.param(
            {"@context": {"@language": 123}, "@id": str(NS.s), str(NS.p): "hi"},
            id="non-string-default-language",
        ),
    ],
)
def test_empty_or_non_string_language_tag_is_dropped_with_warning(
    doc: dict[str, Any],
) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert len(g) == 0
    assert len(caught) == 1
