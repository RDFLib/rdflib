"""Compare one million distinct labels after protecting the term slots."""

import gc
import json
import sys
import time
from pathlib import Path

import rdflib
from rdflib import Literal

assert Path(rdflib.__file__).resolve().parents[1] == Path(sys.argv[1]).resolve()


def memory():
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if line.startswith("Private_Dirty:"):
            return int(line.split()[1]) / 1024
    raise RuntimeError("Linux /proc required")


gc.collect()
base = memory()
start = time.process_time()
labels = [Literal(f"Local label {i:08d}", "fr", None) for i in range(1_000_000)]
build = time.process_time() - start
gc.collect()
live = memory() - base
first = sum(map(hash, labels))
start = time.process_time()
second = sum(map(hash, labels))
elapsed = time.process_time() - start
assert first == second and len(set(labels)) == len(labels)
print(
    json.dumps(
        {
            "build_ms": round(build * 1000, 1),
            "hash_ms": round(elapsed * 1000, 1),
            "live_mib": round(live, 2),
        }
    )
)
