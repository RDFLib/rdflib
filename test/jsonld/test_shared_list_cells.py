import json
from collections.abc import Collection
from typing import Any
from unittest.mock import patch

import pytest

from rdflib import RDF, RDFS, BNode, Dataset, Graph, Literal, Namespace
from rdflib.compare import isomorphic
from rdflib.plugins.serializers.jsonld import Converter
from rdflib.plugins.shared.jsonld.context import Context

NS = Namespace("http://example.org/ns/")
# A context whose term for ns:p writes every value of ns:p as a list.
LIST_CONTEXT = {"p": {"@id": str(NS.p), "@container": "@list"}}
COERCING_LIST_CONTEXT = {
    "p": {"@id": str(NS.p), "@container": "@list", "@type": "@id"},
    "ref": {"@id": str(NS.p), "@type": "@id"},
}


def _shared_tail_graph():
    """Two lists whose final cell is the same node, not a copy of it."""
    g = Graph()
    tail = BNode()
    head = BNode()
    g.add((tail, RDF.first, Literal("b")))
    g.add((tail, RDF.rest, RDF.nil))
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, tail))
    g.add((NS.s1, NS.p, head))
    g.add((NS.s2, NS.p, tail))
    return g, head, tail


def _long_shared_tail_graph(length: int) -> Graph:
    g = Graph()
    cells = [BNode() for _ in range(length)]
    for index, cell in enumerate(cells):
        g.add((cell, RDF.first, Literal(index)))
        g.add((cell, RDF.rest, cells[index + 1] if index + 1 < length else RDF.nil))
    g.add((NS.s1, NS.p, cells[0]))
    g.add((NS.s2, NS.p, cells[-1]))
    return g


def _shared_head_graph():
    """One list referenced from two subjects."""
    g = Graph()
    head = BNode()
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, RDF.nil))
    g.add((NS.s1, NS.p, head))
    g.add((NS.s2, NS.p, head))
    return g, head, head


def _annotated_cell_graph():
    """A list whose cell has a property besides rdf:first and rdf:rest."""
    g = Graph()
    head = BNode()
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, RDF.nil))
    g.add((head, RDFS.label, Literal("annotated cell")))
    g.add((NS.s, NS.p, head))
    return g, head, head


def _non_empty_lists(data: str, list_terms: Collection[str] = ()) -> list[Any]:
    """Every non-empty ``@list`` value in a JSON-LD document.

    A term with an ``@list`` container holds its list as a bare value; name
    such terms in ``list_terms`` to include their values. ``"@list": []`` is
    left out: it is ``rdf:nil``, a single IRI, not a list structure.
    """
    found: list[Any] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if value.get("@list"):
                found.append(value["@list"])
            for key, item in value.items():
                if key == "@context":
                    continue
                if key in list_terms and item != []:
                    found.append(item)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(json.loads(data))
    return found


def test_jsonld_shared_list_tail_round_trips():
    """
    A list cell pointed to from more than one place cannot be written as
    ``@list``: that form inlines the whole chain at a single reference and
    writes its cells nowhere else, so any other statement referring to one of
    those cells is left pointing at a node the output never defines.

    Rendering each list independently instead emitted the shared cell once per
    referring list, so the round-tripped graph gained triples: 6 in, 8 out,
    non-isomorphic.

    Same defect class as ``test_turtle_shared_list_tail_round_trips`` and
    ``test_longturtle_shared_list_tail_round_trips``; the JSON-LD converter has
    its own chain walk and so needed the same reference check.
    """
    g, _head, _tail = _shared_tail_graph()

    data = g.serialize(format="json-ld")
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert len(g2) == len(g)
    assert isomorphic(g, g2)
    # The chain is stated explicitly rather than inlined.
    assert _non_empty_lists(data) == []
    assert len(list(g2.triples((None, RDF.first, None)))) == 2
    assert len(list(g2.triples((None, RDF.rest, None)))) == 2


def test_a_shared_list_head_round_trips():
    """Sharing the head, not an interior cell, is the same defect: 4 in, 6 out."""
    g, _head, _tail = _shared_head_graph()

    data = g.serialize(format="json-ld")
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert len(g2) == len(g)
    assert isomorphic(g, g2)
    assert _non_empty_lists(data) == []


