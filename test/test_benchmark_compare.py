"""Test the comparison policy without timing assertions."""

import gc
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from benchmarks import run
from benchmarks.compare import compare, measure, paired_changes, relative_mad, verdict


@pytest.mark.parametrize(
    ("changes", "signal"),
    [
        ([-9] * 6, "Faster"),
        ([-5, -3, 0, 1, 3, 5], "Stable"),
        ([5] * 6, "Stable"),
        ([6] * 6, "Watch"),
        ([10] * 6, "Slower"),
        ([20] * 8, "Major slowdown"),
        ([-1] + [25] * 7, "Major slowdown"),
        ([0, -1] + [25] * 6, "Inconclusive"),
        ([190, 210] * 4, "Major slowdown"),
        ([-1, 12, 12, 12, 12, 12], "Inconclusive"),
        ([1, 2, 3, 30, 31, 32], "Inconclusive"),
    ],
)
def test_signal(changes, signal):
    assert verdict(changes) == signal


@pytest.mark.parametrize(
    ("candidate", "pairs", "control", "warning"),
    [
        (0.00505, 6, False, False),
        (0.00535, 6, False, False),
        (0.0055, 8, False, True),
        (0.006, 8, False, True),
        (0.006, 8, True, False),
    ],
)
def test_alternating_order_and_retry(
    tmp_path: Path, monkeypatch, capsys, candidate, pairs, control, warning
):
    order = []
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    def measure(source, output):
        order.append(source.name)
        return {"scan": candidate if source.name == "candidate" else 0.005}

    with (
        patch(
            "benchmarks.compare.export",
            side_effect=[("main", "a"), ("HEAD", "a" if control else "b")],
        ),
        patch("benchmarks.compare.measure", measure),
    ):
        summary = compare("main", "HEAD", tmp_path)

    assert order == ["base", "candidate", "candidate", "base"] * (pairs // 2)
    assert f"{pairs} pairs" in summary
    assert f"{(candidate / 0.005 - 1) * 100:+.2f}%" in summary
    assert ("noise check" in summary) == control
    assert ("::warning::" in capsys.readouterr().out) == warning


@pytest.mark.parametrize("control", [False, True])
def test_retry_can_withdraw_warning(tmp_path, monkeypatch, capsys, control):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    candidates = iter([1.1] * 6 + [1.0, 0.99])
    inserts = iter([2.5, 3.5] * 4)
    noise = iter([0.9, 1.2] * 4)

    def sample(source, output):
        if source.name == "base":
            return {"scan": 1.0, "insert": 1.0, "noise": 1.0}
        return {"scan": next(candidates), "insert": next(inserts), "noise": next(noise)}

    with (
        patch(
            "benchmarks.compare.export",
            side_effect=[("main", "a"), ("HEAD", "a" if control else "b")],
        ),
        patch("benchmarks.compare.measure", sample),
    ):
        summary = compare("main", "HEAD", tmp_path)
    assert "8 pairs" in summary
    assert "Inconclusive" in summary
    log = capsys.readouterr().out
    assert "::warning::" not in log
    assert log.count("::notice::") == (0 if control else 1)
    assert ("Rerun the comparison" in summary) == (not control)
    if not control:
        assert "scan (+10.00%), insert (+200.00%)." in log
        assert "noise" not in log


def test_missing_benchmark(tmp_path: Path):
    with (
        patch("benchmarks.compare.export", return_value=("abc", "tree")),
        patch("benchmarks.compare.measure", side_effect=[{"a": 1.0}, {"b": 1.0}]),
        pytest.raises(ValueError, match="mismatched"),
    ):
        compare("main", "HEAD", tmp_path)


def test_wrong_revision(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_SOURCE", str(tmp_path))
    with pytest.raises(RuntimeError, match="wrong revision"):
        run.main()


def test_workloads():
    runner = Mock()
    run.stores(runner)
    run.serializers(runner)
    assert runner.bench_func.call_count == 15
    runner.bench_time_func.assert_called_once()


def test_wrong_graph_name(monkeypatch):
    quads = run.Dataset.quads

    def wrong_graph(self, *args, **kwargs):
        for s, p, o, _ in quads(self, *args, **kwargs):
            yield s, p, o, run.URIRef("urn:a")

    monkeypatch.setattr(run.Dataset, "quads", wrong_graph)
    with pytest.raises(ValueError, match="dataset.shared"):
        run.stores(Mock())


def test_missing_serializer_input(monkeypatch):
    monkeypatch.setattr(run.Graph, "add", lambda self, triple: self)
    with pytest.raises(ValueError, match="plain"):
        run.serializers(Mock())


@pytest.mark.parametrize("enabled", [True, False])
def test_insert_batches(monkeypatch, enabled):
    initial = gc.isenabled()
    collected = Mock()
    monkeypatch.setattr(gc, "collect", collected)
    try:
        (gc.enable if enabled else gc.disable)()
        load = Mock()
        run.time_insert(5, load)
        assert load.call_count == 5
        assert collected.call_count == 2
        assert gc.isenabled() == enabled
        with pytest.raises(RuntimeError):
            run.time_insert(1, Mock(side_effect=RuntimeError))
        assert gc.isenabled() == enabled
    finally:
        (gc.enable if initial else gc.disable)()


@pytest.mark.parametrize(
    ("high", "expected"), [(126, "Major slowdown"), (127, "Inconclusive")]
)
def test_spread_boundary(high, expected):
    pairs = [({"scan": 100.0}, {"scan": float(v)}) for v in [114, high] * 4]
    changes = paired_changes(pairs, "scan")
    if high == 126:
        assert relative_mad(changes) == 5
    assert verdict(changes) == expected


@pytest.mark.parametrize("fmt", ["nt", "turtle"])
def test_duplicate_serialized_statements(monkeypatch, fmt):
    serialize = run.Graph.serialize

    def duplicate(self, destination, format):
        text = serialize(self, destination, format)
        return text * 2 if format == fmt else text

    monkeypatch.setattr(run.Graph, "serialize", duplicate)
    with pytest.raises(ValueError, match="Duplicate serialized"):
        run.serializers(Mock())


def test_pyperf_worker(tmp_path, monkeypatch):
    """Exercise the process boundary and JSON reader with the benchmark group."""
    pytest.importorskip("pyperf")
    source = (tmp_path / "source").resolve()
    source.mkdir()
    (source / "rdflib").mkdir()
    (source / "rdflib" / "__init__.py").write_text("revision = 42")
    worker = tmp_path / "worker.py"
    worker.write_text(
        "import os, pyperf, rdflib\n"
        "assert rdflib.revision == 42\n"
        "assert os.getcwd() == os.environ['BENCHMARK_SOURCE']\n"
        "runner = pyperf.Runner(processes=1, values=5, loops=1000)\n"
        "runner.bench_func('probe', abs, -1)\n"
    )
    monkeypatch.setattr("benchmarks.compare.RUNNER", worker)
    assert list(measure(source, tmp_path / "output.json")) == ["probe"]


def test_changed_literal_spelling(monkeypatch):
    serialize = run.Graph.serialize

    def changed(self, *args, **kwargs):
        return serialize(self, *args, **kwargs).replace('"17"^^', '"017"^^')

    monkeypatch.setattr(run.Graph, "serialize", changed)
    before = run.rdflib.NORMALIZE_LITERALS
    with pytest.raises(ValueError, match="nt.typed"):
        run.serializers(Mock())
    assert run.rdflib.NORMALIZE_LITERALS == before


def test_serializer_must_return_text(monkeypatch):
    serialize = run.Graph.serialize

    def as_bytes(self, *args, **kwargs):
        return serialize(self, *args, **kwargs).encode()

    monkeypatch.setattr(run.Graph, "serialize", as_bytes)
    with pytest.raises(TypeError, match="Expected text from nt.plain"):
        run.serializers(Mock())
