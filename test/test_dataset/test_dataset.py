from __future__ import annotations

import os
import shutil
import tempfile
import warnings
from typing import Tuple

import pytest

from rdflib import BNode, Namespace, Node, URIRef, plugin
from rdflib.graph import (
    DATASET_DEFAULT_GRAPH_ID,
    ConjunctiveGraph,
    Dataset,
    Graph,
    QuotedGraph,
    ReadOnlyGraphAggregate,
)
from rdflib.store import Store
from test.data import CHEESE, CONTEXT1, CONTEXT2, LIKES, PIZZA, TAREK

# Will also run SPARQLUpdateStore tests against local SPARQL1.1 endpoint if
# available. This assumes SPARQL1.1 query/update endpoints running locally at
# http://localhost:3030/db/
#
# Testing SPARQLUpdateStore Dataset behavior needs a different endpoint behavior
# than our ConjunctiveGraph tests in test_sparqlupdatestore.py!
#
# For the tests here to run, you can for example start fuseki with:
# ./fuseki-server --mem --update /db

# THIS WILL DELETE ALL DATA IN THE /db dataset

HOST = "http://localhost:3030"
DB = "/db/"

pluginstores = []

for s in plugin.plugins(None, Store):
    if s.name in ("Memory", "Auditable", "Concurrent", "SPARQLStore"):
        continue  # these are tested by default

    if not s.getClass().graph_aware:
        continue

    if s.name == "SPARQLUpdateStore":
        from urllib.request import urlopen

        try:
            assert len(urlopen(HOST).read()) > 0
        except Exception:
            continue

    pluginstores.append(s.name)


@pytest.fixture(
    scope="function",
    params=pluginstores,
)
def get_dataset(request):
    store = request.param

    try:
        dataset = Dataset(store=store)  # noqa: F841
    except ImportError:
        pytest.skip("Dependencies for store '%s' not available!" % store)

    d = Dataset(store=store)

    if not d.store.graph_aware:
        return

    if store in ["SQLiteLSM", "LevelDB"]:
        path = os.path.join(tempfile.gettempdir(), f"test_{store.lower()}")
        try:
            shutil.rmtree(path)
        except Exception:
            pass
    elif store == "SPARQLUpdateStore":
        root = HOST + DB
        path = root + "sparql", root + "update"
    else:
        path = tempfile.mkdtemp()

    d.open(path, create=True if store != "SPARQLUpdateStore" else False)

    if store == "SPARQLUpdateStore":
        try:
            d.graph()
            d.add(
                (
                    URIRef("http://example.com/s"),
                    URIRef("http://example.com/p"),
                    URIRef("http://example.com/o"),
                )
            )
            d.store.update("CLEAR ALL")
        except Exception as e:
            if "SPARQLStore does not support BNodes! " in str(e):
                pass
            else:
                raise Exception(e)

    yield store, d

    if store == "SPARQLUpdateStore":
        try:
            d.update("CLEAR ALL")
        except Exception as e:
            if "SPARQLStore does not support BNodes! " in str(e):
                pass
            else:
                raise Exception(e)
        d.close()
    else:
        d.close()
        d.destroy(path)
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            try:
                os.remove(path)
            except Exception:
                pass


@pytest.mark.parametrize("store", ["Memory", "SPARQLStore"])
def test_repr_without_store_access(store: str) -> None:
    dataset = Dataset(store=store)
    assert "Dataset" in repr(dataset)


def test_graph_aware(get_dataset):
    store, dataset = get_dataset

    if not dataset.store.graph_aware:
        return

    g1 = dataset.graph(CONTEXT1)

    # Some SPARQL endpoint backends (e.g. TDB) do not consider
    # empty named graphs
    if store != "SPARQLUpdateStore":
        # added graph exists
        assert set(x.identifier for x in dataset.graphs()) == set(
            [CONTEXT1, DATASET_DEFAULT_GRAPH_ID]
        )

    # added graph is empty
    assert len(g1) == 0

    g1.add((TAREK, LIKES, PIZZA))

    # added graph still exists
    assert set(x.identifier for x in dataset.graphs()) == set(
        [CONTEXT1, DATASET_DEFAULT_GRAPH_ID]
    )

    # added graph contains one triple
    assert len(g1) == 1

    g1.remove((TAREK, LIKES, PIZZA))

    # added graph is empty
    assert len(g1) == 0

    # Some SPARQL endpoint backends (e.g. TDB) do not consider
    # empty named graphs
    if store != "SPARQLUpdateStore":
        # graph still exists, although empty
        assert set(x.identifier for x in dataset.graphs()) == set(
            [CONTEXT1, DATASET_DEFAULT_GRAPH_ID]
        )

    dataset.remove_graph(CONTEXT1)

    # graph is gone
    assert set(x.identifier for x in dataset.graphs()) == set(
        [DATASET_DEFAULT_GRAPH_ID]
    )


