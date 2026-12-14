"""Throwaway v8 prototype. Run from this worktree with uv run --locked.
Use --port for an isolated local RDF4J test container only.
"""

import argparse
import asyncio
from contextlib import contextmanager
from threading import get_ident
from uuid import uuid4

from rdflib import Dataset as BaseDataset
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.graph import DATASET_DEFAULT_GRAPH_ID
from rdflib.plugins.stores.memory import Memory
from rdflib.resource import Resource
from rdflib.store import Store

EX = Namespace("https://example.org/")
MEMBER = (EX.alice, EX.member, EX.team)
META = (EX.team, EX.status, Literal("ready"))
ASK = "ASK { GRAPH <https://example.org/team> { ?s ?p ?o } }"
INSERT = """INSERT DATA { GRAPH <https://example.org/audit> {
<https://example.org/action> <https://example.org/status> "done" } }"""


class UnavailableError(RuntimeError):
    pass


class UnknownOutcomeError(RuntimeError):
    pass


class CancelError(Exception):
    pass


def caller():
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return get_ident(), task


def snapshot(source):
    # Recreate each context by name. Copying Graph objects can retain the old Store.
    target = Memory()
    for graph in source.contexts():
        copy = Graph(target, graph.identifier)
        target.add_graph(copy)
        for triple, _ in source.triples((None, None, None), graph):
            copy.add(triple)
    return target


