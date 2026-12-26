import logging

import pytest

from rdflib import RDF, RDFS, BNode, Dataset, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.term import Node


def test_scenario() -> None:
    # Taken from https://github.com/RDFLib/rdflib/blob/8a92d3565bf2e502a7c4cadb34b29db72c89d623/rdflib/collection.py#L272-L304
    g = Graph()

    c = Collection(g, BNode())

    assert len(c) == 0

    c = Collection(g, BNode(), [Literal("1"), Literal("2"), Literal("3"), Literal("4")])

    assert len(c) == 4

    assert c[1] == Literal("2"), c[1]

    del c[1]

    assert list(c) == [Literal("1"), Literal("3"), Literal("4")], list(c)

    with pytest.raises(IndexError):
        del c[500]

    c.append(Literal("5"))

    logging.debug("list(c) = %s", list(c))

    for i in c:
        logging.debug("i = %s", i)

    del c[3]

    c.clear()

    assert len(c) == 0


@pytest.mark.parametrize("index", [-1, -2, 2, 3])
def test_getitem_out_of_range_raises_index_error(index: int) -> None:
    g = Graph()
    c = Collection(g, BNode(), [Literal("a"), Literal("b")])

    with pytest.raises(IndexError):
        c[index]


@pytest.mark.parametrize("index", [-1, -2, 2, 3])
def test_setitem_out_of_range_raises_index_error(index: int) -> None:
    g = Graph()
    c = Collection(g, BNode(), [Literal("a"), Literal("b")])
    triples = set(g)

    with pytest.raises(IndexError):
        c[index] = Literal("z")

    assert set(g) == triples
    assert list(c) == [Literal("a"), Literal("b")]


def test_setitem_past_end_leaves_other_lists_unchanged() -> None:
    g = Graph()
    c1 = Collection(g, BNode(), [Literal("a"), Literal("b")])
    c2 = Collection(g, BNode(), [Literal("c")])

    with pytest.raises(IndexError):
        c1[2] = Literal("z")

    assert (RDF.nil, None, None) not in g
    assert list(c1) == [Literal("a"), Literal("b")]
    assert list(c2) == [Literal("c")]


@pytest.mark.parametrize("index", [-1, -2, 2, 3])
def test_delitem_out_of_range_raises_index_error(index: int) -> None:
    g = Graph()
    c = Collection(g, BNode(), [Literal("a"), Literal("b")])
    triples = set(g)

    with pytest.raises(IndexError):
        del c[index]

    assert set(g) == triples


def test_empty_list_item_access_raises_index_error() -> None:
    g = Graph()
    c = Collection(g, RDF.nil)

    with pytest.raises(IndexError):
        c[0]
    with pytest.raises(IndexError):
        c[0] = Literal("z")

    assert set(g) == set()


@pytest.mark.parametrize("cleared", [False, True], ids=["fresh", "cleared"])
def test_mutable_empty_list_item_access(cleared: bool) -> None:
    g = Graph()
    c = Collection(g, BNode())
    if cleared:
        c.append(Literal("old"))
        c.clear()

    with pytest.raises(IndexError):
        c[0]
    with pytest.raises(IndexError):
        c[0] = Literal("z")
    with pytest.raises(IndexError):
        del c[0]

    assert len(g) == 0
    c.append(Literal("new"))
    assert c[0] == Literal("new")


def test_in_range_item_access() -> None:
    g = Graph()
    c = Collection(g, BNode(), [Literal("a"), Literal("b"), Literal("c")])

    assert [c[0], c[1], c[2]] == [Literal("a"), Literal("b"), Literal("c")]

    c[0] = Literal("x")
    c[2] = Literal("z")
    assert list(c) == [Literal("x"), Literal("b"), Literal("z")]

    del c[2]
    assert list(c) == [Literal("x"), Literal("b")]
    assert len(g) == 4


@pytest.mark.parametrize("store", ["Memory", "SimpleMemory"])
def test_delitem_first(store: str) -> None:
    g = Graph(store)
    head = BNode()
    c = Collection(g, head, [Literal("a"), Literal("b"), Literal("c")])

    del c[0]
    assert list(c) == [Literal("b"), Literal("c")]
    assert c[0] == Literal("b")
    assert g.value(head, RDF.first) == Literal("b")
    assert len(g) == 4

    del c[0]
    assert list(c) == [Literal("c")]
    assert len(g) == 2

    del c[0]
    assert len(g) == 0


