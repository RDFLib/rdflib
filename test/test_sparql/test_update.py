import itertools
import logging
from collections.abc import Callable

import pytest

from rdflib import Literal, Namespace, URIRef, Variable
from rdflib.compare import isomorphic
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, ConjunctiveGraph, Dataset, Graph
from test.data import TEST_DATA_DIR
from test.utils import GraphHelper
from test.utils.graph import GraphSource
from test.utils.namespace import EGDO


@pytest.mark.parametrize(
    ("graph_factory", "source"),
    list(
        itertools.product(
            [Graph, ConjunctiveGraph, Dataset],
            GraphSource.from_paths(
                TEST_DATA_DIR / "variants" / "simple_triple.ttl",
                TEST_DATA_DIR / "variants" / "relative_triple.ttl",
            ),
        )
    ),
    ids=GraphSource.idfn,
)
def test_load_into_default(
    graph_factory: Callable[[], Graph], source: GraphSource
) -> None:
    """
    Evaluation of `LOAD <source>` into default graph works correctly.
    """

    expected_graph = graph_factory()
    source.load(graph=expected_graph)

    actual_graph = graph_factory()
    actual_graph.update(f"LOAD <{source.public_id_or_path_uri()}>")

    if logging.getLogger().isEnabledFor(logging.DEBUG):
        debug_format = (
            "nquads" if isinstance(expected_graph, ConjunctiveGraph) else "ntriples"
        )
        logging.debug(
            "expected_graph = \n%s", expected_graph.serialize(format=debug_format)
        )
        logging.debug(
            "actual_graph = \n%s", actual_graph.serialize(format=debug_format)
        )

    if isinstance(expected_graph, ConjunctiveGraph):
        assert isinstance(actual_graph, ConjunctiveGraph)
        GraphHelper.assert_collection_graphs_equal(expected_graph, actual_graph)
    else:
        GraphHelper.assert_triple_sets_equals(expected_graph, actual_graph)


@pytest.mark.parametrize(
    ("graph_factory", "source"),
    list(
        itertools.product(
            [ConjunctiveGraph, Dataset],
            GraphSource.from_paths(
                TEST_DATA_DIR / "variants" / "simple_triple.ttl",
                TEST_DATA_DIR / "variants" / "relative_triple.ttl",
            ),
        )
    ),
    ids=GraphSource.idfn,
)
def test_load_into_named(
    graph_factory: Callable[[], ConjunctiveGraph], source: GraphSource
) -> None:
    """
    Evaluation of `LOAD <source> INTO GRAPH <name>` works correctly.
    """

    expected_graph = graph_factory()
    source.load(graph=expected_graph.get_context(EGDO.graph))

    actual_graph = graph_factory()

    actual_graph.update(
        f"LOAD <{source.public_id_or_path_uri()}> INTO GRAPH <{EGDO.graph}>"
    )

    if logging.getLogger().isEnabledFor(logging.DEBUG):
        debug_format = "nquads"
        logging.debug(
            "expected_graph = \n%s", expected_graph.serialize(format=debug_format)
        )
        logging.debug(
            "actual_graph = \n%s", actual_graph.serialize(format=debug_format)
        )

    GraphHelper.assert_collection_graphs_equal(expected_graph, actual_graph)


def test_reevaluation_between_updates_modify() -> None:
    """
    during an update the values should be bound once and then deleted and inserted
    once per valid binding.

    See https://github.com/RDFLib/rdflib/issues/3246
    """
    ex = Namespace("http://example.com/")

    g = Graph()
    g.bind("ex", ex)

    g.add((ex.foo, ex.value, Literal(1)))
    g.add((ex.foo, ex.value, Literal(11)))

    g.add((ex.bar, ex.value, Literal(3)))

    g.update("""
    DELETE {
        ex:bar ex:value ?oldValue .
    }
    INSERT {
        ex:bar ex:value ?newValue .
    }
    WHERE {
        ex:foo ex:value ?instValue .
        OPTIONAL { ex:bar ex:value ?oldValue . }
        BIND(COALESCE(?oldValue, 0) + ?instValue AS ?newValue)
    }
    """)

    result = g.query("SELECT ?x WHERE { ex:bar ex:value ?x }")
    values = {b.get(Variable("x")) for b in result}  # type: ignore
    assert values == {Literal(4), Literal(14)}


