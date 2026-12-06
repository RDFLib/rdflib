"""Interleave blank nodes across three graph names, with repeated and unique literals."""

import gc
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from compare_terms import INT, measure, resident
from variants import CAP, prepare

MATRIX = (
    ("both", "current"),
    ("literal", "value"),
    ("blank", "value"),
    ("both", "value"),
    ("literal", "bounded"),
    ("blank", "bounded"),
    ("both", "bounded"),
    ("both", "bounded-value"),
)
N = 578073


def make(path, n):
    with path.open("w", encoding="utf8") as stream:
        for i in range(n):
            j = i // 6
            k = i % 6
            text = (
                f'"Label {j % 512}"@en',
                f'"Label {j % 512}"@fr',
                f'"{j % 512}"^^<{INT}>',
                f'"{j % 512}"',
                f'"Record {j}"@en',
                f'"{j + 1000000}"^^<{INT}>',
            )[k]
            stream.write(f"_:b{j} <urn:property:{k}> {text} <urn:graph:{i % 3}> .\n")


def run(kind, mode, path, n):
    import rdflib
    from rdflib import Dataset, Literal, URIRef
    from rdflib.plugins.parsers import ntriples as nt

    assert Path(rdflib.__file__).resolve().parents[1] == Path(os.environ["PYTHONPATH"])
    Dataset().parse(data='_:a <urn:p> "book"@en <urn:g> .', format="nquads")
    gc.collect()
    base = resident()
    scope = {}
    cache = mode.startswith("bounded") and kind != "blank"
    if cache:
        nt.Literal = lru_cache(maxsize=CAP)(Literal)
    try:
        ds, ms = measure(
            lambda: Dataset().parse(source=path, format="nquads", bnode_context=scope)
        )
        stats = nt.Literal.cache_info()._asdict() if cache else {}
    finally:
        nt.Literal = Literal
    # Keep the explicit label map until all memberships are verified, then drop it.
    assert (
        len(ds) == n
        and len(scope) == (n + 5) // 6
        and len(set(scope.values())) == len(scope)
    )
    assert not ds.default_graph
    views = [ds.get_context(URIRef(f"urn:graph:{k}")) for k in range(3)]
    props = [URIRef(f"urn:property:{k}") for k in range(6)]
    for j in range(len(scope)):
        s = scope[f"b{j}"]
        objects = (
            Literal(f"Label {j % 512}", lang="en"),
            Literal(f"Label {j % 512}", lang="fr"),
            Literal(str(j % 512), datatype=INT),
            Literal(str(j % 512)),
            Literal(f"Record {j}", lang="en"),
            Literal(str(j + 1000000), datatype=INT),
        )
        for k, obj in enumerate(objects):
            if 6 * j + k < n:
                assert (s, props[k], obj) in views[k % 3]
    scope.clear()
    gc.collect()
    print(
        json.dumps(
            {
                "kind": kind,
                "mode": mode,
                "n": n,
                "build_ms": ms,
                "live_mib": resident() - base,
                **stats,
            }
        )
    )


def main():
    if len(sys.argv) > 2:
        run(*sys.argv[1:4], int(sys.argv[4]))
        return
    smoke = "--smoke" in sys.argv
    n = 1203 if smoke else N
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        path = temp / "fixture.nq"
        make(path, n)
        for kind, mode in MATRIX:
            prepare(temp, kind, mode)

        def child(arg):
            trial, kind, mode = arg
            env = {
                **os.environ,
                "PYTHONPATH": str(temp / (kind + "-" + mode)),
                "PYTHONHASHSEED": str(70 + trial),
            }
            result = subprocess.check_output(
                [sys.executable, "-B", __file__, kind, mode, str(path), str(n)],
                env=env,
                text=True,
            )
            return {"trial": trial, **json.loads(result)}

        with ThreadPoolExecutor(max_workers=3) as pool:
            for trial in range(1, 2 if smoke else 4):
                order = MATRIX[2 * trial :] + MATRIX[: 2 * trial]
                for result in pool.map(child, [(trial, *pair) for pair in order]):
                    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
