"""Run deterministic benchmarks against the imported RDFLib checkout."""

import os
from pathlib import Path

import rdflib


def register(runner):
    """Register every workload in the same order on both revisions."""
    from .workloads import serializers, stores

    stores.register(runner)
    serializers.register(runner)


def main():
    source = os.environ.get("BENCHMARK_SOURCE")
    if source and Path(rdflib.__file__).resolve().parent != Path(source) / "rdflib":
        raise RuntimeError(f"Loaded RDFLib from the wrong revision: {rdflib.__file__}")
    import pyperf

    runner = pyperf.Runner(processes=1, values=5, min_time=0.02)
    register(runner)


if __name__ == "__main__":
    main()