class Session(Store):
    """One owner and at most one transaction, using main's Store signatures."""

    graph_aware = context_aware = True

    def __init__(self, database, automatic=False, repo=None):
        super().__init__()
        self.database = database  # one shared pointer to the latest Memory
        self.automatic = automatic
        self.repo = repo
        self.prefixes = Memory()
        self.active = None
        self.parent = None
        self.closed = False
        self.fault = None
        self.commits = 0

    def __enter__(self):
        self.route()
        return self

    def __exit__(self, *args):
        self.close()

    def route(self):
        if self.closed:
            raise UnavailableError("expired view or closed session")
        if self.parent is not None and self.owner != caller():
            raise UnavailableError("different task or thread")
        if self.active is None:
            return self
        if not self.automatic:
            raise UnavailableError("use the transaction view")
        return self.active.route()

    @contextmanager
    def transaction(self):
        self.route()
        if self.active is not None or self.parent is not None:
            raise UnavailableError("nested transaction")
        if self.database is None and self.repo is None:
            raise UnavailableError("transactions unsupported")
        if self.repo is not None:
            from rdflib.contrib.rdf4j.client import Transaction

            tx = Session(None, repo=Transaction.create(self.repo))
        else:
            tx = Session([snapshot(self.database[0])])
        for prefix, iri in self.prefixes.namespaces():
            tx.prefixes.bind(prefix, iri)
        tx.owner = caller()
        tx.parent = self
        self.active = tx
        try:
            yield None if self.automatic else tx
        except BaseException as original:
            try:
                if tx.repo is not None:
                    tx.repo.rollback()
                if self.fault == "abort":
                    raise OSError("rollback failed")
            except Exception as cleanup:
                self.closed = True
                original.add_note(str(cleanup))
            raise
        else:
            self.commits += 1
            try:
                if tx.repo is not None:
                    tx.repo.commit()
                else:
                    self.database[0] = tx.database[0]
                if self.fault == "reply":
                    raise OSError("lost reply")
            except Exception as error:
                self.closed = True
                raise UnknownOutcomeError from error
        finally:
            tx.closed = True
            self.active = None

    def close(self, commit_pending_transaction=False):
        if (
            self.active is not None
            or self.parent is not None
            or commit_pending_transaction
        ):
            raise UnavailableError("scope owns completion")
        self.closed = True

    def read(self):
        if self.repo is not None:
            return self.repo.get(infer=False).store
        return self.database[0]

    def add(self, triple, context, quoted=False):
        tx = self.route()
        if tx.repo is None:
            backend = tx.read()
            backend.add(triple, Graph(backend, context.identifier))
        else:
            fields = list(triple)
            if context.identifier != DATASET_DEFAULT_GRAPH_ID:
                fields.append(context.identifier)
            if any(not isinstance(x, (Literal, URIRef)) for x in fields):
                raise NotImplementedError("live demo uses ground data")
            tx.repo.upload(" ".join(x.n3() for x in fields) + " .")

    def remove(self, triple, context=None):
        tx = self.route()
        if tx.repo is None:
            tx.read().remove(triple, context)
        else:
            if context is None or context.identifier == DATASET_DEFAULT_GRAPH_ID:
                raise NotImplementedError("live demo removes from one named graph")
            pattern = " ".join(
                term.n3() if term is not None else f"?v{i}"
                for i, term in enumerate(triple)
            )
            tx.repo.update(
                "DELETE WHERE { GRAPH "
                + context.identifier.n3()
                + " { "
                + pattern
                + " } }"
            )

    def add_graph(self, graph):
        tx = self.route()
        if tx.repo is None:
            backend = tx.read()
            backend.add_graph(Graph(backend, graph.identifier))
        # The remote fixture retains only nonempty graphs.

    def remove_graph(self, graph):
        self.remove((None, None, None), graph)
        tx = self.route()
        if tx.repo is None:
            tx.read().remove_graph(graph)

    def __len__(self, context=None):
        return self.route().read().__len__(context)

    def quad_count(self):
        return self.route().read().quad_count()

    def views(self, graphs, tx):
        for graph in graphs:
            tx.route()
            yield Graph(self, graph.identifier)

    def contexts(self, triple=None):
        tx = self.route()
        return self.views(tx.read().contexts(triple), tx)

    def triples(self, triple_pattern, context=None):
        tx = self.route()
        for triple, graphs in tx.read().triples(triple_pattern, context):
            tx.route()
            yield triple, self.views(graphs, tx)

    def bind(self, *args, **kwargs):
        self.route().prefixes.bind(*args, **kwargs)

    def namespace(self, prefix):
        return self.route().prefixes.namespace(prefix)

    def prefix(self, namespace):
        return self.route().prefixes.prefix(namespace)

    def namespaces(self):
        return self.route().prefixes.namespaces()

    def query(self, query, *args, **kwargs):
        tx = self.route()
        if tx.repo is None or query != ASK:
            raise NotImplementedError
        return tx.repo.query(query)

    def update(self, update, *args, **kwargs):
        tx = self.route()
        if tx.repo is None or update != INSERT:
            raise NotImplementedError
        tx.repo.update(update)


class BorrowedGraph(Graph):
    def close(self, commit_pending_transaction=False):
        raise UnavailableError("borrowed graph")


class Dataset(BaseDataset):
    def __init__(self, store, default_union=False, default_graph_base=None):
        super().__init__(store, default_union, default_graph_base)
        self.default_graph = BorrowedGraph(
            store, DATASET_DEFAULT_GRAPH_ID, base=default_graph_base
        )

    def get_or_create_graph(self, name):
        graph = BorrowedGraph(self.store, name)
        self.store.add_graph(graph)
        return graph

    def close(self, commit_pending_transaction=False):
        raise UnavailableError("borrowed dataset")

    @contextmanager
    def transaction(self):
        with self.store.transaction() as tx:
            yield Dataset(
                tx,
                default_union=self.default_union,
                default_graph_base=self.default_graph.base,
            )


@contextmanager
def scope(mode, ds):
    if mode == "A":
        with ds.store.transaction() as tx:
            yield Dataset(store=tx)
    elif mode == "B":
        with ds.store.transaction():
            yield ds
    else:
        with ds.transaction() as tx:
            yield tx


def try_call(fn):
    try:
        fn()
    except UnavailableError:
        return "blocked"
    return "allowed"


def names(ds):
    return {g.identifier for g in ds.graphs()}


