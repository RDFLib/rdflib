"""Test the comparison policy without timing assertions or a pyperf dependency."""

from pathlib import Path
from unittest.mock import patch

import pytest

from benchmarks.compare import compare, verdict


@pytest.mark.parametrize(
    ("changes", "signal"),
    [
        ([-9] * 6, "Faster"),
        ([-5, -3, 0, 1, 3, 5], "Stable"),
        ([5] * 6, "Stable"),
        ([6] * 6, "Watch"),
        ([10] * 6, "Slower"),
        ([20] * 8, "Major slowdown"),
        ([190, 210] * 4, "Major slowdown"),
        ([-1, 12, 12, 12, 12, 12], "Inconclusive"),
        ([1, 2, 3, 30, 31, 32], "Inconclusive"),
    ],
)
def test_signal(changes, signal):
    assert verdict(changes) == signal


@pytest.mark.parametrize(("ratio", "pairs"), [(1.01, 6), (1.1, 8)])
def test_alternating_order_and_retry(tmp_path: Path, ratio: float, pairs: int):
    order = []

    def measure(source, output):
        order.append(source.name)
        return {"scan": ratio if source.name == "candidate" else 1.0}

    with (
        patch("benchmarks.compare.export", return_value="abcdef"),
        patch("benchmarks.compare.measure", measure),
    ):
        summary = compare("main", "HEAD", tmp_path)

    assert order == ["base", "candidate", "candidate", "base"] * (pairs // 2)
    assert f"{pairs} pairs" in summary
    assert f"{(ratio - 1) * 100:+.1f}%" in summary


def test_missing_benchmark(tmp_path: Path):
    with (
        patch("benchmarks.compare.export", return_value="abcdef"),
        patch("benchmarks.compare.measure", side_effect=[{"a": 1.0}, {"b": 1.0}]),
        pytest.raises(ValueError, match="mismatched"),
    ):
        compare("main", "HEAD", tmp_path)
