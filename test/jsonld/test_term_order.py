"""
Of several equally suitable terms or prefixes, the JSON-LD serializer uses the
shortest, then the lexicographically least, whatever their order in the
context (Inverse Context Creation, JSON-LD 1.1 Processing Algorithms and API,
section 4.3, step 3; IRI Compaction, section 6.2.2, step 7.3). The expected
outputs are those of pyld. A term or prefix that is redefined for another IRI
is not used for the old one.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import Graph
from rdflib.plugins.shared.jsonld.context import Context

EX = "http://example.org/"
OTHER = "http://other.org/"
DATA = """
@prefix ex: <http://example.org/> .
ex:s ex:p (ex:a) ; ex:q ex:o .
"""
LIST_P = {"@id": EX + "p", "@container": "@list"}


def _serialize(context: Any) -> dict[str, Any]:
    out = json.loads(
        Graph()
        .parse(data=DATA, format="turtle")
        .serialize(format="json-ld", context=context)
    )
    del out["@context"]
    return out


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        pytest.param(
            {"b": LIST_P, "longer": LIST_P},
            {"@id": EX + "s", "b": [{"@id": EX + "a"}], EX + "q": {"@id": EX + "o"}},
            id="list-terms",
        ),
        pytest.param(
            {"b": EX + "q", "longer": EX + "q"},
            {
                "@id": EX + "s",
                EX + "p": {"@list": [{"@id": EX + "a"}]},
                "b": {"@id": EX + "o"},
            },
            id="terms",
        ),
        pytest.param(
            {"aa": EX + "q", "bb": EX + "q"},
            {
                "@id": EX + "s",
                EX + "p": {"@list": [{"@id": EX + "a"}]},
                "aa": {"@id": EX + "o"},
            },
            id="terms-of-one-length",
        ),
        pytest.param(
            {"ex": EX, "longer": EX},
            {
                "@id": "ex:s",
                "ex:p": {"@list": [{"@id": "ex:a"}]},
                "ex:q": {"@id": "ex:o"},
            },
            id="prefixes",
        ),
        pytest.param(
            {"ex": EX, "ey": EX},
            {
                "@id": "ex:s",
                "ex:p": {"@list": [{"@id": "ex:a"}]},
                "ex:q": {"@id": "ex:o"},
            },
            id="prefixes-of-one-length",
        ),
    ],
)
@pytest.mark.parametrize("reverse", [False, True], ids=["in-order", "reversed"])
def test_the_shortest_then_least_term_is_used(
    context: dict[str, Any], expected: dict[str, Any], reverse: bool
) -> None:
    if reverse:
        context = dict(reversed(context.items()))

    assert _serialize(context) == expected


LONGER_Q = {
    "@id": EX + "s",
    EX + "p": {"@list": [{"@id": EX + "a"}]},
    "longer": {"@id": EX + "o"},
}
LONGER_PREFIX = {
    "@id": "longer:s",
    "longer:p": {"@list": [{"@id": "longer:a"}]},
    "longer:q": {"@id": "longer:o"},
}


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        pytest.param(
            [{"b": EX + "q"}, {"b": OTHER, "longer": EX + "q"}],
            LONGER_Q,
            id="term-then-longer",
        ),
        pytest.param(
            [{"b": EX + "q", "longer": EX + "q"}, {"b": OTHER}],
            LONGER_Q,
            id="term-and-longer",
        ),
        pytest.param(
            [{"longer": EX + "q", "b": EX + "q"}, {"b": OTHER}],
            LONGER_Q,
            id="longer-and-term",
        ),
        pytest.param(
            [{"ex": EX}, {"ex": OTHER, "longer": EX}],
            LONGER_PREFIX,
            id="prefix-then-longer",
        ),
        pytest.param(
            [{"ex": EX, "longer": EX}, {"ex": OTHER}],
            LONGER_PREFIX,
            id="prefix-and-longer",
        ),
    ],
)
def test_a_redefined_term_is_not_used(
    context: list[dict[str, str]], expected: dict[str, Any]
) -> None:
    assert _serialize(context) == expected


def test_a_subcontext_keeps_the_terms_it_does_not_redefine() -> None:
    ctx = Context({"b": EX + "q", "ex": EX}).subcontext({"@vocab": OTHER})

    assert ctx.to_symbol(EX + "q") == "b"
    assert ctx.shrink_iri(EX + "s") == "ex:s"


def test_a_prefix_hidden_by_a_term_gives_way_to_the_next() -> None:
    """IRI Compaction, section 6.2.2, step 7.3: a compact IRI defined as a term
    for another IRI is skipped, and the next prefix is tried; pyld gives the
    same.
    """
    ctx = Context(
        [
            {"a": OTHER, "a:p": OTHER + "p"},
            {"a": EX, "longer": EX},
        ]
    )

    assert ctx.to_symbol(EX + "p") == "longer:p"
    assert "longer:p" in _serialize(ctx)


def test_a_used_context_reads_its_redefined_terms() -> None:
    ctx = Context({"a": EX + "p", "x": EX})
    assert ctx.find_term(EX + "p").name == "a"
    assert ctx.shrink_iri(EX + "q") == "x:q"

    ctx.load({"a": OTHER + "a", "b": EX + "p", "x": OTHER})

    assert ctx.find_term(EX + "p").name == "b"
    assert ctx.shrink_iri(EX + "q") == EX + "q"
