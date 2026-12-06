"""Refresh the self-contained chart from complete raw runs."""

import json
import re
from pathlib import Path
from statistics import median

from bench import MODES, SHAPES

HERE = Path(__file__).resolve().parent


def read(name):
    return [json.loads(line) for line in (HERE / name).read_text().splitlines()]


def summary(rows):
    assert sorted(r["trial"] for r in rows) == [1, 2, 3]
    return {
        key: round(median(r[key] for r in rows), 3)
        for key in ("live_mib", "build_ms", "lookup_ms", "hash1_ms", "hash2_ms")
        if key in rows[0]
    }


def main():
    meta, *runs = read("runs.jsonl")
    assert meta["capacity"] == 4096
    assert len(runs) == len(SHAPES) * len(MODES) * 3
    assert all(
        r["n"] == (1_000_000 if r["shape"].startswith("terms") else 100_000)
        for r in runs
    )
    assert all(r["pool_after_drop"] == 0 for r in runs if r["mode"] == "weak")
    data = {
        s: {
            m: summary([r for r in runs if r["shape"] == s and r["mode"] == m])
            for m in MODES
        }
        for s in SHAPES
    }
    quads = read("quads.jsonl")
    assert len(quads) == 9 and all(r["n"] == 578073 for r in quads)
    data["quads"] = {
        m: summary([r for r in quads if r["size"] == k])
        for m, k in (("current", 0), ("small", 64), ("large", 4096))
    }
    report = HERE / "report.html"
    html, n = re.subn(
        r"(?m)^const data=.*?;$",
        "const data=" + json.dumps(data) + ";",
        report.read_text(),
    )
    assert n == 1
    report.write_text(html)
    for shape, modes in data.items():
        base = modes["current"]
        for key, values in modes.items():
            print(
                shape,
                key,
                " ".join(
                    f"{k} {v:.1f} ({v / base[k] - 1:+.1%})" for k, v in values.items()
                ),
            )


if __name__ == "__main__":
    main()
