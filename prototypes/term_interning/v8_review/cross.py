"""Isolate the change in pickle protocol across a real interpreter upgrade."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from upgrade import HERE, prepare

deps = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    source = base / "source"
    source.mkdir()
    old = deps / "7.6.0"
    candidate = base / "candidate"
    prepare(candidate, 8, False)

    def run(mode, root, py=sys.executable, db="db", existing=None):
        path = (
            source
            if mode == "create"
            else (existing or shutil.copytree(source, base / mode))
        )
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [root, deps / db])))
        return json.loads(
            subprocess.check_output(
                [py, "-B", HERE / "upgrade.py", "worker", path, mode, root],
                cwd=base,
                env=env,
            )
        )

    results = {
        "created": run("create", old, sys.argv[2], "db313"),
        "same_release": run("baseline", old),
        "candidate": run("exact", candidate),
        "pinned": run("pinned", candidate),
    }
    # Simulate the dangerous case on a fourth, disposable clone only.
    results["mixed_write"] = run("append", candidate)
    results["mixed_p4"] = run("pinned", candidate, existing=base / "append")
    results["mixed_p5"] = run("exact", candidate, existing=base / "append")
    assert results["same_release"]["count"] == 0 and results["pinned"]["count"] == 7
    assert [results[m]["count"] for m in ["mixed_p4", "mixed_p5"]] == [7, 2]
    print(json.dumps(results, indent=2))