def exercise(mode, writer=None, reader=None):
    with Session(None, automatic=mode == "B") as unsupported:

        def attempt():
            with scope(mode, Dataset(unsupported)):
                raise AssertionError("entered unsupported transaction")

        assert try_call(attempt) == "blocked"
    assert unsupported.closed
    db = [Memory()]
    store = Session(db, automatic=mode == "B", repo=writer)
    ds = Dataset(store, default_graph_base=str(EX))
    observer = Dataset(Session(db, repo=reader))
    ds.bind("app", EX)
    team = ds.get_or_create_graph(EX.team)
    resource = Resource(team, EX.alice)
    sibling = ds.get_or_create_graph(EX.sibling)
    for view in (team, ds, ds.default_graph):
        assert try_call(view.close) == "blocked"
    assert not store.closed
    print(mode, "RDF4J" if writer else "Memory")
    try:
        with scope(mode, ds) as work:
            current = work.get_or_create_graph(EX.team)
            current.add(MEMBER)
            work.default_graph.add(META)
            work.update(INSERT)
            assert work.query(ASK)
            assert work.query(ASK, use_store_provided=False)
            assert len(work) == 3 and not set(observer)
            assert dict(work.namespaces())["app"] == URIRef(EX)
            work.bind("temporary", Namespace("https://temp.example/"))
            print("  base preserved", work.default_graph.base == ds.default_graph.base)
            actions = [
                lambda: team.add((EX.bob, EX.member, EX.team)),
                lambda: resource.add(EX.label, Literal("Alice")),
                lambda: sibling.add(META),
                lambda: len(team),
            ]
            results = [try_call(action) for action in actions]
            print("  old graph, resource, sibling callback, read", *results)
            assert results == ["allowed" if mode == "B" else "blocked"] * 4
            assert len(work) == (6 if mode == "B" else 3)
            assert not set(observer)
            assert try_call(lambda: enter(store)) == "blocked"
            raise CancelError
    except CancelError:
        pass
    assert not set(observer) and not set(ds)
    assert "temporary" not in dict(ds.namespaces())
    print("  abort left", len(observer), "quads and no temporary prefix")

    with scope(mode, ds) as work:
        current = work.get_or_create_graph(EX.team)
        current.add(MEMBER)
        current.add((EX.bob, EX.member, EX.team))
        work.default_graph.add(META)
        work.update(INSERT)
        cursor = iter(current)
        row = next(cursor)
        expected = set(work)
        assert len(expected) == 4 and not set(observer)
    assert set(observer) == expected and row in team
    assert try_call(lambda: next(cursor)) == "blocked"
    after = try_call(lambda: len(current))
    assert after == ("allowed" if mode == "B" else "blocked")
    print(
        "  commit published",
        len(observer),
        "quads, escaped graph",
        after,
        "cursor blocked",
    )
    try:
        with scope(mode, ds) as work:
            current = work.get_or_create_graph(EX.team)
            current.remove((None, EX.member, None))
            assert len(current) == 0
            work.remove_graph(EX.audit)
            assert EX.audit not in names(work)
            assert set(observer) == expected
            try:
                current.parse(
                    data='<https://example.org/x> <https://example.org/p> "ok" .\nbroken',
                    format="nt",
                )
            except Exception as error:
                from rdflib.exceptions import ParserError

                assert isinstance(error, ParserError) and len(current) == 1
                raise CancelError from error
            raise AssertionError("expected a parser error")
    except CancelError:
        pass
    assert set(observer) == expected and EX.audit in names(observer)
    print("  parse failed after first triple, restored exact graph memberships")
    if writer is None:
        extras(mode, ds, observer)
    preferences(mode, ds)
    store.fault = "reply"
    before = store.commits
    try:
        with scope(mode, ds) as work:
            work.default_graph.add((EX.lost, EX.status, EX.committed))
    except UnknownOutcomeError:
        assert (EX.lost, EX.status, EX.committed) in observer.default_graph
        assert store.closed and store.commits == before + 1
        print("  simulated lost reply after confirmed publication, no retry")
    else:
        raise AssertionError("missing unknown outcome")
    store.close()
    store.close()
    assert try_call(lambda: len(team)) == "blocked"


