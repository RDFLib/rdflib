"""An empty Graph is falsy, but infixowl must still use it rather than fall back
to None or skip it."""

import pytest

from rdflib import RDF, Graph, Namespace
from rdflib.extras.infixowl import (
    CastClass,
    Class,
    Individual,
    OWLRDFListProxy,
    Property,
)

EX = Namespace("http://example.org/")


@pytest.fixture
def empty_factory_graph():
    saved = Individual.factoryGraph
    Individual.factoryGraph = Graph()
    yield Individual.factoryGraph
    Individual.factoryGraph = saved


def test_class_extent_with_empty_own_graph():
    c = Class(EX.C, graph=Graph())
    c.graph.remove((None, None, None))
    assert list(c.extent) == []


def test_class_extent_uses_own_graph():
    c = Class(EX.C, graph=Graph())
    c.graph.add((EX.i, RDF.type, EX.C))
    assert list(c.extent) == [EX.i]
    assert list(c._get_extent(Graph())) == []


def test_property_extent_with_empty_own_graph():
    p = Property(EX.p, graph=Graph())
    p.graph.remove((None, None, None))
    assert list(p.extent) == []


def test_property_extent_uses_own_graph():
    p = Property(EX.p, graph=Graph())
    p.graph.add((EX.s, EX.p, EX.o))
    assert list(p.extent) == [(EX.s, EX.p, EX.o)]
    assert list(p._get_extent(Graph())) == []


def test_castclass_with_empty_factory_graph(empty_factory_graph):
    # CastClass looks in c.factoryGraph, which is empty, so it finds no class.
    c = Class(EX.C, graph=Graph())
    assert CastClass(c) is None


def test_owlrdflistproxy_with_empty_graph():
    graph = Graph()
    proxy = OWLRDFListProxy([EX.list], graph=graph)
    assert proxy.graph is graph
