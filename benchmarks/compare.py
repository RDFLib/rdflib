"""Compare two Git revisions with one benchmark suite and one interpreter."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile

RUNNER = Path(__file__).with_name("run.py").resolve()


def export(ref: str, target: Path) -> str:
    """Extract only the code under test, never switching the working checkout."""
    sha = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        text=True,
    ).strip()
    archive = subprocess.check_output(["git", "archive", "--format=zip", sha, "rdflib"])
    with ZipFile(BytesIO(archive)) as source:
        source.extractall(target)
    return sha


def measure(source: Path, output: Path) -> dict[str, float]:
    import pyperf

    env = dict(
        os.environ,
        BENCHMARK_SOURCE=str(source),
        PYTHONPATH=str(source),
        PYTHONHASHSEED="0",
    )
    # Each side of each pair already has its own fresh interpreter.
    subprocess.run(
        [sys.executable, str(RUNNER), "--in-process", "-q", "-o", str(output)],
        env=env,
        cwd=source,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    suite = pyperf.BenchmarkSuite.load(str(output))
    return {b.get_name(): median(b.get_values()) for b in suite}


def verdict(changes: list[float]) -> str:
    """Positive percentages mean more elapsed time."""
    change = round(median(changes), 8)
    # Scale the dispersion limit with the median candidate/base ratio.
    if median(abs(x - change) for x in changes) > 0.05 * (100 + change):
        return "Inconclusive"
    if abs(change) <= 5:
        return "Stable"
    if min(changes) <= 0 <= max(changes):
        return "Inconclusive"
    if change < 0:
        return "Faster"
    if change >= 20:
        return "Major slowdown"
    if change >= 10:
        return "Slower"
    return "Watch"


def compare(base: str, candidate: str, output: Path) -> str:
    pairs: list[tuple[dict[str, float], dict[str, float]]] = []
    with TemporaryDirectory() as tmp:
        paths = {side: Path(tmp).resolve() / side for side in ("base", "candidate")}
        left = export(base, paths["base"])
        right = export(candidate, paths["candidate"])
        print(f"Comparing {left} and {right}", flush=True)
        for i in range(8):
            values = {}
            for side in reversed(paths) if i % 2 else paths:
                print(f"Pair {i + 1} {side}", flush=True)
                values[side] = measure(paths[side], output / f"{side}-{i + 1}.json")
            a, b = values["base"], values["candidate"]
            if (
                not a
                or a.keys() != b.keys()
                or (pairs and a.keys() != pairs[0][0].keys())
            ):
                raise ValueError("Missing or mismatched benchmarks")
            pairs.append((a, b))
            # Two extra pairs give potential regressions a second look.
            if len(pairs) == 6 and all(
                median(y[k] / x[k] for x, y in pairs) < 1.1 for k in a
            ):
                break

    lines = [
        "## RDFLib performance",
        "",
        f"Base `{left[:12]}` vs candidate `{right[:12]}` · {len(pairs)} pairs · Python {sys.version.split()[0]}",
        "",
        "Median milliseconds per operation. Positive changes mean slower execution.",
        "",
        "| Benchmark | Base | Candidate | Paired change | Signal |",
        "|---|---:|---:|---:|---|",
    ]
    for name in pairs[0][0]:
        old = median(x[name] for x, _ in pairs) * 1000
        new = median(y[name] for _, y in pairs) * 1000
        changes = [100 * (y[name] / x[name] - 1) for x, y in pairs]
        signal = verdict(changes)
        change = median(changes)
        lines.append(f"| {name} | {old:.3f} | {new:.3f} | {change:+.1f}% | {signal} |")
        if os.environ.get("GITHUB_ACTIONS") and signal in {
            "Watch",
            "Slower",
            "Major slowdown",
        }:
            print(
                f"::warning::{name} took {change:.1f}% longer in the paired comparison."
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("candidate")
    parser.add_argument(
        "--output", type=Path, help="New directory for pyperf JSON and summary.md"
    )
    args = parser.parse_args()
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True)
    else:
        parent = Path(".var/performance").resolve()
        parent.mkdir(parents=True, exist_ok=True)
        output = Path(mkdtemp(dir=parent))
    print(f"Results in {output}")
    summary = compare(args.base, args.candidate, output)
    (output / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