def test_reevaluation_between_updates_insert() -> None:
    """
    during an update the values should be bound once and then deleted and inserted
    once per valid binding.

    See https://github.com/RDFLib/rdflib/issues/3246
    """
    ex = Namespace("http://example.com/")

    g = Graph()
    g.bind("ex", ex)

    g.add((ex.foo, ex.value, Literal(1)))
    g.add((ex.foo, ex.value, Literal(11)))

    g.add((ex.bar, ex.value, Literal(3)))

    g.update("""
    INSERT {
        ex:bar ex:value ?newValue .
    }
    WHERE {
        ex:foo ex:value ?instValue .
        OPTIONAL { ex:bar ex:value ?oldValue . }
        BIND(COALESCE(?oldValue, 0) + ?instValue AS ?newValue)
    }
    """)

    result = g.query("SELECT ?x WHERE { ex:bar ex:value ?x }")
    values = {b.get(Variable("x")) for b in result}  # type: ignore
    assert values == {Literal(3), Literal(4), Literal(14)}


def test_inserts_in_named_graph():
    trig_data = """
    @prefix ex: <http://example.org/> .
    @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

    # Named graph 1
    ex:graph1 {
      ex:person1 ex:name "Alice" ;
                 ex:age 30 .
    }

    # Named graph 2
    ex:graph2 {
      ex:person1 ex:worksFor ex:company1 .
      ex:company1 ex:industry "Technology" .
    }
    """
    ds = Dataset().parse(data=trig_data, format="trig")
    ds.update("""
    INSERT {
        GRAPH <urn:graph> {
            ?s ?p ?o
        }

        ?s ?p ?o
    }
    WHERE {
        GRAPH ?g {
            ?s ?p ?o
        }
    }
    """)

    expected_trig = """
    @prefix ex: <http://example.org/> .
    @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

    {
        ex:person1 ex:age 30 ;
            ex:name "Alice" ;
            ex:worksFor ex:company1 .

        ex:company1 ex:industry "Technology" .
    }

    <urn:graph> {
        ex:person1 ex:age 30 ;
            ex:name "Alice" ;
            ex:worksFor ex:company1 .

        ex:company1 ex:industry "Technology" .
    }

    ex:graph1 {
        ex:person1 ex:age 30 ;
            ex:name "Alice" .
    }

    ex:graph2 {
        ex:person1 ex:worksFor ex:company1 .

        ex:company1 ex:industry "Technology" .
    }
    """
    expected_ds = Dataset().parse(data=expected_trig, format="trig")

    # There should be exactly 4 graphs, including the default graph.
    # SPARQL Update inserts into the default graph should go into the default graph,
    # not to a new graph with a blank node label.
    # See https://github.com/RDFLib/rdflib/issues/3080
    expected_graph_names = [
        DATASET_DEFAULT_GRAPH_ID,
        URIRef("urn:graph"),
        URIRef("http://example.org/graph1"),
        URIRef("http://example.org/graph2"),
    ]
    assert set(expected_graph_names) == set(graph.identifier for graph in ds.graphs())

    for graph in ds.graphs():
        expected_graph = expected_ds.graph(graph.identifier)
        assert isomorphic(graph, expected_graph)


_DS_S, _DS_P = URIRef("urn:s"), URIRef("urn:p")
_DS_O, _DS_D = URIRef("urn:o"), URIRef("urn:d")
_DS_G, _DS_H = URIRef("urn:g"), URIRef("urn:h")
_DS_DEFAULT = DATASET_DEFAULT_GRAPH_ID


