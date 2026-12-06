"""A synthetic three-graph stress case at the scale of RDFLib issue 2972."""

import gc
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from bench import ROOT, nt, resident, timed

from rdflib import Dataset, Literal, URIRef

N = 578073


def row(i):
    s = f"{ROOT}record/{i // 6}"
    p = f"{ROOT}property/{i % 6}"
    name = f"{ROOT}graph/{(i // 6) % 3}"
    o = f"{ROOT}item/{i % 2048}" if i % 6 < 4 else None
    return s, p, o, name


def fixture(path):
    with path.open("w", encoding="ascii") as stream:
        for i in range(N):
            s, p, o, name = row(i)
            obj = f"<{o}>" if o else f'"Label {i}"@en'
            stream.write(f"<{s}> <{p}> {obj} <{name}> .\n")


def run(path, size):
    Dataset().parse(data="<urn:s> <urn:p> <urn:o> <urn:g> .", format="nquads")
    gc.collect()
    base = resident()
    nt.URI = lru_cache(maxsize=size)(URIRef) if size else URIRef
    try:
        ds, ms = timed(lambda: Dataset().parse(source=path, format="nquads"))
        info = nt.URI.cache_info()._asdict() if size else {}
    finally:
        nt.URI = URIRef
    gc.collect()
    delta = resident() - base
    assert len(ds) == N and not ds.default_graph
    views = {str(g.identifier): g for g in ds.graphs() if len(g)}
    assert len(views) == 3
    for i in range(N):
        s, p, o, name = row(i)
        obj = URIRef(o) if o else Literal(f"Label {i}", lang="en")
        assert (URIRef(s), URIRef(p), obj) in views[name]
    print(json.dumps(dict(size=size, build_ms=ms, live_mib=delta, **info)))


def main():
    if len(sys.argv) > 1:
        run(sys.argv[1], int(sys.argv[2]))
        return
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "catalogue.nq"
        fixture(path)

        def child(pair):
            trial, size = pair
            result = subprocess.check_output(
                [sys.executable, "-B", __file__, str(path), str(size)],
                env={**os.environ, "PYTHONHASHSEED": str(70 + trial)},
                text=True,
            )
            return dict(
                trial=trial, n=N, source_bytes=path.stat().st_size, **json.loads(result)
            )

        # Rotate to avoid always timing the same capacity first.
        with ThreadPoolExecutor(max_workers=2) as pool:
            for trial, order in enumerate(
                [(0, 64, 4096), (4096, 0, 64), (64, 4096, 0)], start=1
            ):
                for row_data in pool.map(child, [(trial, k) for k in order]):
                    print(json.dumps(row_data), flush=True)


if __name__ == "__main__":
    main()
