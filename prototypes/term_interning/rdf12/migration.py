"""Exercise the rename alone against stock RDFLib in disposable source trees."""

import ast
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tokenize
from pathlib import Path

BASE = "3b32b155e914cab24879b6a2ffc5bb58147fcf25"
BRIDGE = """
from typing import TYPE_CHECKING as _typing
if _typing:
    URIRef = IRI
else:
    def __getattr__(name):
        if name == "URIRef":
            import warnings as _warnings
            _warnings.warn("URIRef is deprecated in v8. Use IRI before v9.", DeprecationWarning, stacklevel=2)
            return IRI
        raise AttributeError(name)
"""


def prepare(root, version, full):
    root.mkdir()
    paths = ["rdflib"]
    if full:
        paths.extend(
            [
                "test",
                "examples",
                "test_reports",
                "devtools",
                "docs",
                "pyproject.toml",
                "README.md",
                "LICENSE",
                "CHANGELOG.md",
                "mkdocs.yml",
            ]
        )
    subprocess.run(
        ["tar", "-xf", "-"],
        cwd=root,
        input=subprocess.check_output(["git", "archive", BASE, *paths]),
        check=True,
    )
    files = uses = 0
    if version == 0:
        return files, uses
    for f in (root / "rdflib").rglob("*.py"):
        s = f.read_text()
        if "URIRef" not in s:
            continue
        tokens = list(tokenize.generate_tokens(io.StringIO(s).readline))
        count = sum(t.type == tokenize.NAME and t.string == "URIRef" for t in tokens)
        if count:
            files += 1
            uses += count
        if "--mechanical" not in sys.argv:
            # Rewrite library docstrings, including their executable examples.
            doclines = {
                node.body[0].lineno
                for node in ast.walk(ast.parse(s))
                if isinstance(
                    node,
                    (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                )
                and ast.get_docstring(node) is not None
            }
            tokens = [
                t._replace(string=re.sub(r"\bURIRef\b", "IRI", t.string))
                if t.type == tokenize.STRING and t.start[0] in doclines
                else t
                for t in tokens
            ]
        src = tokenize.untokenize(
            t._replace(string="IRI")
            if t.type == tokenize.NAME and t.string == "URIRef"
            else t
            for t in tokens
        )
        if "--mechanical" not in sys.argv:
            if f.name == "_SH.py":
                src = s.replace("URIRef", "_IRI").replace(
                    "import _IRI", "import IRI as _IRI"
                )
            if f.name == "term.py":
                src = src.replace('"rdflib.term.URIRef"', '"rdflib.term.IRI"')
        if f.parent == root / "rdflib" and f.name in ("__init__.py", "term.py"):
            src = src.replace(
                '    "URIRef",',
                '    "IRI",\n    "URIRef",' if version == 8 else '    "IRI",',
            )
            if version == 8:
                if f.name == "term.py" and "--mechanical" not in sys.argv:
                    src += BRIDGE.replace(
                        "from typing import TYPE_CHECKING as _typing", ""
                    ).replace("if _typing:", "if TYPE_CHECKING:")
                else:
                    src += BRIDGE
        ast.parse(src)
        f.write_text(src)
    return files, uses


def child(root, version, work):
    import pickle
    import warnings
    from io import BytesIO

    import rdflib
    from rdflib import XSD, BNode, Graph, Literal, Namespace
    from rdflib.store import Store

    assert Path(rdflib.__file__).resolve().parents[1] == root
    cls = rdflib.URIRef if version == 0 else rdflib.IRI
    graph = Graph()
    ex = Namespace("https://example.test/")
    terms = {
        "iri": cls("urn:x"),
        "blank": BNode("a"),
        "lang": Literal("chat", lang="fr"),
        "typed": Literal(7, datatype=XSD.integer),
    }
    codec = Store().node_pickler
    results = {}
    graph.add((ex.s, ex.p, ex.o)).add((ex.o, ex.q, terms["lang"]))
    results["path"] = list(graph.objects(ex.s, ex.p / ex.q)) == [terms["lang"]]
    results["query"] = (
        next(iter(graph.query("SELECT ?s WHERE { ?s <https://example.test/p> ?o }")))[0]
        == ex.s
    )
    results["namespace"] = type(ex.s) is cls
    results["turtle"] = set(
        Graph().parse(data=graph.serialize(format="turtle"), format="turtle")
    ) == set(graph)
    if version != 0:
        for module in ("rdflib", "rdflib.term"):
            with warnings.catch_warnings(record=True) as messages:
                warnings.simplefilter("always", DeprecationWarning)
                try:
                    if module == "rdflib":
                        from rdflib import URIRef as LegacyIRI
                    else:
                        from rdflib.term import URIRef as LegacyIRI
                except ImportError:
                    results[module] = "removed"
                else:
                    results[module] = {
                        "same_class": LegacyIRI is cls,
                        "isinstance": isinstance(ex.s, LegacyIRI),
                        "same_key": {LegacyIRI("urn:x"): 1}[terms["iri"]] == 1,
                        "warned": any(
                            issubclass(w.category, DeprecationWarning) for w in messages
                        ),
                    }

    class LegacyReader(pickle.Unpickler):
        def find_class(self, module, name):
            if (module, name) == ("rdflib.term", "URIRef"):
                return cls
            return super().find_class(module, name)

    for key, obj in terms.items():
        raw = pickle.dumps(obj)
        encoded = codec.dumps(obj)
        path = work / (key + ".pickle")
        store = work / (key + ".store")
        if version == 0:
            path.write_bytes(raw)
            store.write_bytes(encoded)
            continue
        old = path.read_bytes()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                direct = pickle.loads(old) == obj
            except AttributeError:
                direct = False
            results[key] = {
                "same_pickle": raw == old,
                "old_pickle": direct,
                "mapped_reader": LegacyReader(BytesIO(old)).load() == obj,
                "same_store_key": encoded == store.read_bytes(),
                "old_store_key": codec.loads(store.read_bytes()) == obj,
            }
    return results


def main():
    if sys.argv[1:2] == ["--child"]:
        print(json.dumps(child(Path.cwd(), int(sys.argv[2]), Path(sys.argv[3]))))
        return
    full = "--full" in sys.argv
    if "--full" in sys.argv and "--display" in sys.argv:
        raise SystemExit("Run the display check separately from the unedited suite")
    output = {}
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        for v, tag in [(0, "baseline"), (8, "v8"), (9, "v9")]:
            root = work / tag
            files, uses = prepare(root, v, (full or "--display" in sys.argv) and v == 8)
            env = {**os.environ, "PYTHONPATH": str(root), "PYTHONHASHSEED": "71"}
            raw = subprocess.check_output(
                [sys.executable, "-B", Path(__file__).resolve(), "--child", str(v), d],
                cwd=root,
                env=env,
                text=True,
            )
            output[tag] = {"files": files, "tokens": uses, "outcomes": json.loads(raw)}
            if v == 8 and "--display" in sys.argv:
                # Review the three new display strings independently. Never edit
                # the repository's own tests or change their runtime inputs.
                checks = [
                    (
                        "test/test_extras/test_infixowl/test_basic.py",
                        "test_infixowl_serialization",
                        "rdflib.term.URIRef(",
                        "rdflib.term.IRI(",
                    ),
                    (
                        "test/test_literal/test_literal.py",
                        "test_omits_missing_lang",
                        "rdflib.term.URIRef(",
                        "rdflib.term.IRI(",
                    ),
                    (
                        "test/test_namespace/test_namespace.py",
                        "TestNamespacePrefix::test_expand_curie_exception_messages",
                        "not URIRef.",
                        "not IRI.",
                    ),
                ]
                for file, _, old, new in checks:
                    path = root / file
                    src = path.read_text()
                    assert old in src
                    path.write_text(src.replace(old, new))
                run = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "pytest",
                        "--disable-warnings",
                        "-q",
                        # The infixowl case uses the prefix bound by its predecessor.
                        checks[0][0] + "::test_matmul_rmatmul_delimiters",
                        *[file + "::" + case for file, case, _, _ in checks],
                    ],
                    cwd=root,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                if run.returncode:
                    raise RuntimeError(run.stdout[-2500:] + run.stderr[-300:])
                output[tag]["updated_display_only"] = run.stdout.splitlines()[-1]
            if v == 8 and full:
                for name, args in [
                    ("types", ["mypy", "--no-pretty", "rdflib"]),
                    (
                        "suite",
                        [
                            "pytest",
                            "test",
                            "rdflib",
                            "-q",
                            "--tb=short",
                            "--disable-warnings",
                            "--continue-on-collection-errors",
                            "-m",
                            "not webtest and not testcontainer",
                        ],
                    ),
                ]:
                    proc = subprocess.run(
                        [sys.executable, "-B", "-m", *args],
                        cwd=root,
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    lines = proc.stdout.splitlines()
                    if proc.returncode not in (0, 1) or not lines:
                        raise RuntimeError(proc.stdout[-1000:] + proc.stderr[-1000:])
                    output[tag][name] = {
                        "summary": lines[-1],
                        "issues": [
                            re.sub(r"0x[0-9a-f]{8,}", "<address>", s)
                            for s in lines
                            if s.startswith(("FAILED ", "ERROR ")) or ": error:" in s
                        ],
                    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