def test_to_collection_rejects_a_multiply_referenced_cell():
    """The decision itself, so the reason survives a refactor of the caller."""
    g, head, tail = _shared_tail_graph()
    converter = Converter(Context(), False, None)

    assert converter.to_collection(g, head) is None
    assert converter.to_collection(g, tail) is None


@pytest.mark.parametrize("auto_compact", [False, True])
@pytest.mark.parametrize(
    "build",
    [_shared_tail_graph, _shared_head_graph, _annotated_cell_graph],
    ids=["shared-tail", "shared-head", "annotated-cell"],
)
def test_a_list_container_term_is_not_used_for_a_chain_that_is_not_a_list(
    build, auto_compact
):
    """A term declared with ``"@container": "@list"`` is the ``@list`` form too.

    It must not be chosen for a chain that cannot be written as a list. It was
    chosen for any object with an ``rdf:first``, and the refused chain then
    raised ``TypeError: 'NoneType' object is not iterable``.
    """
    g, _head, _tail = build()

    data = g.serialize(
        format="json-ld", context=LIST_CONTEXT, auto_compact=auto_compact
    )
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert isomorphic(g, g2)


def test_a_privately_owned_list_is_still_written_as_a_list():
    """The fix must not stop ordinary lists from using ``@list``."""
    g = Graph()
    g.add((NS.s, NS.p, RDF.nil))
    collection = BNode()
    second = BNode()
    g.add((collection, RDF.first, Literal("a")))
    g.add((collection, RDF.rest, second))
    g.add((second, RDF.first, Literal("b")))
    g.add((second, RDF.rest, RDF.nil))
    g.add((NS.owner, NS.items, collection))

    data = g.serialize(format="json-ld")
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert len(_non_empty_lists(data)) == 1
    assert isomorphic(g, g2)


def test_a_privately_owned_list_still_uses_a_list_container_term():
    g = Graph()
    head = BNode()
    second = BNode()
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, second))
    g.add((second, RDF.first, Literal("b")))
    g.add((second, RDF.rest, RDF.nil))
    g.add((NS.s, NS.p, head))

    data = g.serialize(format="json-ld", context=LIST_CONTEXT)
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert json.loads(data)["p"] == ["a", "b"]
    assert isomorphic(g, g2)


@pytest.mark.parametrize("context", [None, LIST_CONTEXT, COERCING_LIST_CONTEXT])
def test_a_list_cell_shared_across_named_graphs_round_trips(context):
    """References are counted across the whole dataset, not per graph.

    The Serialize RDF as JSON-LD Algorithm (JSON-LD 1.1 Processing Algorithms
    and API, section 8.4) keeps one "referenced once" map for all graphs, so a
    cell that another named graph points at cannot be inlined either: the
    other graph's reference would be left dangling.
    """
    ds = Dataset()
    g1, g2 = ds.graph(NS.g1), ds.graph(NS.g2)
    cell = BNode()
    g1.add((cell, RDF.first, Literal("a")))
    g1.add((cell, RDF.rest, RDF.nil))
    g1.add((NS.s1, NS.p, cell))
    g2.add((NS.s2, NS.p, cell))

    data = ds.serialize(format="json-ld", context=context)
    ds2 = Dataset()
    ds2.parse(data=data, format="json-ld")

    (in_g1,) = ds2.graph(NS.g1).objects(NS.s1, NS.p)
    (in_g2,) = ds2.graph(NS.g2).objects(NS.s2, NS.p)
    assert in_g1 == in_g2
    assert (in_g1, RDF.first, Literal("a")) in ds2.graph(NS.g1)
    assert _non_empty_lists(data, list_terms=["p"]) == []


def _label_in_named_graph(ds: Dataset, cell: BNode):
    ds.graph(NS.g2).add((cell, RDFS.label, Literal("described elsewhere")))
    return lambda ds2: next(ds2.graph(NS.g2).subjects(RDFS.label, None))


def _label_in_default_graph(ds: Dataset, cell: BNode):
    ds.default_graph.add((cell, RDFS.label, Literal("described elsewhere")))
    return lambda ds2: next(ds2.default_graph.subjects(RDFS.label, None))


