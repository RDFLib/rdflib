"""An empty Graph passed as a context is still a context, not "no context"."""

from __future__ import annotations

import pytest

from rdflib.graph import ConjunctiveGraph, Dataset, Graph
from rdflib.term import Node, URIRef

S = URIRef("urn:example:s")
P = URIRef("urn:example:p")
O_DEFAULT = URIRef("urn:example:o-default")
O_G1 = URIRef("urn:example:o-g1")
G1 = URIRef("urn:example:g1")
G_EMPTY = URIRef("urn:example:g-empty")


@pytest.fixture(
    params=[
        pytest.param((ConjunctiveGraph, False), id="ConjunctiveGraph"),
        pytest.param((Dataset, False), id="Dataset"),
        pytest.param((Dataset, True), id="Dataset-default_union"),
    ]
)
def container(request: pytest.FixtureRequest) -> ConjunctiveGraph:
    cls, default_union = request.param
    if cls is ConjunctiveGraph:
        with pytest.warns(DeprecationWarning):
            ds = ConjunctiveGraph()
    else:
        ds = Dataset(default_union=default_union)
    ds.add((S, P, O_DEFAULT))
    ds.add((S, P, O_G1, Graph(identifier=G1)))
    return ds


def test_triples_empty_context_with_no_data(container: ConjunctiveGraph) -> None:
    empty = Graph(identifier=G_EMPTY)
    assert len(empty) == 0
    assert list(container.triples((None, None, None), context=empty)) == []


def test_triples_empty_context_resolves_by_identifier(
    container: ConjunctiveGraph,
) -> None:
    # The passed graph is empty, but it names a context that holds data in
    # the container's store.
    named = Graph(identifier=G1)
    assert len(named) == 0
    assert list(container.triples((None, None, None), context=named)) == [(S, P, O_G1)]


def test_triples_context_keyword_wins_over_empty_quad_context(
    container: ConjunctiveGraph,
) -> None:
    empty = Graph(identifier=G_EMPTY)
    assert (
        list(container.triples((None, None, None, Graph(identifier=G1)), context=empty))
        == []
    )


def test_contains_empty_context(container: ConjunctiveGraph) -> None:
    assert (S, P, O_G1, Graph(identifier=G1)) in container
    assert (S, P, O_G1, Graph(identifier=G_EMPTY)) not in container
    assert (S, P, O_DEFAULT, Graph(identifier=G_EMPTY)) not in container


def test_triples_choices_empty_context(container: ConjunctiveGraph) -> None:
    objects: list[Node] = [O_DEFAULT, O_G1]
    choices = container.triples_choices(
        (S, P, objects), context=Graph(identifier=G_EMPTY)
    )
    assert list(choices) == []


def test_remove_quad_with_empty_context(container: ConjunctiveGraph) -> None:
    before = set(container.quads((None, None, None, None)))
    container.remove((S, P, O_G1, Graph(identifier=G_EMPTY)))
    container.remove((S, P, O_DEFAULT, Graph(identifier=G_EMPTY)))
    assert set(container.quads((None, None, None, None))) == before