def preferences(mode, ds):
    # Use main's default_union=True as a proxy for the proposed all_union.
    ds.default_union = True
    ns = Namespace("https://temporary.example/")
    ask = "ASK { <https://example.org/alice> ?p ?o }"
    assert ds.query(ask, use_store_provided=False)
    try:
        with scope(mode, ds) as work:
            visible = bool(work.query(ask, use_store_provided=False))
            assert visible == (mode != "A")
            work.bind("trial", ns)
            assert (
                work.namespace_manager.compute_qname(ns.item, generate=False)[0]
                == "trial"
            )
            raise CancelError
    except CancelError:
        pass
    assert "trial" not in dict(ds.namespaces())
    try:
        cached = ds.namespace_manager.compute_qname(ns.item, generate=False)[0]
    except KeyError:
        cached = None
    print("  inherited union query", visible, "cached prefix after abort", cached)
    assert cached == ("trial" if mode == "B" else None)


def enter(store):
    with store.transaction():
        raise AssertionError("nested transaction admitted")


def extras(mode, ds, observer):
    team = ds.get_or_create_graph(EX.team)
    books = Collection(team, EX.books, [EX.book1])
    try:
        with scope(mode, ds) as work:
            status = try_call(lambda: books.append(EX.book2))
            assert status == ("allowed" if mode == "B" else "blocked")
            current = work.get_or_create_graph(EX.team)
            fresh = Collection(current, EX.books)
            if status == "blocked":
                fresh.append(EX.book2)
            assert list(fresh) == [EX.book1, EX.book2]
            assert list(Collection(observer.get_context(EX.team), EX.books)) == [
                EX.book1
            ]
            work.get_or_create_graph(EX.empty)
            assert EX.empty in names(work)
            raise CancelError
    except CancelError:
        pass
    assert list(books) == [EX.book1] and EX.empty not in names(ds)
    print("  old collection", status, "list and empty graph rollback verified")

    async def other(graph):
        return try_call(lambda: graph.add(META))

    async def compete():
        with scope(mode, ds) as work:
            current = work.get_or_create_graph(EX.team)
            assert await asyncio.create_task(other(current)) == "blocked"
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(1) as pool:
                assert pool.submit(try_call, lambda: len(current)).result() == "blocked"

    asyncio.run(compete())
    print("  competing task and thread blocked")
    # A graph captured by a delayed callback can outlive the transaction in B.
    with scope(mode, ds) as work:
        captured = work.get_or_create_graph(EX.team)
    status = try_call(lambda: captured.add((EX.later, EX.member, EX.team)))
    assert status == ("allowed" if mode == "B" else "blocked")
    assert ((EX.later, EX.member, EX.team) in team) == (mode == "B")
    print("  late callback write", status)
    db = [Memory()]
    owner = Session(db, automatic=mode == "B")
    owner.fault = "abort"
    try:
        with scope(mode, Dataset(owner)) as work:
            work.default_graph.add(META)
            raise CancelError
    except CancelError as original:
        assert original.__notes__ == ["rollback failed"]
    assert owner.closed
    print("  preserved original failure when rollback also failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    port = parser.parse_args().port
    for mode in "ABC":
        exercise(mode)
    if port:
        from rdflib.contrib.rdf4j import RDF4JClient
        from rdflib.plugins.stores.rdf4j import _default_repo_config

        url = f"http://127.0.0.1:{port}/rdf4j-server/"
        with RDF4JClient(url) as a, RDF4JClient(url) as b:
            for mode in "ABC":
                name = "prototype" + uuid4().hex
                repo = a.repositories.create(name, _default_repo_config(name))
                exercise(mode, repo, b.repositories.get(name))