def _type_in_named_graph(ds: Dataset, cell: BNode):
    ds.graph(NS.g2).add((cell, RDF.type, RDF.List))
    return lambda ds2: next(ds2.graph(NS.g2).subjects(RDF.type, RDF.List))


def _graph(ds: Dataset, name):
    return ds.graph(name) if name is not None else ds.default_graph


@pytest.mark.parametrize("context", [None, LIST_CONTEXT, COERCING_LIST_CONTEXT])
@pytest.mark.parametrize(
    ("list_graph", "describe"),
    [
        pytest.param(NS.g1, _label_in_named_graph, id="label-in-named-graph"),
        pytest.param(NS.g1, _label_in_default_graph, id="label-in-default-graph"),
        pytest.param(NS.g1, _type_in_named_graph, id="type-in-named-graph"),
        pytest.param(None, _label_in_named_graph, id="list-in-default-graph"),
    ],
)
def test_a_list_cell_described_in_another_graph_round_trips(
    context, list_graph, describe
):
    """A cell that is a subject in another graph keeps its identity.

    Section 8.4 checks a cell's entries within its own graph, and its
    "referenced once" map counts object positions only, so by the letter the
    cell is inlined as ``@list``. Parsing then gives it a fresh blank node, and
    the other graph's statement describes a node that is no longer the cell.
    Explicit ``rdf:first``/``rdf:rest`` is always valid, so the serializer
    writes the chain that way instead.
    """
    ds = Dataset()
    g1 = _graph(ds, list_graph)
    cell = BNode()
    # A node member, so that the coercing list term is eligible for the chain.
    g1.add((cell, RDF.first, NS.a))
    g1.add((cell, RDF.rest, RDF.nil))
    g1.add((NS.s, NS.p, cell))
    find = describe(ds, cell)

    data = ds.serialize(format="json-ld", context=context)
    ds2 = Dataset()
    ds2.parse(data=data, format="json-ld")

    (listed,) = _graph(ds2, list_graph).objects(NS.s, NS.p)
    assert find(ds2) == listed
    assert (listed, RDF.first, NS.a) in _graph(ds2, list_graph)
    assert str(RDF.first) in data
    assert _non_empty_lists(data, list_terms=["p"]) == []


@pytest.mark.parametrize("context", [None, LIST_CONTEXT, COERCING_LIST_CONTEXT])
@pytest.mark.parametrize("position", [1, 2], ids=["middle-cell", "last-cell"])
def test_a_later_list_cell_described_in_another_graph_round_trips(context, position):
    """Every cell of the chain is checked, not only the head."""
    ds = Dataset()
    g1 = ds.graph(NS.g1)
    cells = [BNode() for _ in range(3)]
    for index, cell in enumerate(cells):
        g1.add((cell, RDF.first, NS[f"m{index}"]))
        g1.add((cell, RDF.rest, cells[index + 1] if index < 2 else RDF.nil))
    g1.add((NS.s, NS.p, cells[0]))
    ds.graph(NS.g2).add((cells[position], RDFS.label, Literal("described elsewhere")))

    data = ds.serialize(format="json-ld", context=context)
    ds2 = Dataset()
    ds2.parse(data=data, format="json-ld")

    parsed = ds2.graph(NS.g1)
    cell = parsed.value(NS.s, NS.p)
    for _ in range(position):
        cell = parsed.value(cell, RDF.rest)
    assert next(ds2.graph(NS.g2).subjects(RDFS.label, None)) == cell


@pytest.mark.parametrize("context", [None, LIST_CONTEXT, COERCING_LIST_CONTEXT])
def test_lists_in_separate_named_graphs_are_still_written_as_lists(context):
    """Counting across graphs must not reject a list each graph owns alone.

    This is also the positive control for ``_non_empty_lists`` with
    ``list_terms``: it must find both lists under each context.
    """
    ds = Dataset()
    for name in ("g1", "g2"):
        graph = ds.graph(NS[name])
        head = BNode()
        # A node member, so that the coercing list term is eligible.
        graph.add((head, RDF.first, NS[name]))
        graph.add((head, RDF.rest, RDF.nil))
        graph.add((NS.s, NS.p, head))

    data = ds.serialize(format="json-ld", context=context)

    assert len(_non_empty_lists(data, list_terms=["p"])) == 2


