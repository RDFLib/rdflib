from __future__ import annotations

import logging
import tempfile
from collections.abc import Iterable
from pathlib import Path

import pytest

from rdflib import ConjunctiveGraph, Dataset, Namespace, URIRef
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, QuotedGraph, _TriplePatternType
from rdflib.plugins.stores.berkeleydb import has_bsddb
from rdflib.query import ResultRow
from rdflib.store import VALID_STORE
from rdflib.term import IdentifiedNode

logger = logging.getLogger(__name__)

pytestmark = pytest.mark.skipif(
    not has_bsddb, reason="skipping berkeleydb tests, modile not available"
)


@pytest.fixture
def get_graph() -> Iterable[tuple[str, ConjunctiveGraph]]:
    path = tempfile.NamedTemporaryFile().name
    g = ConjunctiveGraph("BerkeleyDB")
    rt = g.open(path, create=True)
    assert rt == VALID_STORE, "The underlying store is corrupt"
    assert len(g) == 0, (
        "There must be zero triples in the graph just after store (file) creation"
    )
    data = """
            PREFIX : <https://example.org/>

            :a :b :c .
            :d :e :f .
            :d :g :h .
            """
    g.parse(data=data, format="ttl")

    yield path, g

    g.close()
    g.destroy(path)


def test_write(get_graph: tuple[str, ConjunctiveGraph]):
    path, g = get_graph
    assert len(g) == 3, (
        "There must be three triples in the graph after the first data chunk parse"
    )
    data2 = """
            PREFIX : <https://example.org/>

            :d :i :j .
            """
    g.parse(data=data2, format="ttl")
    assert len(g) == 4, (
        "There must be four triples in the graph after the second data chunk parse"
    )
    data3 = """
            PREFIX : <https://example.org/>

            :d :i :j .
            """
    g.parse(data=data3, format="ttl")
    assert len(g) == 4, (
        "There must still be four triples in the graph after the third data chunk parse"
    )


def test_read(get_graph: tuple[str, ConjunctiveGraph]):
    path, g = get_graph
    sx = None
    for s in g.subjects(
        predicate=URIRef("https://example.org/e"),
        object=URIRef("https://example.org/f"),
    ):
        sx = s
    assert sx == URIRef("https://example.org/d")


def test_sparql_query(get_graph: tuple[str, ConjunctiveGraph]):
    path, g = get_graph
    q = """
        PREFIX : <https://example.org/>

        SELECT (COUNT(*) AS ?c)
        WHERE {
            :d ?p ?o .
        }"""

    c = 0
    for row in g.query(q):
        assert isinstance(row, ResultRow)
        c = int(row.c)
    assert c == 2, "SPARQL COUNT must return 2"


def test_sparql_insert(get_graph: tuple[str, ConjunctiveGraph]):
    path, g = get_graph
    q = """
        PREFIX : <https://example.org/>

        INSERT DATA {
            :x :y :z .
        }"""

    g.update(q)
    assert len(g) == 4, "After extra triple insert, length must be 4"


def test_multigraph(get_graph: tuple[str, ConjunctiveGraph]):
    path, g = get_graph

    if logger.isEnabledFor(logging.DEBUG):
        logging.debug(
            "graph before = \n%s",
            g.serialize(format="trig"),
        )

    q = """
        PREFIX : <https://example.org/>

        INSERT DATA {
            GRAPH :m {
                :x :y :z .
            }
            GRAPH :n {
                :x :y :z .
            }
        }"""

    g.update(q)

    if logger.isEnabledFor(logging.DEBUG):
        logging.debug(
            "graph after = \n%s",
            g.serialize(format="trig"),
        )

    q = """
        SELECT (COUNT(?g) AS ?c)
        WHERE {
            SELECT DISTINCT ?g
            WHERE {
                GRAPH ?g {
                    ?s ?p ?o
                }
            }
        }
        """
    c = 0
    for row in g.query(q):
        assert isinstance(row, ResultRow)
        c = int(row.c)
    assert c == 2, "SPARQL COUNT must return 2 (default, :m & :n)"