def test_delitem_first_leaves_shared_tail_unchanged() -> None:
    g = Graph()
    head1, head2, tail = BNode(), BNode(), BNode()
    Collection(g, tail, [Literal("c"), Literal("d")])
    for head, item in ((head1, "a"), (head2, "b")):
        g.add((head, RDF.first, Literal(item)))
        g.add((head, RDF.rest, tail))
    c1, c2 = Collection(g, head1), Collection(g, head2)

    del c1[0]

    assert [c1[0], c1[1]] == [Literal("c"), Literal("d")]
    assert list(c2) == [Literal("b"), Literal("c"), Literal("d")]


def test_delitem_first_moves_only_the_list_triples() -> None:
    g = Graph()
    head = BNode()
    c = Collection(g, head, [Literal("a"), Literal("b")])
    second = g.value(head, RDF.rest)
    assert isinstance(second, BNode)
    g.add((head, RDFS.label, Literal("head")))
    g.add((second, RDFS.label, Literal("second")))

    del c[0]

    assert list(c) == [Literal("b")]
    assert list(g.objects(head, RDFS.label)) == [Literal("head")]
    assert (second, RDFS.label, Literal("second")) in g


def test_delitem_first_preserves_tail_referenced_in_another_graph() -> None:
    dataset = Dataset()
    g = dataset.graph(URIRef("urn:list"))
    other = dataset.graph(URIRef("urn:other"))
    head = BNode()
    c = Collection(g, head, [Literal("a"), Literal("b"), Literal("c")])
    tail = g.value(head, RDF.rest)
    assert isinstance(tail, BNode)
    other.add((head, RDF.rest, tail))

    del c[0]

    assert list(c) == [Literal("b"), Literal("c")]
    assert (head, RDF.rest, tail) in other
    assert list(g.items(tail)) == [Literal("b"), Literal("c")]


def test_delitem_first_preserves_named_tail() -> None:
    g = Graph()
    head, tail = BNode(), URIRef("urn:tail")
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, tail))
    Collection(g, tail, [Literal("b")])
    c = Collection(g, head)

    del c[0]

    assert list(c) == list(g.items(tail)) == [Literal("b")]


@pytest.mark.parametrize("unsupported", [True, False])
def test_delitem_first_without_memberships(
    monkeypatch: pytest.MonkeyPatch, unsupported: bool
) -> None:
    g = Graph()
    head = BNode()
    c = Collection(g, head, [Literal("a"), Literal("b")])
    tail = g.value(head, RDF.rest)
    assert isinstance(tail, BNode)

    def quads(pattern: object) -> object:
        if unsupported:
            raise NotImplementedError
        return iter(())

    monkeypatch.setattr(g.store, "quads", quads)

    del c[0]

    assert list(c) == list(g.items(tail)) == [Literal("b")]


def test_empty_list() -> None:
    nil = URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#nil")
    g = Graph()

    c = Collection(g, nil)

    assert set(g) == set(), "Collection changed the graph"

    assert len(c) == 0


@pytest.mark.parametrize(
    "items",
    [
        pytest.param([Literal(0), Literal(1)], id="zero"),
        pytest.param([Literal(False), Literal(True)], id="false"),
        pytest.param([Literal(""), Literal("a")], id="empty-string"),
        pytest.param([Literal(0.0), Literal(1.0)], id="zero-double"),
        pytest.param([Literal(1), Literal(0)], id="zero-last"),
    ],
)
def test_getitem_returns_falsy_items(items: list[Node]) -> None:
    g = Graph()
    c = Collection(g, BNode(), items)

    assert [c[index] for index in range(len(items))] == items


def test_getitem_raises_key_error_for_cell_without_first() -> None:
    g = Graph()
    head = BNode()
    g.add((head, RDF.rest, RDF.nil))
    c = Collection(g, head)

    with pytest.raises(KeyError):
        c[0]
