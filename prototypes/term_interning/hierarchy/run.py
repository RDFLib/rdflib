"""Reproduce the hierarchy experiment in disposable copies of pinned Git trees."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
base = "3b32b155e914cab24879b6a2ffc5bb58147fcf25"
drafts = {
    "direction": (
        "b26e28ed42281047ef6b1f4542a1f3a570f99066",
        "test/test_literal/test_direction.py",
    ),
    "triple": (
        "68621769322590bab86890998fe6761e71728526",
        "test/test_term/test_triple_term.py",
    ),
}


def checkout(root, rev, paths, patch):
    root.mkdir()
    data = subprocess.check_output(["git", "archive", rev, *paths])
    subprocess.run(["tar", "-xf", "-"], input=data, cwd=root, check=True)
    if patch:
        subprocess.run(
            ["git", "apply", here / (patch + ".patch")], cwd=root, check=True
        )


def python(root, *args, extras=None, seed=71, check=True):
    path = str(root)
    if extras:
        path += os.pathsep + str(extras.resolve())
    run = subprocess.run(
        [sys.executable, "-B", *args],
        cwd=root,
        env={**os.environ, "PYTHONPATH": path, "PYTHONHASHSEED": str(seed)},
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode not in ((0,) if check else (0, 1)):
        raise RuntimeError(run.stdout[-1500:] + run.stderr[-1500:])
    return run.stdout.strip()


def suite(root, *paths):
    log = python(
        root,
        "-m",
        "pytest",
        "-q",
        "--disable-warnings",
        "--tb=short",
        "--continue-on-collection-errors",
        "-m",
        "not webtest and not testcontainer",
        *paths,
        check=False,
    ).splitlines()
    if not log or not any(k in log[-1] for k in ("passed", "collected", "error")):
        raise RuntimeError(log[-10:])
    return {
        "summary": log[-1],
        "failures": [s for s in log if s.startswith(("FAILED ", "ERROR "))],
    }


def typing(root, *args):
    log = python(root, "-m", "mypy", "--no-pretty", *args, check=False).splitlines()
    return {"summary": log[-1], "diagnostics": [s for s in log if "error:" in s]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extras", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--drafts", action="store_true")
    parser.add_argument("--cost", action="store_true")
    args = parser.parse_args()
    report = {"python": sys.version.split()[0], "base": base}
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        for name in ("stock", "refined", "uniform"):
            root = tmp / name
            checkout(
                root,
                base,
                [
                    "rdflib",
                    "test",
                    "examples",
                    "docs",
                    "devtools",
                    "test_reports",
                    "pyproject.toml",
                    "README.md",
                    "CHANGELOG.md",
                    "mkdocs.yml",
                    "LICENSE",
                ],
                None if name == "stock" else name,
            )
            item = report[name] = {}
            item["probe"] = json.loads(
                python(root, here / "probe.py", root, extras=args.extras)
            )
            if item["probe"]["adapted_store"] is not True:
                raise RuntimeError(item["probe"]["adapted_store"])
            item["persistence"] = json.loads(
                python(root, here / "persistence.py", root)
            )
            if args.full:
                item["library"] = typing(root, "rdflib")
                if name != "uniform":
                    item["repository"] = typing(root)
                    item["tests"] = suite(root, "test", "rdflib")
                else:
                    item["collection"] = suite(root, "--collect-only", "test", "rdflib")
        if args.cost:
            report["cost"] = []
            for seed in (71, 72, 73):
                for name in ("stock", "refined"):
                    root = tmp / name
                    report["cost"].append(
                        {
                            "seed": seed,
                            "variant": name,
                            **json.loads(
                                python(root, here / "cost.py", root, seed=seed)
                            ),
                        }
                    )
        if args.drafts:
            for name, (rev, test) in drafts.items():
                for mode in ("base", "mixed"):
                    key = name + "-" + mode
                    root = tmp / key
                    checkout(
                        root, rev, ["rdflib", test], None if mode == "base" else name
                    )
                    report[key] = {"commit": rev, "tests": suite(root, test)}
                    if name == "triple":
                        shutil.copyfile(here / "contract.py", root / "contract.py")
                        report[key]["classes"] = json.loads(python(root, "contract.py"))
                        report[key]["intentional_type_errors"] = typing(
                            root, "--follow-imports=silent", "contract.py"
                        )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
