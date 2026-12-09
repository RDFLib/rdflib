"""Throwaway comparison. Run python -m reviews.lookup_trials from the prototype checkout.

The local HTTP fixtures require permission to bind a loopback socket.
The strict trial intentionally reports failing cases. Each run gets a fresh
archive of the unmodified baseline, with no EARL writes in the worktree.
"""

import ast
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

CASES = """rdflib/graph.py rdflib/resource.py rdflib/collection.py test/test_graph/test_graph.py test/test_graph/test_graph_items.py test/test_graph/test_graph_generators.py test/test_graph/test_graph_cbd.py test/test_graph/test_container.py test/test_misc/test_collection.py test/test_misc/test_resource.py test/test_extras/test_shacl_extras.py test/test_serializers/test_serializer_turtle.py test/jsonld/test_shared_list_cells.py test/test_sparql/test_functions.py""".split()


def allow_missing(root):
    for path in (root / "rdflib").rglob("*.py"):
        if path.name == "resource.py":
            continue
        src = path.read_bytes()
        lines = src.splitlines(keepends=True)
        calls = [
            n
            for n in ast.walk(ast.parse(src))
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "value"
        ]
        if not calls:
            continue
        for call in sorted(
            calls, key=lambda n: (n.end_lineno, n.end_col_offset), reverse=True
        ):
            row = call.end_lineno - 1
            col = call.end_col_offset - 1
            lines[row] = lines[row][:col] + b", default=None" + lines[row][col:]
        print(path, len(calls))
        path.write_bytes(b"".join(lines))


def run(mode):
    with tempfile.TemporaryDirectory(prefix="lookup-trial-") as tmp:
        root = Path(tmp)
        archive = root / "base.tar"
        subprocess.run(
            ["git", "archive", "--output", str(archive), "3b32b155"], check=True
        )
        with tarfile.open(archive) as tree:
            tree.extractall(root, filter="data")
        (root / "reviews").mkdir()
        shutil.copy(Path(__file__).with_name("lookup_prototype.py"), root / "reviews")
        if mode == "migrated":
            allow_missing(root)
        plugin = [] if mode == "baseline" else ["-p", "reviews.lookup_prototype"]
        result = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "--tb=short", "-q", *plugin, *CASES],
            env={**os.environ, "PYTHONPATH": tmp},
            cwd=root,
            capture_output=True,
            text=True,
        )
        print(
            mode,
            result.stdout.strip().splitlines()[-1:] or result.stderr[-500:],
            flush=True,
        )
        if result.returncode:
            print(
                "NoResultError reports",
                result.stdout.count("E   reviews.lookup_prototype.NoResultError:")
                + result.stdout.count("UNEXPECTED EXCEPTION: NoResultError("),
            )
            if mode != "strict" or result.returncode != 1:
                raise SystemExit(result.stderr or result.stdout[-1500:])


if __name__ == "__main__":
    for scenario in ("baseline", "strict", "migrated"):
        run(scenario)