def test_default_graph(get_dataset):
    # Something the default graph is read-only (e.g. TDB in union mode)

    store, dataset = get_dataset

    if store == "SPARQLUpdateStore":
        print(
            "Please make sure updating the default graph "
            "is supported by your SPARQL endpoint"
        )

    dataset.add((TAREK, LIKES, PIZZA))
    assert len(dataset) == 1
    # only default exists
    assert list(dataset.graphs()) == [dataset.default_graph]

    # removing default graph removes triples but not actual graph
    dataset.remove_graph(DATASET_DEFAULT_GRAPH_ID)

    assert len(dataset) == 0

    # default still exists
    assert set(dataset.graphs()) == set([dataset.default_graph])


def test_len_counts_quads() -> None:
    dataset = Dataset()
    dataset.graph(URIRef("https://example.com/g1")).add((TAREK, LIKES, PIZZA))
    dataset.graph(URIRef("https://example.com/g2")).add((TAREK, LIKES, PIZZA))

    assert len(dataset) == 2


def test_len_excludes_quoted_formulas() -> None:
    dataset = Dataset().parse(
        data="@prefix : <urn:test:> . { :a :b :c } => { :d :e :f } .",
        format="n3",
    )

    assert len(dataset) == 1
    assert sum(1 for _ in dataset.quads()) == 1


@pytest.mark.parametrize("quoted_first", [True, False])
@pytest.mark.parametrize(
    "identifier",
    [URIRef("urn:shared"), DATASET_DEFAULT_GRAPH_ID],
    ids=["named", "default"],
)
def test_len_counts_asserted_memberships(
    identifier: URIRef, quoted_first: bool
) -> None:
    dataset = Dataset()
    additions = [
        (
            QuotedGraph(dataset.store, identifier),
            (URIRef("urn:quoted"), LIKES, PIZZA),
        ),
        (
            Graph(dataset.store, identifier),
            (URIRef("urn:asserted"), LIKES, PIZZA),
        ),
    ]
    for graph, triple in additions if quoted_first else reversed(additions):
        graph.add(triple)

    assert len(dataset) == 1
    assert bool(dataset) is True
    assert sum(1 for _ in dataset.quads()) == 1


@pytest.mark.parametrize("context_kind", ["self", "shared-store", "separate-store"])
def test_dataset_as_quad_graph_raises(context_kind: str) -> None:
    dataset = Dataset()
    if context_kind == "self":
        context = dataset
    elif context_kind == "shared-store":
        context = Dataset(store=dataset.store)
    else:
        context = Dataset()

    with pytest.raises(ValueError, match="A Dataset has no name"):
        dataset.add((TAREK, LIKES, PIZZA, context))
    with pytest.raises(ValueError, match="A Dataset has no name"):
        dataset.addN([(TAREK, LIKES, PIZZA, context)])
    with pytest.raises(ValueError, match="A Dataset has no name"):
        dataset.remove((TAREK, LIKES, PIZZA, context))
    assert len(dataset) == 0


@pytest.mark.parametrize(
    "operation",
    [
        pytest.param(lambda d, x: (TAREK, LIKES, PIZZA, x) in d, id="in"),
        pytest.param(lambda d, x: list(d.quads((None, None, None, x))), id="quads"),
        pytest.param(
            lambda d, x: list(d.triples((None, None, None), context=x)), id="triples"
        ),
        pytest.param(
            lambda d, x: list(d.triples_choices(([TAREK], LIKES, None), context=x)),
            id="triples_choices",
        ),
        pytest.param(lambda d, x: d.graph(x), id="graph"),
        pytest.param(lambda d, x: d.add_graph(x), id="add_graph"),
        pytest.param(lambda d, x: d.remove_graph(x), id="remove_graph"),
        pytest.param(lambda d, x: d.get_context(x), id="get_context"),
        pytest.param(lambda d, x: d.remove_context(x), id="remove_context"),
        pytest.param(
            lambda d, x: Graph().addN([(TAREK, LIKES, PIZZA, x)]), id="Graph.addN"
        ),
    ],
)
@pytest.mark.parametrize("other", [False, True], ids=["self", "other"])
def test_dataset_as_lookup_graph_raises(operation, other: bool) -> None:
    dataset = Dataset()
    dataset.add((TAREK, LIKES, PIZZA))
    dataset.graph(CONTEXT1).add((TAREK, LIKES, CHEESE))
    graphs = {g.identifier for g in dataset.graphs()}
    target = Dataset() if other else dataset

    with pytest.raises(ValueError, match="A Dataset has no name"):
        operation(dataset, target)

    assert {g.identifier for g in dataset.graphs()} == graphs
    assert len(dataset) == 2


