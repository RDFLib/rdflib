"""Throwaway Linux prototype. Run with the repo's Python environment, see README."""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import random
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.plugins.parsers import ntriples as nt
from rdflib.term import Node, _is_valid_uri

MODES = ("current", "preintern", "value", "intern", "weak", "bounded", "bounded-value")
SHAPES = ("terms-repeated", "terms-unique", "vocab", "mixed", "unique")
ROOT = "https://example.org/catalogue/"
SIZE = 4096


@dataclass(frozen=True, slots=True, eq=False)
class IRI(Node):
    text: str

    def __post_init__(self):
        if not _is_valid_uri(self.text):
            raise ValueError(self.text)

    def __str__(self):
        return self.text

    def n3(self, namespace_manager=None):
        return "<" + self.text + ">"

    def __eq__(self, other):
        return type(other) is type(self) and self.text == other.text

    def __hash__(self):
        return hash(self.text)


class WeakIRI(URIRef):
    __slots__ = ("__weakref__",)


def factory(mode):
    # One parser/job per worker. No sharing with application-wide vocabularies.
    if mode == "weak":
        pool = weakref.WeakValueDictionary()
        lock = threading.Lock()

        def make(s):
            with lock:
                obj = pool.get(s)
                if obj is None:
                    obj = WeakIRI(s)
                    pool[s] = obj
                return obj

        return make, WeakIRI, lambda: len(pool)
    if mode.startswith("bounded"):
        cls = URIRef if mode == "bounded" else IRI
        make = lru_cache(maxsize=SIZE)(cls)
        return make, cls, lambda: make.cache_info().currsize
    cls = IRI if mode in ("value", "intern") else URIRef
    make = (lambda s: cls(sys.intern(s))) if mode in ("preintern", "intern") else cls
    return make, cls, lambda: 0


def parts(i, shape):
    if shape == "vocab":
        return i // 8, i % 8, (i * 37 + i // 8) % 512
    if shape == "mixed":
        return i // 4, i % 4, i if i % 2 else None
    return i, i, i


def source(path, shape, n):
    with path.open("w", encoding="ascii") as stream:
        for i in range(n):
            s, p, o = parts(i, shape)
            obj = f"<{ROOT}item/{o}>" if o is not None else f'"Title {i}"@en'
            stream.write(f"<{ROOT}record/{s}> <{ROOT}field/{p}> {obj} .\n")


def resident():
    # Private dirty pages in MiB. No allocation tracing during timings.
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if line.startswith("Private_Dirty:"):
            return int(line.split()[1]) / 1024
    raise RuntimeError("Linux /proc required")


def hit(i, shape, cls):
    s, p, o = parts(i, shape)
    return (
        cls(f"{ROOT}record/{s}"),
        cls(f"{ROOT}field/{p}"),
        cls(f"{ROOT}item/{o}") if o is not None else Literal(f"Title {i}", lang="en"),
    )


def timed(fn):
    t = time.process_time_ns()
    value = fn()
    return value, (time.process_time_ns() - t) / 1e6


def worker(mode, shape, n, path):
    # Prime the same imports and graph plugin before every baseline reading.
    Graph().parse(data="<urn:s> <urn:p> <urn:o> .", format="nt")
    gc.collect()
    base = resident()
    make, cls, count = factory(mode)
    if shape.startswith("terms"):
        cardinality = 1024 if shape == "terms-repeated" else n
        retained, build = timed(
            lambda: [make(f"{ROOT}item/{i % cardinality:09d}") for i in range(n)]
        )
    else:
        nt.URI = make
        try:
            retained, build = timed(
                lambda: Graph().parse(source=str(path), format="nt")
            )
        finally:
            nt.URI = URIRef
    assert len(retained) == n
    gc.collect()
    memory = resident() - base
    row = {
        "mode": mode,
        "shape": shape,
        "n": n,
        "build_ms": build,
        "live_mib": memory,
        "live_pool": count(),
    }
    # Queries use freshly constructed, equal, unpooled instances. Timers exclude probe construction.
    if shape.startswith("terms"):
        _, row["hash1_ms"] = timed(lambda: sum(map(hash, retained)))
        _, row["hash2_ms"] = timed(lambda: sum(map(hash, retained)))
        assert retained[0] == cls(f"{ROOT}item/000000000")
        if n > 1024:
            row["shared_example"] = retained[0] is retained[1024]
    else:
        rng = random.Random(123)
        probes = [hit(rng.randrange(n), shape, cls) for _ in range(min(20000, n))]
        found, row["lookup_ms"] = timed(lambda: sum(t in retained for t in probes))
        assert found == len(probes)
        # Verify every input statement independently of the benchmark clock.
        assert all(hit(i, shape, cls) in retained for i in range(n))
        probes = None
    retained = None
    gc.collect()
    row["pool_after_drop"] = count()
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terms", type=int, default=1_000_000)
    parser.add_argument("--triples", type=int, default=100_000)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--worker", nargs=4)
    args = parser.parse_args()
    if args.worker:
        mode, shape, n, path = args.worker
        print(json.dumps(worker(mode, shape, int(n), path)))
        return
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise SystemExit(
            "Use a conventional GIL build. Free-threaded interning can retain unbounded input."
        )
    print(
        json.dumps(
            {
                "python": sys.version,
                "platform": platform.platform(),
                "jobs": args.jobs,
                "affinity": sorted(os.sched_getaffinity(0)),
                "capacity": SIZE,
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory() as tmp:
        for shape in SHAPES[2:]:
            source(Path(tmp) / (shape + ".nt"), shape, args.triples)

        def execute(job):
            mode, shape, trial = job
            n = args.terms if shape.startswith("terms") else args.triples
            path = Path(tmp) / (shape + ".nt")
            output = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    __file__,
                    "--worker",
                    mode,
                    shape,
                    str(n),
                    str(path),
                ],
                env={**os.environ, "PYTHONHASHSEED": str(70 + trial)},
                text=True,
            )
            return dict(trial=trial, **json.loads(output))

        with ThreadPoolExecutor(max_workers=args.jobs) as threads:
            for trial in range(1, args.repeat + 1):
                jobs = [(m, s, trial) for m in MODES for s in SHAPES]
                random.Random(300 + trial).shuffle(jobs)
                for record in threads.map(execute, jobs):
                    print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
