"""Compare distinct lexical forms that share or differ from their Python values."""

import gc
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare_terms import INT, measure, resident
from variants import prepare

N = 250_000


def worker(shape):
    import rdflib
    from rdflib import Literal

    assert Path(rdflib.__file__).resolve().parents[1] == Path(os.environ["PYTHONPATH"])
    makers = {
        "plain": lambda i: Literal(f"Label-{i:08d}"),
        "unicode": lambda i: Literal(f"مرحبا بالعالم {i:08d}", lang="ar"),
        "integer": lambda i: Literal(str(1000000 + i), datatype=INT),
        "unknown": lambda i: Literal(f"code-{i:08d}", datatype="urn:app:code"),
    }
    make = makers[shape]
    gc.collect()
    before = resident()
    values, ms = measure(lambda: [make(i) for i in range(N)])
    gc.collect()
    memory = resident() - before
    sample = values[0]
    assert len(set(values)) == N
    print(
        json.dumps(
            {
                "shape": shape,
                "n": N,
                "build_ms": ms,
                "live_mib": memory,
                "type": type(sample.value).__name__,
                "shares_text": getattr(sample, "_text", sample) is sample.value,
            }
        )
    )


def main():
    if len(sys.argv) > 1:
        worker(sys.argv[1])
        return
    with tempfile.TemporaryDirectory() as d:
        roots = {
            mode: prepare(Path(d), "literal", mode) for mode in ("current", "value")
        }

        def execute(job):
            mode, shape, trial = job
            env = {
                **os.environ,
                "PYTHONPATH": str(roots[mode]),
                "PYTHONHASHSEED": str(70 + trial),
            }
            output = subprocess.check_output(
                [sys.executable, "-B", __file__, shape], env=env, text=True
            )
            return {"mode": mode, "trial": trial, **json.loads(output)}

        with ThreadPoolExecutor(max_workers=2) as pool:
            for r in pool.map(
                execute,
                [
                    (m, s, t)
                    for t in (1, 2, 3)
                    for s in ("plain", "unicode", "integer", "unknown")
                    for m in roots
                ],
            ):
                print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main()
