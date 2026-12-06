"""The four concrete classes viewed through the closed public interface."""

from typing import TYPE_CHECKING, TypeAlias

from model import IRI, BNode, GraphName, Literal, Predicate, Subject, Triple, TripleTerm

BasicRDFTerm: TypeAlias = IRI | BNode | Literal
RDFTerm: TypeAlias = BasicRDFTerm | TripleTerm
Object: TypeAlias = RDFTerm

__all__ = [
    "IRI",
    "BNode",
    "Literal",
    "TripleTerm",
    "BasicRDFTerm",
    "RDFTerm",
    "Subject",
    "Predicate",
    "Object",
    "GraphName",
    "Triple",
    "URIRef",
]

if TYPE_CHECKING:
    URIRef = IRI
else:
    from model import __getattr__ as __getattr__
