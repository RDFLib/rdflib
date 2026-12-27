"""Test the comparison policy without timing assertions."""

from pathlib import Path
from unittest.mock import patch

import pytest

from benchmarks import run
from benchmarks.compare import (
    compare,
    measure,
    paired_changes,
    relative_mad,
    verdict,
    workload_fingerprint,
)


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
    monkeypatch.setattr("benchmarks.compare.AREAS", ("stores", "serializers"))

    def measure(source, output, area):
        order.append((area, source.name, output.name))
        if area == "serializers":
            return {"nt.plain": 0.002}
        return {"scan": candidate if source.name == "candidate" else 0.005}

    with (
        patch(
            "benchmarks.compare.export",
            side_effect=[("main", "a"), ("HEAD", "a" if control else "b")],
        ),
        patch("benchmarks.compare.measure", measure),
    ):
        summary = compare("main", "HEAD", tmp_path)

    expected = []
    for number in range(1, pairs + 1):
        first, second = ("base", "candidate") if number % 2 else ("candidate", "base")
        for area in ("stores", "serializers"):
            expected.append((area, first, f"{area}-{first}-{number}.json"))
            expected.append((area, second, f"{area}-{second}-{number}.json"))
    assert order == expected
    assert summary.count("| scan |") == summary.count("| nt.plain |") == 1
    assert f"{pairs} pairs" in summary
    assert f"{(candidate / 0.005 - 1) * 100:+.2f}%" in summary
    assert ("noise check" in summary) == control
    assert ("::warning::" in capsys.readouterr().out) == warning


@pytest.mark.parametrize("control", [False, True])
def test_retry_can_withdraw_warning(tmp_path, monkeypatch, capsys, control):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr("benchmarks.compare.AREAS", ("stores", "serializers"))
    candidates = iter([1.1] * 6 + [1.0, 0.99])
    inserts = iter([2.5, 3.5] * 4)
    noise = iter([0.9, 1.2] * 4)

    def sample(source, output, area):
        if area == "stores":
            return {"read": 0.1}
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


@pytest.mark.parametrize(
    ("samples", "error"),
    [
        ([{}], "Missing"),
        ([{"a": 1.0}, {"b": 1.0}], "mismatched"),
        ([{"a": 1.0}] * 4, "Duplicate"),
        ([{"a": 1.0}] * 2 + [{"b": 1.0}] * 2 + [{"b": 1.0}], "mismatched"),
    ],
)
def test_area_consistency(tmp_path, samples, error):
    with (
        patch("benchmarks.compare.AREAS", ("first", "second")),
        patch("benchmarks.compare.export", return_value=("abc", "tree")),
        patch("benchmarks.compare.measure", side_effect=samples),
        pytest.raises(ValueError, match=error),
    ):
        compare("main", "HEAD", tmp_path)


def test_wrong_revision(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_SOURCE", str(tmp_path))
    with pytest.raises(RuntimeError, match="wrong revision"):
        run.main()


@pytest.mark.parametrize(
    ("high", "expected"), [(126, "Major slowdown"), (127, "Inconclusive")]
)
def test_spread_boundary(high, expected):
    pairs = [({"scan": 100.0}, {"scan": float(v)}) for v in [114, high] * 4]
    changes = paired_changes(pairs, "scan")
    if high == 126:
        assert relative_mad(changes) == 5
    assert verdict(changes) == expected


def test_pyperf_worker(tmp_path, monkeypatch):
    """Exercise the process boundary and JSON reader with the benchmark group."""
    pytest.importorskip("pyperf")
    source = (tmp_path / "source").resolve()
    source.mkdir()
    (source / "rdflib").mkdir()
    (source / "rdflib" / "__init__.py").write_text("revision = 42")
    package = tmp_path / "benchmarks"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "workloads.py").write_text("def probe(): return abs(-1)")
    (package / "run.py").write_text(
        "from .workloads import probe\n"
        "import os, pyperf, rdflib\n"
        "assert rdflib.revision == 42\n"
        "assert os.getcwd() == os.environ['BENCHMARK_SOURCE']\n"
        "runner = pyperf.Runner(processes=1, values=5, loops=1000)\n"
        "runner.argparser.add_argument('--area', required=True)\n"
        "assert runner.parse_args().area == 'stores'\n"
        "runner.bench_func('probe', probe)\n"
    )
    monkeypatch.setattr("benchmarks.compare.BENCHMARKS", package)
    assert list(measure(source, tmp_path / "output.json", "stores")) == ["probe"]


def test_workload_fingerprint(tmp_path):
    workloads = tmp_path / "workloads"
    workloads.mkdir()
    module = workloads / "stores.py"
    module.write_text("size = 100")
    original = workload_fingerprint(tmp_path)
    (tmp_path / "compare.py").write_text("threshold = 10")
    (workloads / "stores.pyc").touch()
    assert workload_fingerprint(tmp_path) == original
    module.write_text("size = 200")
    assert workload_fingerprint(tmp_path) != original
