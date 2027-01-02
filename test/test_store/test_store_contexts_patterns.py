from __future__ import annotations

import bisect
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

import rdflib.plugins.stores.berkeleydb as bdb_mod
from rdflib import ConjunctiveGraph, Dataset, Graph, Namespace, URIRef
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID, QuotedGraph
from rdflib.plugins.stores.auditable import AuditableStore
from rdflib.plugins.stores.berkeleydb import BerkeleyDB
from rdflib.plugins.stores.memory import Memory
from rdflib.plugins.stores.regexmatching import REGEXMatching
from rdflib.store import VALID_STORE, Store
from rdflib.term import IdentifiedNode

EX = Namespace("urn:example:")

ISSUE_3438_TRIG = """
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


class _FakeDBNotFoundError(Exception):
    pass


class _FakeCursor:
    def __init__(self, db_obj: _FakeDB) -> None:
        self._db = db_obj
        self._keys: list[Any] = sorted(db_obj.data.keys())
        self._index: int = -1
        self.closed = False

    def first(self) -> tuple[Any, Any] | None:
        if not self._keys:
            return None
        self._index = 0
        key = self._keys[0]
        return (key, self._db.data[key])

    def set_range(self, key: Any) -> tuple[Any, Any]:
        idx = bisect.bisect_left(self._keys, key)
        if idx >= len(self._keys):
            raise _FakeDBNotFoundError()
        self._index = idx
        found = self._keys[idx]
        return (found, self._db.data[found])

    def next(self) -> tuple[Any, Any] | None:
        self._index += 1
        if self._index < len(self._keys):
            key = self._keys[self._index]
            return (key, self._db.data[key])
        return None

    def close(self) -> None:
        self.closed = True


class _FakeDB:
    def __init__(self, env: _FakeDBEnv | None = None) -> None:
        self.env = env
        self.dbtype: int | None = None
        self.data: dict[Any, Any] = {}
        self._next_recno = 1
        self.closed = False
        self.put_count = 0
        self.append_count = 0
        self.delete_count = 0

    def set_flags(self, flags: int) -> None:
        pass

    def open(
        self,
        filename: str,
        dbname: str | None = None,
        dbtype: int = 0,
        flags: int = 0,
        mode: int = 0,
    ) -> None:
        self.dbtype = dbtype

    def get(self, key: Any, default: Any = None, txn: Any = None) -> Any:
        return self.data.get(key, default)

    def put(self, key: Any, value: Any, txn: Any = None) -> None:
        self.put_count += 1
        self.data[key] = value

    def __setitem__(self, key: Any, value: Any) -> None:
        self.put_count += 1
        self.data[key] = value

    def delete(self, key: Any, txn: Any = None) -> None:
        if key not in self.data:
            raise _FakeDBNotFoundError()
        self.delete_count += 1
        del self.data[key]

    def append(self, value: Any, txn: Any = None) -> int:
        self.append_count += 1
        recno = self._next_recno
        self._next_recno += 1
        self.data[recno] = value
        return recno

    def cursor(self, txn: Any = None) -> _FakeCursor:
        return _FakeCursor(self)

    def sync(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _FakeDBEnv:
    def set_cachesize(self, gbytes: int, bytes_: int) -> None:
        pass

    def set_flags(self, flags: int, onoff: int) -> None:
        pass

    def open(self, homedir: str, flags: int) -> None:
        pass

    def close(self) -> None:
        pass


class _FakeDBModule:
    DB_CDB_ALLDB = 1
    DB_INIT_MPOOL = 2
    DB_INIT_CDB = 4
    DB_THREAD = 8
    DB_CREATE = 16
    DB_AUTO_COMMIT = 32
    DB_BTREE = 1
    DB_HASH = 2
    DB_RECNO = 3
    DBNotFoundError = _FakeDBNotFoundError
    DBEnv = _FakeDBEnv
    DB = _FakeDB


@pytest.fixture
def fake_berkeleydb_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[BerkeleyDB, None, None]:
    monkeypatch.setattr(bdb_mod, "db", _FakeDBModule, raising=False)
    monkeypatch.setattr(bdb_mod, "has_bsddb", True, raising=False)
    monkeypatch.setattr(
        bdb_mod, "ENVSETFLAGS", _FakeDBModule.DB_CDB_ALLDB, raising=False
    )
    monkeypatch.setattr(
        bdb_mod,
        "ENVFLAGS",
        _FakeDBModule.DB_INIT_MPOOL
        | _FakeDBModule.DB_INIT_CDB
        | _FakeDBModule.DB_THREAD,
        raising=False,
    )
    monkeypatch.setattr(bdb_mod, "CACHESIZE", 1024 * 1024, raising=False)
    monkeypatch.setattr(bdb_mod, "DBOPENFLAGS", _FakeDBModule.DB_THREAD, raising=False)

    store = BerkeleyDB()
    assert store.open(str(tmp_path / "bdb"), create=True) == VALID_STORE
    try:
        yield store
    finally:
        store.close()


def _context_ids(contexts: Any) -> list[IdentifiedNode]:
    ids: list[IdentifiedNode] = [
        ctx.identifier if isinstance(ctx, Graph) else ctx for ctx in contexts
    ]
    assert len(ids) == len(set(ids)), f"Duplicate contexts yielded: {ids!r}"
    return ids


def _assert_all_eight_masks(store: Store, default_id: IdentifiedNode) -> None:
    ctx1 = EX["context-1"]
    ctx2 = EX["context-2"]

    # Mask 0: None and (None, None, None) -> all contexts
    assert set(_context_ids(store.contexts())) == {ctx1, ctx2, default_id}
    assert set(_context_ids(store.contexts((None, None, None)))) == {
        ctx1,
        ctx2,
        default_id,
    }

    # Mask 1: (s, None, None)
    assert set(_context_ids(store.contexts((EX.michel, None, None)))) == {
        ctx1,
        default_id,
    }
    # Multiple matching triples in the same context (:d :e :f and :d :g :h) yield once
    assert _context_ids(store.contexts((EX.d, None, None))) == [default_id]

    # Mask 2: (None, p, None) — issue #3438 exact assertions + deduplication
    assert _context_ids(store.contexts((None, EX.likes, None))) == [ctx1]
    assert set(_context_ids(store.contexts((None, EX.hates, None)))) == {
        ctx2,
        default_id,
    }

    # Mask 3: (s, p, None)
    assert _context_ids(store.contexts((EX.bob, EX.hates, None))) == [ctx2]
    assert _context_ids(store.contexts((EX.michel, EX.likes, None))) == [ctx1]
    assert _context_ids(store.contexts((EX.michel, EX.hates, None))) == [default_id]

    # Mask 4: (None, None, o)
    assert set(_context_ids(store.contexts((None, None, EX.pizza)))) == {ctx1, ctx2}
    assert _context_ids(store.contexts((None, None, EX.cheese))) == [ctx1]

    # Mask 5: (s, None, o)
    assert _context_ids(store.contexts((EX.tarek, None, EX.pizza))) == [ctx1]
    assert _context_ids(store.contexts((EX.bob, None, EX.pizza))) == [ctx2]

    # Mask 6: (None, p, o)
    assert _context_ids(store.contexts((None, EX.likes, EX.pizza))) == [ctx1]
    assert _context_ids(store.contexts((None, EX.hates, EX.pizza))) == [ctx2]

    # Mask 7: (s, p, o)
    assert _context_ids(store.contexts((EX.michel, EX.likes, EX.cheese))) == [ctx1]
    assert _context_ids(store.contexts((EX.michel, EX.hates, EX.tarek))) == [default_id]

    # Nonexistent terms & non-matching combinations of existing terms
    absent = EX.absent
    for pattern in [
        (absent, None, None),
        (None, absent, None),
        (None, None, absent),
        (absent, absent, absent),
        (EX.michel, EX.hates, EX.cheese),
        (EX.bob, EX.likes, None),
        (EX.bob, None, EX.cheese),
        (None, EX.hates, EX.cheese),
    ]:
        assert _context_ids(store.contexts(pattern)) == [], (
            f"Expected no contexts for {pattern!r}"
        )


def test_memory_dataset_contexts_and_graphs_patterns() -> None:
    ds = Dataset(store=Memory())
    ds.parse(data=ISSUE_3438_TRIG, format="trig")

    _assert_all_eight_masks(ds.store, DATASET_DEFAULT_GRAPH_ID)
    # Dataset.graphs() always includes the default graph even when pattern matches only named graphs
    assert set(_context_ids(ds.graphs((None, EX.likes, None)))) == {
        EX["context-1"],
        DATASET_DEFAULT_GRAPH_ID,
    }
    assert set(_context_ids(ds.graphs((None, EX.hates, None)))) == {
        EX["context-2"],
        DATASET_DEFAULT_GRAPH_ID,
    }


@pytest.mark.parametrize(
    "store_factory",
    [
        pytest.param(Memory, id="Memory"),
        pytest.param(lambda: AuditableStore(Memory()), id="AuditableStore"),
        pytest.param(lambda: REGEXMatching(Memory()), id="REGEXMatching"),
    ],
)
def test_store_contexts_triple_patterns_conjunctive_and_wrappers(
    store_factory: Any,
) -> None:
    store: Store = store_factory()
    cg = ConjunctiveGraph(store=store)
    cg.parse(data=ISSUE_3438_TRIG, format="trig")
    default_id = cg.default_context.identifier

    _assert_all_eight_masks(cg.store, default_id)

    # ConjunctiveGraph.contexts() and ConjunctiveGraph.graphs() delegate properly
    assert _context_ids(cg.contexts((None, EX.likes, None))) == [EX["context-1"]]
    assert set(_context_ids(cg.graphs((None, EX.hates, None)))) == {
        EX["context-2"],
        default_id,
    }
    assert _context_ids(cg.contexts((EX.bob, EX.hates, None))) == [EX["context-2"]]


def test_memory_contexts_empty_graph_and_quoted_semantics() -> None:
    store = Memory()
    ds = Dataset(store=store)
    ds.parse(data=ISSUE_3438_TRIG, format="trig")

    # Empty graph registered via add_graph
    empty_id = EX["empty-graph"]
    ds.add_graph(empty_id)

    all_ctx = set(_context_ids(store.contexts()))
    assert empty_id in all_ctx
    assert set(_context_ids(store.contexts((None, None, None)))) == all_ctx
    assert empty_id not in set(_context_ids(store.contexts((None, EX.likes, None))))

    # Quoted context: visible on None/(None, None, None), excluded from pattern matches
    quoted_ctx = QuotedGraph(store, identifier=EX["quoted-graph"])
    store.add((EX.michel, EX.likes, EX.cheese), quoted_ctx, quoted=True)
    store.add((EX.q_subj, EX.q_pred, EX.q_obj), quoted_ctx, quoted=True)

    assert EX["quoted-graph"] in set(_context_ids(store.contexts()))
    assert EX["quoted-graph"] in set(_context_ids(store.contexts((None, None, None))))
    assert _context_ids(store.contexts((EX.michel, EX.likes, EX.cheese))) == [
        EX["context-1"]
    ]
    assert _context_ids(store.contexts((None, EX.likes, None))) == [EX["context-1"]]
    assert _context_ids(store.contexts((EX.q_subj, None, None))) == []
    assert _context_ids(store.contexts((None, EX.q_pred, None))) == []
    assert _context_ids(store.contexts((None, None, EX.q_obj))) == []

    # Shared triple in multiple overlapping contexts still yields each context once
    ds.graph(EX["context-2"]).add((EX.michel, EX.likes, EX.cheese))
    ds.graph(EX["context-2"]).add((EX.tarek, EX.likes, EX.pizza))
    assert set(_context_ids(store.contexts((None, EX.likes, None)))) == {
        EX["context-1"],
        EX["context-2"],
    }


def _db_write_state(db_obj: _FakeDB) -> tuple[int, int, int, int]:
    return (
        len(db_obj.data),
        db_obj.put_count,
        db_obj.append_count,
        db_obj.delete_count,
    )


def test_berkeleydb_contexts_patterns_and_readonly_k2i(
    fake_berkeleydb_store: BerkeleyDB,
) -> None:
    store = fake_berkeleydb_store
    ds = Dataset(store=store)
    ds.parse(data=ISSUE_3438_TRIG, format="trig")

    k2i: _FakeDB = store._BerkeleyDB__k2i  # type: ignore[attr-defined]
    i2k: _FakeDB = store._BerkeleyDB__i2k  # type: ignore[attr-defined]

    # Record dictionary sizes and write counters before any read-only contexts() calls
    k2i_before = _db_write_state(k2i)
    i2k_before = _db_write_state(i2k)
    assert len(k2i.data) == len(i2k.data)
    # Issue #3438 dataset has >10 terms, exercising multi-digit term ID boundaries (e.g. "1" vs "10")
    assert len(k2i.data) >= 10

    _assert_all_eight_masks(ds.store, DATASET_DEFAULT_GRAPH_ID)

    # Read-only contexts() queries must NEVER invoke put/append/delete on k2i or i2k
    assert _db_write_state(k2i) == k2i_before
    assert _db_write_state(i2k) == i2k_before

    # Empty graph via add_graph
    empty_id = EX["empty-graph"]
    ds.add_graph(empty_id)
    k2i_after_empty = _db_write_state(k2i)
    i2k_after_empty = _db_write_state(i2k)

    assert empty_id in set(_context_ids(store.contexts()))
    assert empty_id in set(_context_ids(store.contexts((None, None, None))))
    assert empty_id not in set(_context_ids(store.contexts((None, EX.likes, None))))
    assert _db_write_state(k2i) == k2i_after_empty
    assert _db_write_state(i2k) == i2k_after_empty

    # Quoted context semantics
    quoted_ctx = QuotedGraph(store, identifier=EX["quoted-graph"])
    store.add((EX.michel, EX.likes, EX.cheese), quoted_ctx, quoted=True)
    store.add((EX.q_subj, EX.q_pred, EX.q_obj), quoted_ctx, quoted=True)
    k2i_after_quoted = _db_write_state(k2i)
    i2k_after_quoted = _db_write_state(i2k)

    assert EX["quoted-graph"] in set(_context_ids(store.contexts()))
    assert EX["quoted-graph"] in set(_context_ids(store.contexts((None, None, None))))
    assert _context_ids(store.contexts((EX.michel, EX.likes, EX.cheese))) == [
        EX["context-1"]
    ]
    assert _context_ids(store.contexts((None, EX.likes, None))) == [EX["context-1"]]
    assert _context_ids(store.contexts((EX.q_subj, None, None))) == []
    assert _context_ids(store.contexts((None, EX.q_pred, None))) == []
    assert _context_ids(store.contexts((None, None, EX.q_obj))) == []
    assert _db_write_state(k2i) == k2i_after_quoted
    assert _db_write_state(i2k) == i2k_after_quoted

    # Overlapping contexts across multiple matching triples yield each context once
    ds.graph(EX["context-2"]).add((EX.michel, EX.likes, EX.cheese))
    ds.graph(EX["context-2"]).add((EX.tarek, EX.likes, EX.pizza))
    assert set(_context_ids(store.contexts((None, EX.likes, None)))) == {
        EX["context-1"],
        EX["context-2"],
    }

    # Explicit absent-term queries still perform zero writes to k2i/i2k
    k2i_final = _db_write_state(k2i)
    i2k_final = _db_write_state(i2k)
    assert list(store.contexts((None, None, None))) != []
    assert list(store.contexts((URIRef("urn:absent"), None, None))) == []
    assert list(store.contexts((None, URIRef("urn:absent"), None))) == []
    assert list(store.contexts((None, None, URIRef("urn:absent")))) == []
    assert (
        list(
            store.contexts(
                (URIRef("urn:absent1"), URIRef("urn:absent2"), URIRef("urn:absent3"))
            )
        )
        == []
    )
    assert _db_write_state(k2i) == k2i_final
    assert _db_write_state(i2k) == i2k_final


def test_berkeleydb_contexts_on_empty_store_no_writes(
    fake_berkeleydb_store: BerkeleyDB,
) -> None:
    store = fake_berkeleydb_store
    k2i: _FakeDB = store._BerkeleyDB__k2i  # type: ignore[attr-defined]
    i2k: _FakeDB = store._BerkeleyDB__i2k  # type: ignore[attr-defined]

    assert list(store.contexts()) == []
    assert list(store.contexts((None, None, None))) == []
    assert list(store.contexts((EX.absent, None, None))) == []
    assert list(store.contexts((EX.a, EX.b, EX.c))) == []
    assert _db_write_state(k2i) == (0, 0, 0, 0)
    assert _db_write_state(i2k) == (0, 0, 0, 0)


def test_memory_clearing_matches_preserves_unrelated_graph() -> None:
    ds = Dataset()
    other = ds.graph(EX.other)
    other.add((EX.x, EX.q, EX.y))
    for i, graph_id in enumerate((EX.g0, EX.g0, EX.g1, EX.g2)):
        ds.graph(graph_id).add((EX.s, EX.p, EX[f"o{i}"]))

    for graph in ds.store.contexts((EX.s, EX.p, None)):
        graph.remove((None, None, None))

    assert (EX.x, EX.q, EX.y) in other
    assert len(ds) == 1
