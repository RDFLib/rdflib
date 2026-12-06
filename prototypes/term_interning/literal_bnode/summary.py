"""Rebuild the offline report from three independent trials per variant."""

import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from mixed_quads import MATRIX
from variants import MODES

measurements = ("live_mib", "build_ms", "hash1_ms", "hash2_ms", "lookup_ms")
groups = defaultdict(list)
for name, count in (("terms", 174), ("mixed", 24), ("shapes", 24)):
    rows = [json.loads(line) for line in Path(name + ".jsonl").read_text().splitlines()]
    if name == "terms":
        assert rows.pop(0)["capacity"] == 4096
    assert len(rows) == count
    for row in rows:
        kind, mode = row.get("kind", "literal"), row["mode"]
        key = "mixed" if name == "mixed" else kind + "-" + row["shape"]
        variant = kind + "-" + mode if name == "mixed" else mode
        groups[key, variant].append(row)
        if mode == "weak":
            assert row["pool_after_drop"] == 0

data = {}
for key in sorted({k for k, _ in groups}):
    data[key] = {}
    modes = [k + "-" + m for k, m in MATRIX] if key == "mixed" else MODES
    for variant in modes:
        runs = groups.get((key, variant))
        if not runs:
            continue
        assert sorted(row["trial"] for row in runs) == [1, 2, 3]
        assert len({r["n"] for r in runs}) == 1
        data[key][variant] = {
            m: round(median(row[m] for row in runs), 4)
            for m in measurements
            if m in runs[0]
        }
        print(key, variant, *(round(x, 1) for x in data[key][variant].values()))
assert sum(map(len, data.values())) == len(groups) == 74
report = Path("report.html")
html, n = re.subn(
    r"(?m)^const data=.*?;$",
    "const data=" + json.dumps(data, separators=(",", ":")) + ";",
    report.read_text(),
)
assert n == 1
report.write_text(html)