def test_conjunctive_graph_rejects_dataset_graph() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        cg = ConjunctiveGraph()
    dataset = Dataset()

    with pytest.raises(ValueError, match="A Dataset has no name"):
        cg.add((TAREK, LIKES, PIZZA, dataset))
    with pytest.raises(ValueError, match="A Dataset has no name"):
        cg.addN([(TAREK, LIKES, PIZZA, dataset)])
    assert len(cg) == 0


def test_graph_aggregate_rejects_dataset_graph() -> None:
    graph = Graph()
    graph.add((TAREK, LIKES, PIZZA))
    aggregate = ReadOnlyGraphAggregate([graph])

    with pytest.raises(ValueError, match="A Dataset has no name"):
        (TAREK, LIKES, PIZZA, Dataset()) in aggregate
    with pytest.raises(ValueError, match="A Dataset has no name"):
        list(aggregate.quads((None, None, None, Dataset())))
    assert (TAREK, LIKES, PIZZA, graph) in aggregate


def test_identifier_removed() -> None:
    dataset = Dataset()
    with pytest.raises(
        AttributeError, match="Dataset.identifier was removed .* has no name"
    ):
        dataset.identifier
    assert not hasattr(dataset, "identifier")


def test_dataset_still_hashes_and_compares() -> None:
    dataset = Dataset()
    other = Dataset(store=dataset.store)
    assert dataset == dataset
    assert dataset != other
    assert dataset != Graph()
    assert Graph() != dataset
    assert len({dataset, other}) == 2


def test_dataset_default_context_public_access_warns() -> None:
    dataset = Dataset()

    with pytest.warns(
        DeprecationWarning,
        match="Dataset.default_context is deprecated, use Dataset.default_graph instead.",
    ):
        assert dataset.default_context is dataset.default_graph


def test_dataset_internal_default_graph_operations_do_not_warn() -> None:
    dataset = Dataset()
    triple: Tuple[Node, Node, Node] = (
        URIRef("urn:s"),
        URIRef("urn:p"),
        URIRef("urn:o"),
    )

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "error",
            message="Dataset.default_context is deprecated, use Dataset.default_graph instead.",
            category=DeprecationWarning,
        )

        dataset.add(triple)
        assert list(dataset.triples((None, None, None))) == [triple]
        assert list(dataset.quads((None, None, None, None))) == [
            (*triple, DATASET_DEFAULT_GRAPH_ID)
        ]
        assert list(dataset.triples_choices(([triple[0]], triple[1], triple[2]))) == [
            triple
        ]
        assert bool(dataset.query("ASK WHERE { <urn:s> <urn:p> <urn:o> }"))


def test_dataset_parse_default_graph_does_not_warn() -> None:
    dataset = Dataset()
    triple: Tuple[Node, Node, Node] = (
        URIRef("urn:s"),
        URIRef("urn:p"),
        URIRef("urn:o"),
    )

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "error",
            message=(
                r"^Dataset\.default_context is deprecated, "
                r"use Dataset\.default_graph instead\.$"
            ),
            category=DeprecationWarning,
        )

        dataset.parse(data="<urn:s> <urn:p> <urn:o> .", format="turtle")

    assert triple in dataset.default_graph


def test_dataset_update_default_graph_does_not_warn() -> None:
    dataset = Dataset()
    triple: Tuple[Node, Node, Node] = (
        URIRef("urn:s"),
        URIRef("urn:p"),
        URIRef("urn:o"),
    )
    dataset.default_graph.add(triple)

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "error",
            message=(
                r"^Dataset\.default_context is deprecated, "
                r"use Dataset\.default_graph instead\.$"
            ),
            category=DeprecationWarning,
        )

        dataset.update("DELETE DATA { <urn:s> <urn:p> <urn:o> }")

    assert triple not in dataset.default_graph


def test_not_union(get_dataset):
    store, dataset = get_dataset
    # Union depends on the SPARQL endpoint configuration
    if store == "SPARQLUpdateStore":
        print(
            "Please make sure your SPARQL endpoint has not configured "
            "its default graph as the union of the named graphs"
        )

    g1 = dataset.graph(CONTEXT1)
    g1.add((TAREK, LIKES, PIZZA))

    assert list(dataset.objects(TAREK, None)) == []
    assert list(g1.objects(TAREK, None)) == [PIZZA]


