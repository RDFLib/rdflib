"""Exercise the same workload registration path as the benchmark worker."""

import gc
from unittest.mock import Mock

import pytest

import rdflib
from benchmarks import AREAS, run
from benchmarks.workloads import canonicalization, serializers, stores
from rdflib import Dataset, Graph, URIRef


class _CheckingRunner:
    """Execute each registered callback once without requiring pyperf."""

    def __init__(self):
        self.results = {}

    def bench_func(self, name, func, *args):
        assert isinstance(name, str) and name.strip()
        assert name not in self.results, f"Duplicate benchmark name: {name}"
        self.results[name] = func(*args)

    def bench_time_func(self, name, func, *args):
        self.bench_func(name, func, 1, *args)
        assert isinstance(self.results[name], float)


def test_registered_workloads():
    runner = _CheckingRunner()
    run.register(runner)
    expected = {
        "memory.scan": 2000,
        "simplememory.scan": 2000,
        "memory.filter": 400,
        "memory.hit": 200,
        "memory.miss": 0,
        "dataset.shared": 4000,
        "dataset.filter": 800,
        "dataset.named": 2000,
        "dataset.selected": 2000,
        "dataset.hit": 400,
        "dataset.miss_subject": 0,
        "dataset.miss_predicate": 0,
        "dataset.miss_object": 0,
    }
    for name, rows in expected.items():
        assert runner.results[name] == rows
    assert isinstance(runner.results["memory.insert"], float)
    for name in (
        "nt.plain",
        "nt.unicode",
        "nt.escaped",
        "nt.dense",
        "nt.controls",
        "nt.long",
        "nt.typed",
        "nt.language",
        "turtle.plain",
    ):
        text = runner.results[name]
        assert isinstance(text, str) and text

    # Keep these distinct from the short mixed-text case.
    assert runner.results["nt.dense"].count(r"\"\t\\\n") == 256 * 256
    assert runner.results["nt.controls"].count(r"\u0000\u000B\u001F\u007F") == 256 * 64

    assert len(runner.results["canonical.ground"].splitlines()) == 256
    for kind, count in (("distinct", 256), ("related", 128), ("chain", 32)):
        rows = runner.results[f"canonical.{kind}"].splitlines()
        assert len(rows) == count
        assert all(row.startswith("_:c14n") for row in rows)


def test_missing_canonical_labels(monkeypatch):
    serialize = Graph.serialize

    def sorted_without_canonical_labels(self, *args, **kwargs):
        kwargs["canon"] = False
        return "".join(
            sorted(serialize(self, *args, **kwargs).splitlines(keepends=True))
        )

    monkeypatch.setattr(Graph, "serialize", sorted_without_canonical_labels)
    with pytest.raises(ValueError, match="canonical.distinct"):
        canonicalization.register(Mock())


def test_areas_partition_the_suite():
    full = _CheckingRunner()
    run.register(full)
    names = []
    for area in AREAS:
        worker = _CheckingRunner()
        run.register(worker, area)
        assert worker.results, area
        names.extend(worker.results)
    assert names == list(full.results)


def test_wrong_graph_name(monkeypatch):
    quads = Dataset.quads

    def wrong_graph(self, *args, **kwargs):
        for s, p, o, _ in quads(self, *args, **kwargs):
            yield s, p, o, URIRef("urn:a")

    monkeypatch.setattr(Dataset, "quads", wrong_graph)
    with pytest.raises(ValueError, match="dataset.shared"):
        stores.register(Mock())


def test_missing_serializer_input(monkeypatch):
    monkeypatch.setattr(Graph, "add", lambda self, triple: self)
    with pytest.raises(ValueError, match="plain"):
        serializers.register(Mock())


@pytest.mark.parametrize("enabled", [True, False])
def test_insert_batches(monkeypatch, enabled):
    initial = gc.isenabled()
    collected = Mock()
    monkeypatch.setattr(gc, "collect", collected)
    try:
        (gc.enable if enabled else gc.disable)()
        load = Mock()
        stores.time_insert(5, load)
        assert load.call_count == 5
        assert collected.call_count == 2
        assert gc.isenabled() == enabled
        with pytest.raises(RuntimeError):
            stores.time_insert(1, Mock(side_effect=RuntimeError))
        assert gc.isenabled() == enabled
    finally:
        (gc.enable if initial else gc.disable)()


@pytest.mark.parametrize("fmt", ["nt", "turtle"])
def test_duplicate_serialized_statements(monkeypatch, fmt):
    serialize = Graph.serialize

    def duplicate(self, destination, format):
        text = serialize(self, destination, format)
        return text * 2 if format == fmt else text

    monkeypatch.setattr(Graph, "serialize", duplicate)
    with pytest.raises(ValueError, match="Duplicate serialized"):
        serializers.register(Mock())


def test_changed_literal_spelling(monkeypatch):
    serialize = Graph.serialize

    def changed(self, *args, **kwargs):
        return serialize(self, *args, **kwargs).replace('"17"^^', '"017"^^')

    monkeypatch.setattr(Graph, "serialize", changed)
    before = rdflib.NORMALIZE_LITERALS
    with pytest.raises(ValueError, match="nt.typed"):
        serializers.register(Mock())
    assert rdflib.NORMALIZE_LITERALS == before


def test_serializer_must_return_text(monkeypatch):
    serialize = Graph.serialize

    def as_bytes(self, *args, **kwargs):
        return serialize(self, *args, **kwargs).encode()

    monkeypatch.setattr(Graph, "serialize", as_bytes)
    with pytest.raises(TypeError, match="Expected text from nt.plain"):
        serializers.register(Mock())