@pytest.mark.filterwarnings("error:setDaemon:DeprecationWarning")
def test_open_shut(get_graph: tuple[str, ConjunctiveGraph]):
    g: ConjunctiveGraph | None
    path, g = get_graph
    assert len(g) == 3, "Initially we must have 3 triples from setUp"
    g.close()
    g = None

    # reopen the graph
    g = ConjunctiveGraph("BerkeleyDB")
    g.open(path, create=False)
    assert len(g) == 3, (
        "After close and reopen, we should still have the 3 originally added triples"
    )


def test_contexts_triple_patterns(tmp_path: Path) -> None:
    ex = Namespace("urn:example:")
    data = """
    @prefix : <urn:example:> .

    :context-1 {
      :michel :likes :cheese .
      :tarek :likes :pizza .
    }

    :context-2 {
      :bob :hates :pizza .
    }

    {
      :a :b :c .
      :d :e :f ;
          :g :h .
      :michel :hates :tarek .
    }
    """
    ds = Dataset("BerkeleyDB")
    assert ds.open(str(tmp_path / "bdb_contexts"), create=True) == VALID_STORE
    try:
        ds.parse(data=data, format="trig")
        ctx1 = ex["context-1"]
        ctx2 = ex["context-2"]
        default_id = DATASET_DEFAULT_GRAPH_ID

        def ctx_ids(pattern=None) -> list[IdentifiedNode]:
            ids = [c.identifier for c in ds.store.contexts(pattern)]
            assert len(ids) == len(set(ids))
            return ids

        assert set(ctx_ids()) == {ctx1, ctx2, default_id}
        assert set(ctx_ids((None, None, None))) == {ctx1, ctx2, default_id}
        assert set(ctx_ids((ex.michel, None, None))) == {ctx1, default_id}
        assert ctx_ids((None, ex.likes, None)) == [ctx1]
        assert set(ctx_ids((None, ex.hates, None))) == {ctx2, default_id}
        assert ctx_ids((ex.bob, ex.hates, None)) == [ctx2]
        assert set(ctx_ids((None, None, ex.pizza))) == {ctx1, ctx2}
        assert ctx_ids((ex.tarek, None, ex.pizza)) == [ctx1]
        assert ctx_ids((None, ex.likes, ex.pizza)) == [ctx1]
        assert ctx_ids((ex.michel, ex.likes, ex.cheese)) == [ctx1]
        assert ctx_ids((ex.absent, None, None)) == []

        empty_id = ex["empty-graph"]
        ds.add_graph(empty_id)
        assert empty_id in set(ctx_ids())
        assert empty_id in set(ctx_ids((None, None, None)))
        assert empty_id not in set(ctx_ids((None, ex.likes, None)))

        quoted_ctx = QuotedGraph(ds.store, identifier=ex["quoted-graph"])
        ds.store.add((ex.q_subj, ex.q_pred, ex.q_obj), quoted_ctx, quoted=True)
        assert ex["quoted-graph"] in set(ctx_ids())
        assert ctx_ids((ex.q_subj, None, None)) == []
    finally:
        ds.close()


@pytest.mark.parametrize(
    "pattern",
    [
        (URIRef("urn:example:s"), URIRef("urn:example:p"), None),
        (None, None, None),
        None,
    ],
)
def test_contexts_after_clearing_yielded_graph(
    tmp_path: Path, pattern: _TriplePatternType | None
) -> None:
    ex = Namespace("urn:example:")
    ds = Dataset("BerkeleyDB")
    assert ds.open(str(tmp_path / "bdb_clear"), create=True) == VALID_STORE
    try:
        # Clearing g0 also removes the next key in the scan.
        for i, graph_id in enumerate((ex.g0, ex.g0, ex.g1, ex.g2, ex.g3)):
            ds.graph(graph_id).add((ex.s, ex.p, ex[f"o{i}"]))

        for graph in ds.store.contexts(pattern):
            graph.remove((None, None, None))

        assert len(ds) == 0
    finally:
        ds.close()
