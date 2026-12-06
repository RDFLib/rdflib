"""Run a selected offline regression suite in isolated copies. Record failures as evidence."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from port import migrate
from variants import prepare

TESTS = [
    "test/test_literal",
    "test/test_misc/test_bnode_ncname.py",
    "test/test_nt_misc.py",
    "test/test_parsers/test_nquads.py",
    "test/test_serializers/test_serializer_ntriples_canon.py",
    "test/test_graph/test_canonicalization.py",
    "test/test_sparql/test_expressions.py",
    "test/test_sparql/test_functions.py",
    "test/test_sparql/test_operators.py",
    "test/test_sparql/test_result.py",
    "test/test_w3c_spec/test_nt_w3c.py",
    "test/test_w3c_spec/test_nquads_w3c.py",
]


def main():
    repo = Path(find_spec("rdflib").origin).parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        for kind, mode in [
            ("both", "current"),
            ("literal", "value"),
            ("blank", "value"),
            ("literal", "adapted"),
            ("both", "adapted"),
            ("blank", "bounded"),
            ("both", "bounded"),
        ]:
            base = prepare(
                Path(tmp) / f"{kind}-{mode}",
                kind,
                "value" if mode == "adapted" else mode,
            )
            if mode in ("value", "adapted"):
                migrate(base, kind, mode == "adapted")
            if mode == "bounded" and kind == "both":
                # Use a separate cache per parser and preserve the stock Literal class.
                src = base / "rdflib/plugins/parsers/ntriples.py"
                s = src.read_text().replace(
                    "return Literal(lit, lang, dtype)",
                    """if not hasattr(self, "_literal_cache"):
                from functools import lru_cache
                self._literal_cache = lru_cache(maxsize=4096)(Literal)
            return self._literal_cache(lit, lang, dtype)""",
                )
                src.write_text(
                    s.replace(
                        '__slots__ = ("_bnode_ids",',
                        '__slots__ = ("_literal_cache", "_bnode_ids",',
                    )
                )
            shutil.copytree(
                repo / "test",
                base / "test",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            shutil.copyfile(repo / "pyproject.toml", base / "pyproject.toml")
            env = {**os.environ, "PYTHONPATH": str(base), "PYTHONHASHSEED": "71"}
            run = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "pytest",
                    "-q",
                    "--tb=short",
                    "--disable-warnings",
                    "-m",
                    "not webtest",
                    *TESTS,
                ],
                cwd=base,
                check=False,
                env=env,
                capture_output=True,
                text=True,
            )
            if run.returncode not in (0, 1):
                raise RuntimeError(run.stdout[-2000:] + run.stderr[-1000:])
            lines = run.stdout.replace(str(base), "<checkout>").splitlines()
            problems = [s for s in lines if s.startswith(("FAILED ", "ERROR "))]
            if (
                any(s.startswith("ERROR ") for s in problems)
                or "passed" not in lines[-1]
            ):
                raise RuntimeError(run.stdout[-1000:] + run.stderr[-1200:])
            print(
                json.dumps(
                    {
                        "kind": kind,
                        "mode": mode,
                        "summary": lines[-1],
                        "failures": problems,
                        "examples": [s[:200] for s in lines if s.startswith("E ")][:15],
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
