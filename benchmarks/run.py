"""Run deterministic benchmarks against the imported RDFLib checkout."""

import os
from importlib import import_module
from pathlib import Path

import rdflib
from benchmarks import AREAS


def register(runner, area=None):
    """Load only the selected workload modules in each worker."""
    for name in AREAS if area is None else (area,):
        import_module(f"benchmarks.workloads.{name}").register(runner)


def _worker_args(cmd, args):
    if args.area:
        cmd.extend(("--area", args.area))


def main():
    source = os.environ.get("BENCHMARK_SOURCE")
    if source and Path(rdflib.__file__).resolve().parent != Path(source) / "rdflib":
        raise RuntimeError(f"Loaded RDFLib from the wrong revision: {rdflib.__file__}")
    import pyperf

    runner = pyperf.Runner(
        processes=1,
        values=5,
        min_time=0.02,
        program_args=("-m", "benchmarks.run"),
        add_cmdline_args=_worker_args,
    )
    runner.argparser.add_argument("--area", choices=AREAS, help="Run one workload area")
    register(runner, runner.parse_args().area)


if __name__ == "__main__":
    main()