@pytest.mark.parametrize("auto_compact", [False, True])
@pytest.mark.parametrize(
    "build",
    [_shared_tail_graph, _shared_head_graph, _annotated_cell_graph],
    ids=["shared-tail", "shared-head", "annotated-cell"],
)
def test_rejected_list_with_a_coercing_fallback_round_trips(build, auto_compact):
    """An @id fallback must emit the cells as well as references to them."""
    g, _head, _tail = build()

    data = g.serialize(
        format="json-ld", context=COERCING_LIST_CONTEXT, auto_compact=auto_compact
    )
    g2 = Graph().parse(data=data, format="json-ld")

    assert len(g2) == len(g)
    assert isomorphic(g, g2)


@pytest.mark.parametrize(
    "other",
    [{"@id": str(NS.p)}, {"@id": str(NS.p), "@type": "@vocab"}],
    ids=["plain", "vocab"],
)
@pytest.mark.parametrize(
    "build",
    [_shared_tail_graph, _shared_head_graph, _annotated_cell_graph],
    ids=["shared-tail", "shared-head", "annotated-cell"],
)
def test_a_rejected_list_keeps_the_term_for_node_references(build, other):
    """Only a chain written as ``@list`` may use the term the list pass finds.

    For a node reference, JSON-LD 1.1 term selection prefers an ``@id`` term
    with an ``@set`` container to a plain or ``@vocab`` term; pyld agrees.
    ``find_term`` skips ``@set`` terms when asked for an ``@list`` term, so its
    fallback must not be used for a chain that is written explicitly.
    """
    g, _head, _tail = build()
    context = {
        "other": other,
        "refs": {"@id": str(NS.p), "@type": "@id", "@container": "@set"},
    }

    data = g.serialize(format="json-ld", context=context)
    nodes = json.loads(data)["@graph"]

    assert [node for node in nodes if "other" in node] == []
    references = sum(len(node.get("refs", [])) for node in nodes)
    assert references == len(list(g.triples((None, NS.p, None))))
    assert isomorphic(g, Graph().parse(data=data, format="json-ld"))


def test_a_privately_owned_list_keeps_the_term_the_list_pass_finds():
    """A chain that is written as ``@list`` still uses that term."""
    g = Graph()
    head, second = BNode(), BNode()
    g.add((head, RDF.first, Literal("a")))
    g.add((head, RDF.rest, second))
    g.add((second, RDF.first, Literal("b")))
    g.add((second, RDF.rest, RDF.nil))
    g.add((NS.s, NS.p, head))
    context = {
        "other": {"@id": str(NS.p)},
        "refs": {"@id": str(NS.p), "@type": "@id", "@container": "@set"},
    }

    data = g.serialize(format="json-ld", context=context)

    assert json.loads(data)["other"] == {"@list": ["a", "b"]}
    assert isomorphic(g, Graph().parse(data=data, format="json-ld"))


@pytest.mark.parametrize("context", [None, LIST_CONTEXT, COERCING_LIST_CONTEXT])
def test_long_list_with_a_shared_tail_round_trips(context):
    """Explicit list cells must not consume stack proportional to length."""
    g = _long_shared_tail_graph(500)

    data = g.serialize(format="json-ld", context=context)
    g2 = Graph().parse(data=data, format="json-ld")

    assert len(g2) == len(g)
    assert isomorphic(g, g2)


@pytest.mark.parametrize("length", [50, 100, 200])
def test_shared_tail_list_serialization_has_linear_traversal_work(length):
    """Rejecting @list must not rescan the remaining chain for every cell."""
    g = _long_shared_tail_graph(length)

    with patch.object(g, "predicate_objects", wraps=g.predicate_objects) as traversal:
        data = g.serialize(format="json-ld")

    # Allow several passes, but reject the repeated suffix walks that made
    # even a 2,000-cell list take seconds. Operation counts avoid timing flakes.
    assert traversal.call_count <= 10 * length
    g2 = Graph().parse(data=data, format="json-ld")
    assert len(g2) == len(g)
    assert isomorphic(g, g2)


