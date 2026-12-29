"""
Only an IRI or a blank node identifier can be a value of ``@type``: expansion
rejects any other value as an invalid type value (JSON-LD 1.1 Processing
Algorithms and API, section 5.1.2, step 13.4.4.1). Serialize RDF as JSON-LD
(section 8.4.2, step 5.7.5) writes an ``rdf:type`` object under ``@type`` only
when it is one of those; a literal object stays under ``rdf:type``. The
expected documents were checked with pyld's ``expand`` and ``from_rdf``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rdflib import RDF, BNode, Graph, Literal, Namespace
from rdflib.compare import isomorphic

EX = Namespace("http://example.org/")


def _round_trip(g: Graph, **kwargs: Any) -> tuple[Any, Graph]:
    data = g.serialize(format="json-ld", **kwargs)
    return json.loads(data), Graph().parse(data=data, format="json-ld")


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        pytest.param(
            None,
            [
                {
                    "@id": str(EX.s),
                    "@type": [str(EX.C)],
                    str(RDF.type): [{"@value": "lit"}],
                }
            ],
            id="no-context",
        ),
        pytest.param(
            {"@vocab": str(EX)},
            {
                "@context": {"@vocab": str(EX)},
                "@id": str(EX.s),
                "@type": "C",
                str(RDF.type): "lit",
            },
            id="vocab",
        ),
        pytest.param(
            {"@vocab": str(EX), "rdf": str(RDF)},
            {
                "@context": {"@vocab": str(EX), "rdf": str(RDF)},
                "@id": str(EX.s),
                "@type": "C",
                "rdf:type": "lit",
            },
            id="rdf-prefix",
        ),
    ],
)
def test_a_literal_type_is_written_under_rdf_type(context: Any, expected: Any) -> None:
    g = Graph()
    g.add((EX.s, RDF.type, Literal("lit")))
    g.add((EX.s, RDF.type, EX.C))

    doc, g2 = _round_trip(g, context=context)

    assert doc == expected
    assert isomorphic(g, g2)


def test_a_blank_node_type_is_written_as_an_identifier() -> None:
    g = Graph()
    t = BNode()
    g.add((EX.s, RDF.type, t))
    g.add((t, EX.p, Literal("x")))

    doc, g2 = _round_trip(g)

    assert doc == [
        {"@id": str(EX.s), "@type": [t.n3()]},
        {"@id": t.n3(), str(EX.p): [{"@value": "x"}]},
    ]
    assert isomorphic(g, g2)


def test_an_undescribed_blank_node_type_adds_no_node() -> None:
    g = Graph()
    t = BNode()
    g.add((EX.s, RDF.type, t))

    doc, g2 = _round_trip(g)

    assert doc == [{"@id": str(EX.s), "@type": [t.n3()]}]
    assert isomorphic(g, g2)


def test_use_rdf_type_writes_every_type_under_rdf_type() -> None:
    g = Graph()
    g.add((EX.s, RDF.type, Literal("lit")))
    g.add((EX.s, RDF.type, EX.C))

    doc, g2 = _round_trip(g, use_rdf_type=True)

    assert "@type" not in doc[0]
    assert sorted(map(json.dumps, doc[0][str(RDF.type)])) == sorted(
        map(json.dumps, [{"@value": "lit"}, {"@id": str(EX.C)}])
    )
    assert isomorphic(g, g2)
