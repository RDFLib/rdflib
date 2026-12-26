"""Compare two Git revisions with one benchmark suite and one interpreter."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile

from benchmarks import AREAS

BENCHMARKS = Path(__file__).resolve().parent


def export(ref: str, target: Path) -> tuple[str, str]:
    """Extract only the code under test, never switching the working checkout."""
    sha = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        text=True,
    ).strip()
    archive = subprocess.check_output(["git", "archive", "--format=zip", sha, "rdflib"])
    with ZipFile(BytesIO(archive)) as source:
        source.extractall(target)
    tree = subprocess.check_output(["git", "rev-parse", f"{sha}:rdflib"], text=True)
    return sha, tree.strip()


def measure(source: Path, output: Path, area: str) -> dict[str, float]:
    import pyperf

    env = dict(
        os.environ,
        BENCHMARK_SOURCE=str(source),
        # Import rdflib from the export and benchmarks from the working tree.
        PYTHONPATH=os.pathsep.join((str(source), str(BENCHMARKS.parent))),
        PYTHONHASHSEED="0",
    )
    # Each side of each pair already has its own fresh interpreter.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.run",
            "--area",
            area,
            "--in-process",
            "-q",
            "-o",
            str(output),
        ],
        env=env,
        cwd=source,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    suite = pyperf.BenchmarkSuite.load(str(output))
    values = {}
    for benchmark in suite:
        samples = benchmark.get_values()
        if len(samples) != 5:
            raise ValueError(f"Expected five samples for {benchmark.get_name()}")
        values[benchmark.get_name()] = median(samples)
    return values


Pair = tuple[dict[str, float], dict[str, float]]
RETRY_PERCENT = 10


def paired_changes(pairs: list[Pair], name: str) -> list[float]:
    return [100 * (y[name] / x[name] - 1) for x, y in pairs]


def median_change(changes: list[float]) -> float:
    # Remove floating point noise at boundaries such as 11 / 10.
    return round(median(changes), 8)


def relative_mad(changes: list[float]) -> float:
    change = median(changes)
    return round(100 * median(abs(x - change) for x in changes) / (100 + change), 8)


def verdict(changes: list[float]) -> str:
    """Positive percentages mean more elapsed time."""
    change = median_change(changes)
    if relative_mad(changes) > 5:
        return "Inconclusive"
    if abs(change) <= 5:
        return "Stable"
    # Require six matching signs initially or at least seven after retry.
    if sum(x * change > 0 for x in changes) < (7 if len(changes) == 8 else 6):
        return "Inconclusive"
    if change < 0:
        return "Faster"
    if change >= 20:
        return "Major slowdown"
    if change >= RETRY_PERCENT:
        return "Slower"
    return "Watch"


def fingerprint(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else "absent"


def workload_fingerprint(directory: Path) -> str:
    """Identify the complete Python harness, excluding the separately hashed policy."""
    digest = sha256()
    for path in sorted(directory.rglob("*.py")):
        if path == directory / "compare.py":
            continue
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:12]


def measure_round(
    paths: dict[str, Path],
    output: Path,
    number: int,
    expected: dict[str, set[str]],
) -> Pair:
    """Run the two revisions back to back for each area, one process at a time."""
    values: dict[str, dict[str, float]] = {side: {} for side in paths}
    for area in AREAS:
        for side in paths if number % 2 else reversed(paths):
            print(f"Round {number} {area} {side}", flush=True)
            samples = measure(
                paths[side], output / f"{area}-{side}-{number}.json", area
            )
            if not samples or expected.setdefault(area, set(samples)) != samples.keys():
                raise ValueError(f"Missing or mismatched benchmarks for {area}")
            duplicates = values[side].keys() & samples.keys()
            if duplicates:
                raise ValueError(
                    f"Duplicate benchmark names across areas: {sorted(duplicates)}"
                )
            values[side].update(samples)
    return values["base"], values["candidate"]


def compare(base: str, candidate: str, output: Path) -> str:
    pairs: list[Pair] = []
    with TemporaryDirectory() as tmp:
        paths = {side: Path(tmp).resolve() / side for side in ("base", "candidate")}
        left, base_tree = export(base, paths["base"])
        right, candidate_tree = export(candidate, paths["candidate"])
        print(f"Comparing {left} and {right}", flush=True)
        expected: dict[str, set[str]] = {}
        for number in range(1, 9):
            pairs.append(measure_round(paths, output, number, expected))
            # Two extra pairs give potential regressions a second look.
            if len(pairs) == 6 and all(
                median_change(paired_changes(pairs, k)) < RETRY_PERCENT
                for k in pairs[0][0]
            ):
                break

    control = base_tree == candidate_tree
    lines = [
        "## RDFLib performance",
        "",
        f"Base `{left[:12]}` vs candidate `{right[:12]}` · {len(pairs)} pairs per area · Python {sys.version.split()[0]}",
        "",
        f"Workload `{workload_fingerprint(BENCHMARKS)}` · Policy `{fingerprint(Path(__file__))}` · "
        f"Lockfile `{fingerprint(BENCHMARKS.parent / 'uv.lock')}`",
        "",
        "Identical RDFLib trees. This is a noise check. Warnings are disabled."
        if control
        else "Both revisions use the same benchmark suite and locked dependencies.",
        "",
        "Median milliseconds per workload. Membership tests batch 200 lookups. Positive changes mean slower execution. "
        "Spread is the relative median absolute deviation of paired time ratios. Thresholds apply before display rounding.",
        "",
        "| Benchmark | Base | Candidate | Paired change | Spread | Signal |",
        "|---|---:|---:|---:|---:|---|",
    ]
    rerun = []
    actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for name in pairs[0][0]:
        old = median(x[name] for x, _ in pairs) * 1000
        new = median(y[name] for _, y in pairs) * 1000
        changes = paired_changes(pairs, name)
        signal = verdict(changes)
        change = median_change(changes)
        lines.append(
            f"| {name} | {old:.3f} | {new:.3f} | {change:+.2f}% | {relative_mad(changes):.2f}% | {signal} |"
        )
        if control:
            continue
        if signal == "Inconclusive" and change >= RETRY_PERCENT:
            rerun.append(f"{name} ({change:+.2f}%)")
        if actions and signal in ("Slower", "Major slowdown"):
            print(
                f"::warning::{name} took {change:.1f}% longer in the paired comparison."
            )
    if rerun:
        message = (
            "Inconclusive slowdowns. Rerun the comparison before drawing conclusions about "
            + ", ".join(rerun)
            + "."
        )
        lines.extend(["", message])
        if actions:
            print(f"::notice::{message}")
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