@pytest.mark.parametrize("length", [50, 100, 200])
@pytest.mark.parametrize(
    "context",
    [{"p": {"@id": str(NS.p), "@type": "@id"}}, COERCING_LIST_CONTEXT],
    ids=["id-terms", "list-container-with-id-fallback"],
)
def test_shared_head_list_with_coerced_references_has_linear_traversal_work(
    length, context
):
    """A shared list head does not make traversal of its suffix quadratic."""
    g = _long_shared_tail_graph(length)
    head = g.value(NS.s1, NS.p)
    assert isinstance(head, BNode)
    g.set((NS.s2, NS.p, head))
    context = {**context, "rest": {"@id": str(RDF.rest), "@type": "@id"}}

    with patch.object(g, "predicate_objects", wraps=g.predicate_objects) as traversal:
        data = g.serialize(format="json-ld", context=context)

    # Only the shared head is emitted explicitly. The rest of the chain is a
    # well-formed list, written as a list object under rdf:rest whatever the
    # terms (JSON-LD 1.1 API, 8.4 step 6.4); pyld does the same.
    assert traversal.call_count <= 10 * length
    g2 = Graph().parse(data=data, format="json-ld")
    assert len(g2) == len(g)
    assert isomorphic(g, g2)
    assert _non_empty_lists(data) == [list(range(1, length))]


@pytest.mark.parametrize("length", [50, 100, 200])
@pytest.mark.parametrize("shared", ["head", "tail"])
def test_choosing_between_rest_terms_has_linear_traversal_work(length, shared):
    """Walking a chain to choose between two terms must not rescan it.

    The plain term is the one found for ``@list`` and the ``@id`` term with an
    ``@set`` container the one found without a container, so the choice for
    each ``rdf:rest`` depends on whether the rest of the chain is a list.
    """
    g = _long_shared_tail_graph(length)
    if shared == "head":
        head = g.value(NS.s1, NS.p)
        assert isinstance(head, BNode)
        g.set((NS.s2, NS.p, head))
    context = {
        "p": {"@id": str(NS.p), "@type": "@id"},
        "rest": {"@id": str(RDF.rest)},
        "rests": {"@id": str(RDF.rest), "@type": "@id", "@container": "@set"},
    }

    with patch.object(g, "predicate_objects", wraps=g.predicate_objects) as traversal:
        data = g.serialize(format="json-ld", context=context)

    assert traversal.call_count <= 10 * length
    g2 = Graph().parse(data=data, format="json-ld")
    assert len(g2) == len(g)
    assert isomorphic(g, g2)


def test_a_rejected_prefix_does_not_reject_a_private_suffix():
    g, head, tail = _shared_tail_graph()
    g.remove((NS.s2, NS.p, tail))
    g.add((head, RDFS.label, Literal("annotated cell")))

    data = g.serialize(format="json-ld")
    g2 = Graph().parse(data=data, format="json-ld")

    assert len(_non_empty_lists(data)) == 1
    assert isomorphic(g, g2)


def test_rejected_lists_are_reconsidered_on_the_next_conversion():
    g, _head, tail = _shared_tail_graph()
    converter = Converter(Context(), False, False)
    first = json.dumps(converter.convert(g))
    assert _non_empty_lists(first) == []

    # Reuse the converter after the list becomes private. Graph-local rejection
    # decisions must not survive into another conversion of the same nodes.
    g.remove((NS.s2, NS.p, tail))
    second = json.dumps(converter.convert(g))
    g2 = Graph().parse(data=second, format="json-ld")

    assert len(_non_empty_lists(second)) == 1
    assert isomorphic(g, g2)


def test_coerced_list_member_keeps_its_description():
    """Coercing list members to references must preserve their properties."""
    g = Graph()
    head, member = BNode(), BNode()
    g.add((NS.s, NS.p, head))
    g.add((head, RDF.first, member))
    g.add((head, RDF.rest, RDF.nil))
    g.add((member, RDFS.label, Literal("list member")))

    data = g.serialize(format="json-ld", context=COERCING_LIST_CONTEXT)
    g2 = Graph().parse(data=data, format="json-ld")

    assert len(g2) == len(g)
    assert isomorphic(g, g2)
