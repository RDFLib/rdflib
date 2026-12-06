"""Exercise the proposed public type boundary on the triple-term draft."""

import json
from typing import TypeAlias

from rdflib import BNode, Graph, Literal, TripleTerm, URIRef, Variable
from rdflib.term import Identifier, Node

RDFTerm: TypeAlias = URIRef | BNode | Literal | TripleTerm


def rdf_syntax(value: RDFTerm) -> str:
    return value.n3()


def takes_string(value: str) -> str:
    return value.upper()


def bad_text(value: Identifier) -> str:
    return takes_string(value)


def bad_term(value: Variable) -> str:
    return rdf_syntax(value)


def bad_graph(value: Graph) -> str:
    return rdf_syntax(value)


def bad_literal(value: Literal) -> str:
    return takes_string(value)


s = URIRef("urn:s")
p = URIRef("urn:p")
v = Literal("chat", lang="fr")
triple = TripleTerm(s, p, TripleTerm(s, p, v))
values = (s, BNode("b"), v, triple, Variable("x"), Graph())
print(
    json.dumps(
        {
            type(x).__name__: [
                isinstance(x, Node),
                isinstance(x, Identifier),
                isinstance(x, RDFTerm),
                isinstance(x, str),
            ]
            for x in values
        }
    )
)
assert rdf_syntax(triple) == '<<( <urn:s> <urn:p> <<( <urn:s> <urn:p> "chat"@fr )>> )>>'