def test_iter(get_dataset):
    store, d = get_dataset
    """PR 1382: adds __iter__ to Dataset"""
    if store == "SPARQLUpdateStore":
        pytest.skip("SPARQLUpdateStore does not expose contexts through triples()")

    uri_a = URIRef("https://example.com/a")
    uri_b = URIRef("https://example.com/b")
    uri_c = URIRef("https://example.com/c")
    uri_d = URIRef("https://example.com/d")

    d.graph(URIRef("https://example.com/g1"))
    d.add((uri_a, uri_b, uri_c, URIRef("https://example.com/g1")))

    d.add(
        (uri_a, uri_b, uri_c, URIRef("https://example.com/g1"))
    )  # pointless addition: duplicates above

    d.graph(URIRef("https://example.com/g2"))
    d.add((uri_a, uri_b, uri_c, URIRef("https://example.com/g2")))
    d.add((uri_a, uri_b, uri_d, URIRef("https://example.com/g1")))

    # traditional iterator
    i_trad = 0
    for t in d.quads((None, None, None)):
        i_trad += 1

    # new Dataset.__iter__ iterator
    i_new = 0
    for t in d:
        i_new += 1

    assert i_new == i_trad  # both should be 3
    assert len(d) == i_new


@pytest.mark.parametrize(
    "graph_name, expected_quads",
    [
        (
            CONTEXT1,
            {
                (TAREK, LIKES, PIZZA, CONTEXT1),
                (TAREK, LIKES, CHEESE, CONTEXT1),
            },
        ),
        (
            CONTEXT2,
            {
                (TAREK, LIKES, PIZZA, CONTEXT2),
            },
        ),
        (
            DATASET_DEFAULT_GRAPH_ID,
            {
                (TAREK, LIKES, CHEESE, DATASET_DEFAULT_GRAPH_ID),
            },
        ),
    ],
)
def test_quads_restricted_to_requested_graph(get_dataset, graph_name, expected_quads):
    """A quad shared by several graphs must only be reported for the graph asked for."""
    store, d = get_dataset

    d.add((TAREK, LIKES, PIZZA, CONTEXT1))
    d.add((TAREK, LIKES, CHEESE, CONTEXT1))
    d.add((TAREK, LIKES, PIZZA, CONTEXT2))
    d.add((TAREK, LIKES, CHEESE))

    quads = set(d.quads((None, None, None, graph_name)))

    assert quads == expected_quads


def test_graph_without_identifier() -> None:
    """
    Graphs with no identifier assigned are identified by Skolem IRIs without
    binding a `genid` prefix in the dataset's namespace manager.
    """

    d = Dataset()

    nman = d.namespace_manager

    genid_prefix = URIRef("https://rdflib.github.io/.well-known/genid/rdflib/")

    namespaces = dict(nman.namespaces())
    assert "genid" not in namespaces

    ex = Namespace("http://example.com/")
    g1: Graph = d.graph()
    g1.add((ex.subject, ex.predicate, ex.object))

    assert dict(nman.namespaces()) == namespaces

    assert f"{g1.identifier}".startswith(genid_prefix)

    # now add a preexisting graph with no identifier
    # i.e. not one created within this Dataset object
    g2 = Graph()
    g2.add((ex.subject, ex.predicate, ex.object))
    d.add_graph(g2)

    iris = 0
    bns = 0
    others = 0
    for g in d.graphs():
        if type(g.identifier) is URIRef:
            iris += 1
        elif type(g.identifier) is BNode:
            bns += 1
        else:
            others += 1
    assert iris == 2
    assert bns == 1
    assert others == 0

    custom_genid = URIRef("http://example.com/genid/")
    d.bind("genid", custom_genid)
    namespaces_with_custom_genid = dict(nman.namespaces())
    assert namespaces_with_custom_genid["genid"] == custom_genid

    d.graph()
    assert dict(nman.namespaces()) == namespaces_with_custom_genid


def test_not_deprecated():
    """
    Ensure Dataset does not trigger the deprecation warning
    from the ConjunctiveGraph superclass.
    """

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Dataset()


def test_dataset_compares_with_graph() -> None:
    """Comparing, ordering and hashing a Dataset together with graphs doesn't
    raise. Graph ordering across identifier types isn't consistent, as on main."""
    dataset = Dataset()
    graph = Graph(identifier=URIRef("urn:g"))

    assert (dataset == graph) is False
    assert (graph == dataset) is False
    for left, right in ((dataset, graph), (graph, dataset)):
        assert isinstance(left < right, bool)
        assert isinstance(left > right, bool)
        assert isinstance(left <= right, bool)
        assert isinstance(left >= right, bool)
    assert sorted([graph, dataset, dataset.default_graph]) is not None
    assert len({dataset, graph, dataset.default_graph}) == 3
    assert {dataset: 1, graph: 2}[dataset] == 1
    assert dataset.n3().startswith("[_:")
