"""Isolate Literal and BNode representation costs in fresh, disposable workers."""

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
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from weakref import WeakValueDictionary

from variants import CAP, KINDS, MODES, prepare

ROOT = "https://example.org/item/"
INT = "http://www.w3.org/2001/XMLSchema#integer"
SHAPES = ("list-repeated", "list-unique", "graph-repeated", "graph-unique")
HERE = Path(__file__).resolve().parent


def resident():
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if line.startswith("Private_Dirty:"):
            return int(line.split()[1]) / 1024
    raise RuntimeError("Linux /proc required")


def factory(kind, mode, graph):
    from rdflib import BNode, Literal

    cls = Literal if kind == "literal" else BNode
    if mode == "weak":
        pool = WeakValueDictionary()
        lock = threading.Lock()

        def make(*args):
            if not args:
                # Allocate a fresh id before any lookup. Never key anonymous nodes on None.
                node = cls()
                pool[(str(node),)] = node
                return node
            if kind == "blank":
                args = (str(args[0]),)
            with lock:
                value = pool.get(args)
                if value is None:
                    value = cls(*args)
                    pool[args] = value
                return value

        return make, lambda: len(pool)
    if mode in ("preintern", "intern"):

        def make(*args):
            if not args:
                return cls()
            return cls(sys.intern(str(args[0])), *args[1:])

        return make, lambda: 0
    if mode.startswith("bounded") and (kind == "literal" or not graph):
        make = lru_cache(maxsize=CAP)(cls)
        return make, lambda: make.cache_info().currsize
    return cls, lambda: 0


def literal_args(i):
    # The same text can have different language tags and datatypes.
    j = i // 4
    if i % 4 == 3:
        return str(j), None, INT
    if i % 4 == 2:
        return str(j), None, None
    return f"Local label {j:08d}", ("fr" if i % 4 else "en"), None


def record(i, kind):
    if kind == "blank":
        return f"_:b{i}"
    text, lang, dtype = literal_args(i)
    tail = "@" + lang if lang else (f"^^<{dtype}>" if dtype else "")
    return f'"{text}"{tail}'


def source(path, kind, shape, n):
    with path.open("w", encoding="ascii") as f:
        for i in range(n):
            k = i % 1024 if shape.endswith("repeated") else i
            f.write(f"<{ROOT}{i}> <urn:p> {record(k, kind)} .\n")


def measure(fn):
    start = time.process_time_ns()
    result = fn()
    return result, (time.process_time_ns() - start) / 1e6


def graph_checks(g, kind, cardinality, n):
    from rdflib import BNode, Literal, URIRef

    p = URIRef("urn:p")
    # Check every subject, value and blank-node equivalence class without
    # retaining the parser's label mapping during the memory reading.
    ids = {}
    for s, pred, o in g:
        assert pred == p and str(s).startswith(ROOT)
        i = int(str(s)[len(ROOT) :])
        assert 0 <= i < n
        k = i % cardinality
        if kind == "blank":
            assert isinstance(o, BNode)
            assert ids.setdefault(k, str(o)) == str(o)
        else:
            assert o == Literal(*literal_args(k))
    if kind == "blank":
        assert len(ids) == len(set(ids.values())) == min(cardinality, n)
    rng = random.Random(123)
    probes = []
    for _ in range(min(n, 20000)):
        i = rng.randrange(n)
        k = i % cardinality
        val = BNode(ids[k]) if kind == "blank" else Literal(*literal_args(k))
        probes.append((URIRef(f"{ROOT}{i}"), URIRef("urn:p"), val))
    hits, ms = measure(lambda: sum(t in g for t in probes))
    assert hits == len(probes)
    return ms


def worker(kind, mode, shape, count, path):
    import rdflib
    from rdflib import BNode, Graph, Literal
    from rdflib.plugins.parsers import ntriples as nt

    assert (
        Path(rdflib.__file__).resolve().parents[1]
        == Path(os.environ["PYTHONPATH"]).resolve()
    )
    cls = Literal if kind == "literal" else BNode
    assert issubclass(cls, str) == (mode not in ("value", "intern", "bounded-value"))
    Graph().parse(data='_:b <urn:p> "chat"@fr .', format="nt")
    is_graph = shape.startswith("graph")
    cardinality = 1024 if shape.endswith("repeated") else count
    gc.collect()
    start = resident()
    make, poolsize = factory(kind, mode, is_graph)
    if is_graph:
        name = "Literal" if kind == "literal" else "bNode"
        setattr(nt, name, make)
        try:
            held, build = measure(lambda: Graph().parse(source=path, format="nt"))
        finally:
            setattr(nt, name, cls)
    elif shape == "list-fresh":
        # Anonymous creation must never be memoised.
        held, build = measure(lambda: [cls() for _ in range(count)])
    elif kind == "literal":
        held, build = measure(
            lambda: [
                make(f"Local label {i % cardinality:08d}", "fr", None)
                for i in range(count)
            ]
        )
    else:
        held, build = measure(
            lambda: [make(f"N{i % cardinality:032d}") for i in range(count)]
        )
    assert len(held) == count
    gc.collect()
    row = {
        "kind": kind,
        "mode": mode,
        "shape": shape,
        "n": count,
        "build_ms": build,
        "live_mib": resident() - start,
        "live_pool": poolsize(),
    }
    if is_graph:
        row["lookup_ms"] = graph_checks(held, kind, cardinality, count)
    else:
        first, row["hash1_ms"] = measure(lambda: sum(map(hash, held)))
        second, row["hash2_ms"] = measure(lambda: sum(map(hash, held)))
        assert first == second
        assert len(set(held)) == min(cardinality, count)
    held = None
    gc.collect()
    row["pool_after_drop"] = poolsize()
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--terms", type=int, default=1_000_000)
    parser.add_argument("--triples", type=int, default=100_000)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--worker", nargs=5)
    args = parser.parse_args()
    if not __debug__ or sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise SystemExit("Use a GIL build with assertions enabled")
    if args.worker:
        kind, mode, shape, n, path = args.worker
        print(json.dumps(worker(kind, mode, shape, int(n), path)))
        return
    print(
        json.dumps(
            {
                "python": sys.version,
                "platform": platform.platform(),
                "jobs": args.jobs,
                "capacity": CAP,
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        matrix = []
        for kind in KINDS:
            for shape in SHAPES:
                if shape.startswith("graph"):
                    source(tmp / (kind + shape + ".nt"), kind, shape, args.triples)
            for mode in MODES:
                prepare(tmp, kind, mode)
                matrix.extend((kind, mode, s) for s in SHAPES)
                if kind == "blank" and mode in ("current", "value"):
                    matrix.append((kind, mode, "list-fresh"))

        def run(job):
            kind, mode, shape, trial = job
            n = args.triples if shape.startswith("graph") else args.terms
            path = tmp / (kind + shape + ".nt")
            env = {
                **os.environ,
                "PYTHONPATH": str(tmp / (kind + "-" + mode)),
                "PYTHONHASHSEED": str(70 + trial),
            }
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    __file__,
                    "--worker",
                    kind,
                    mode,
                    shape,
                    str(n),
                    str(path),
                ],
                env=env,
                text=True,
            )
            return {"trial": trial, **json.loads(result)}

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for trial in range(1, args.repeat + 1):
                jobs = [(*item, trial) for item in matrix]
                random.Random(300 + trial).shuffle(jobs)
                for row in pool.map(run, jobs):
                    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