@pytest.mark.parametrize(
    ("update", "expected"),
    [
        ("CLEAR NAMED", {(_DS_D, _DS_DEFAULT)}),
        ("DROP NAMED", {(_DS_D, _DS_DEFAULT)}),
        ("CLEAR DEFAULT", {(_DS_O, _DS_G)}),
        ("CLEAR ALL", set()),
        ("COPY <urn:g> TO DEFAULT", {(_DS_O, _DS_G), (_DS_O, _DS_DEFAULT)}),
        (
            "COPY DEFAULT TO <urn:h>",
            {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G), (_DS_D, _DS_H)},
        ),
        (
            "ADD <urn:g> TO DEFAULT",
            {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G), (_DS_O, _DS_DEFAULT)},
        ),
        (
            "ADD DEFAULT TO <urn:h>",
            {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G), (_DS_D, _DS_H)},
        ),
        ("MOVE <urn:g> TO DEFAULT", {(_DS_O, _DS_DEFAULT)}),
        ("MOVE DEFAULT TO <urn:h>", {(_DS_O, _DS_G), (_DS_D, _DS_H)}),
        ("COPY DEFAULT TO DEFAULT", {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G)}),
        ("MOVE DEFAULT TO DEFAULT", {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G)}),
        (
            "MOVE <urn:x-rdflib:default> TO DEFAULT",
            {(_DS_D, _DS_DEFAULT), (_DS_O, _DS_G)},
        ),
        ("DROP DEFAULT", {(_DS_O, _DS_G)}),
        ("DROP ALL", set()),
    ],
)
def test_dataset_graph_management(update: str, expected: set) -> None:
    """DEFAULT in a graph management operation on a Dataset is its default
    graph, and NAMED leaves the default graph alone."""
    dataset = Dataset()
    dataset.graph(_DS_G).add((_DS_S, _DS_P, _DS_O))
    dataset.add((_DS_S, _DS_P, _DS_D))

    dataset.update(update)

    assert {(o, g) for _, _, o, g in dataset.quads()} == expected


@pytest.mark.parametrize("union", [True, False], ids=["union", "no-union"])
@pytest.mark.parametrize(
    ("update", "expected"),
    [
        ("DROP DEFAULT", {_DS_DEFAULT, _DS_G}),
        ("DROP ALL", {_DS_DEFAULT}),
        ("DROP NAMED", {_DS_DEFAULT}),
        ("DROP GRAPH <urn:g>", {_DS_DEFAULT}),
        ("DROP GRAPH <urn:x-rdflib:default>", {_DS_DEFAULT, _DS_G}),
        ("MOVE <urn:x-rdflib:default> TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
        ("COPY SILENT <urn:x> TO <urn:h>", {_DS_DEFAULT, _DS_G}),
        ("ADD <urn:x> TO <urn:h>", {_DS_DEFAULT, _DS_G}),
        ("MOVE SILENT <urn:x> TO <urn:h>", {_DS_DEFAULT, _DS_G}),
        ("MOVE DEFAULT TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
        ("MOVE <urn:g> TO DEFAULT", {_DS_DEFAULT}),
        ("MOVE <urn:g> TO <urn:h>", {_DS_DEFAULT, _DS_H}),
        ("COPY DEFAULT TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
        ("COPY <urn:g> TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
        ("ADD DEFAULT TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
        ("ADD <urn:g> TO <urn:h>", {_DS_DEFAULT, _DS_G, _DS_H}),
    ],
)
def test_dataset_graph_management_registration(
    monkeypatch: pytest.MonkeyPatch, union: bool, update: str, expected: set
) -> None:
    """DROP and MOVE keep the default graph of a Dataset, and COPY, MOVE and
    ADD create a missing target graph only when the source graph exists."""
    monkeypatch.setattr("rdflib.plugins.sparql.SPARQL_DEFAULT_GRAPH_UNION", union)
    dataset = Dataset()
    dataset.graph(_DS_G).add((_DS_S, _DS_P, _DS_O))
    dataset.add((_DS_S, _DS_P, _DS_D))

    dataset.update(update)

    assert {g.identifier for g in dataset.store.contexts()} == expected
    assert {g.identifier for g in dataset.graphs()} == expected


@pytest.mark.parametrize("operation", ["COPY", "MOVE", "COPY SILENT", "MOVE SILENT"])
@pytest.mark.parametrize("destination", ["DEFAULT", "<urn:g>"])
def test_dataset_graph_management_missing_source(
    operation: str, destination: str
) -> None:
    """SPARQL 1.1 Update §3.2.3–4 distinguishes a missing source from an empty one."""
    dataset = Dataset()
    dataset.add((_DS_S, _DS_P, _DS_D))
    dataset.graph(_DS_G).add((_DS_S, _DS_P, _DS_O))
    before = set(dataset.quads())

    dataset.update(f"{operation} <urn:x> TO {destination}")
    assert set(dataset.quads()) == before

    dataset.graph(URIRef("urn:x"))
    dataset.update(f"{operation} <urn:x> TO {destination}")
    target = _DS_DEFAULT if destination == "DEFAULT" else _DS_G
    assert set(dataset.quads()) == {quad for quad in before if quad[3] != target}


@pytest.fixture
def unregister_on_clear(monkeypatch: pytest.MonkeyPatch) -> None:
    # BerkeleyDB unregisters a context on wildcard removal.
    def remove(graph: Graph, triple: tuple) -> Graph:
        assert triple == (None, None, None)
        graph.store.remove_graph(graph)
        return graph

    monkeypatch.setattr(Graph, "remove", remove)


@pytest.mark.usefixtures("unregister_on_clear")
@pytest.mark.parametrize(
    "target", ["GRAPH <urn:g>", "DEFAULT", "NAMED", "ALL", "GRAPH <urn:missing>"]
)
def test_clear_preserves_dataset_graphs(target: str) -> None:
    dataset = Dataset()
    dataset.add((_DS_S, _DS_P, _DS_D))
    dataset.graph(_DS_G).add((_DS_S, _DS_P, _DS_O))
    dataset.graph(_DS_H).add((_DS_S, _DS_P, _DS_D))

    dataset.update(f"CLEAR {target}")

    assert {g.identifier for g in dataset.store.contexts()} == {
        _DS_DEFAULT,
        _DS_G,
        _DS_H,
    }
    if target == "GRAPH <urn:g>":
        dataset.update("COPY <urn:g> TO <urn:h>")
        assert not dataset.graph(_DS_H)


@pytest.mark.usefixtures("unregister_on_clear")
@pytest.mark.parametrize("operation", ["COPY", "MOVE"])
@pytest.mark.parametrize("populated", [False, True])
def test_empty_target_survives_store_clear(operation: str, populated: bool) -> None:
    dataset = Dataset()
    dataset.graph(_DS_G)
    dataset.add((_DS_S, _DS_P, _DS_D))
    if populated:
        dataset.graph(_DS_H).add((_DS_S, _DS_P, _DS_O))

    dataset.update(f"{operation} <urn:g> TO <urn:h>; COPY <urn:h> TO DEFAULT")

    assert dataset.get_graph(_DS_H) is not None
    assert not dataset.default_graph


@pytest.mark.parametrize("union", [True, False], ids=["union", "no-union"])
@pytest.mark.parametrize("operation", ["COPY", "ADD", "MOVE"])
@pytest.mark.parametrize("source", ["DEFAULT", "<urn:g>"])
def test_dataset_graph_management_empty_source(
    monkeypatch: pytest.MonkeyPatch, union: bool, operation: str, source: str
) -> None:
    """COPY, MOVE and ADD from an empty source create the target graph."""
    monkeypatch.setattr("rdflib.plugins.sparql.SPARQL_DEFAULT_GRAPH_UNION", union)
    dataset = Dataset()
    if source != "DEFAULT":
        dataset.graph(_DS_G)

    dataset.update(f"{operation} {source} TO <urn:h>")

    target = dataset.get_graph(_DS_H)
    assert target is not None
    assert len(target) == 0
    assert _DS_H in {g.identifier for g in dataset.store.contexts()}
    assert _DS_DEFAULT in {g.identifier for g in dataset.store.contexts()}


@pytest.mark.parametrize(
    "update",
    [
        "DELETE DATA { <urn:s> <urn:p> <urn:o> }",
        "DELETE WHERE { <urn:s> <urn:p> ?o }",
        "DELETE { <urn:s> <urn:p> ?o } WHERE { <urn:s> <urn:p> ?o }",
    ],
)
@pytest.mark.parametrize("default_union", [False, True])
@pytest.mark.parametrize("sparql_default_graph_union", [True, False])
def test_dataset_delete_from_default_graph(
    update: str,
    default_union: bool,
    sparql_default_graph_union: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A DELETE without GRAPH on a Dataset deletes from its default graph
    only, and leaves the same triple in a named graph.

    The ``DELETE ... WHERE`` and ``SPARQL_DEFAULT_GRAPH_UNION=False`` cases
    already passed before the fix and guard the other forms."""
    monkeypatch.setattr(
        "rdflib.plugins.sparql.SPARQL_DEFAULT_GRAPH_UNION", sparql_default_graph_union
    )
    dataset = Dataset(default_union=default_union)
    dataset.graph(_DS_G).add((_DS_S, _DS_P, _DS_O))
    dataset.add((_DS_S, _DS_P, _DS_O))

    dataset.update(update)

    assert {(o, g) for _, _, o, g in dataset.quads()} == {(_DS_O, _DS_G)}
