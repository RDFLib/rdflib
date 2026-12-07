"""Exercise the two v8 class renames together in temporary source trees."""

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

from migration import prepare


def paired(root, version, full=False):
    prepare(root, version, full)
    library = root / "rdflib"
    for path in library.rglob("*.py"):
        text = path.read_text()
        if "BNode" not in text:
            continue
        docs = {
            node.body[0].lineno
            for node in ast.walk(ast.parse(text))
            if isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            )
            and ast.get_docstring(node) is not None
        }
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        text = tokenize.untokenize(
            tok._replace(string=re.sub(r"\bBNode\b", "BlankNode", tok.string))
            if tok.type == tokenize.NAME
            or (tok.type == tokenize.STRING and tok.start[0] in docs)
            else tok
            for tok in tokens
        )
        if path.parent == library and path.name in {"term.py", "__init__.py"}:
            text = text.replace('"rdflib.term.BNode"', '"rdflib.term.BlankNode"')
            text = text.replace(
                '    "BNode",',
                '    "BlankNode",\n    "BNode",'
                if version == 8
                else '    "BlankNode",',
            )
            if version == 8:
                text = text.replace(
                    "    URIRef = IRI\n", "    URIRef = IRI\n    BNode = BlankNode\n"
                )
                text = text.replace(
                    '        if name == "URIRef":',
                    """        if name == "BNode":
            import warnings as _warnings
            _warnings.warn("BNode is deprecated in v8. Use BlankNode before v9.", DeprecationWarning, stacklevel=2)
            return BlankNode
        if name == "URIRef":""",
                )
        ast.parse(text)
        path.write_text(text)


def suite(root):
    paired(root, 8, True)
    if "--display" in sys.argv:
        # Only change the old expected text, on a disposable copy.
        for filename, old, new in [
            (
                "test/test_extras/test_infixowl/test_basic.py",
                "rdflib.term.URIRef(",
                "rdflib.term.IRI(",
            ),
            (
                "test/test_literal/test_literal.py",
                "rdflib.term.URIRef(",
                "rdflib.term.IRI(",
            ),
            ("test/test_namespace/test_namespace.py", "not URIRef.", "not IRI."),
            ("test/test_namespace/test_namespace.py", "not BNode.", "not BlankNode."),
        ]:
            path = root / filename
            text = path.read_text()
            assert text.count(old) == 1
            path.write_text(text.replace(old, new))
    env = {**os.environ, "PYTHONPATH": str(root), "PYTHONHASHSEED": "71"}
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
        result = subprocess.run(
            [sys.executable, "-B", "-m", *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        lines = result.stdout.splitlines()
        if result.returncode not in (0, 1) or not lines:
            raise RuntimeError(result.stdout[-1200:] + result.stderr[-600:])
        print(
            json.dumps(
                {
                    name: {
                        "summary": lines[-1],
                        "issues": [
                            line
                            for line in lines
                            if line.startswith(("FAILED ", "ERROR "))
                            or ": error:" in line
                        ],
                    }
                }
            ),
            flush=True,
        )
        if result.returncode:
            print(result.stdout[-18000:], file=sys.stderr)


def worker(root, work, origin):
    import pickle
    import warnings
    from collections import Counter

    import rdflib
    from rdflib import Graph, Literal
    from rdflib.plugins.stores.berkeleydb import BerkeleyDB

    assert Path(rdflib.__file__).resolve().parents[1] == root
    version = root.name
    new = version in ("v8", "v9")
    iri, blank = (
        (rdflib.IRI, rdflib.BlankNode) if new else (rdflib.URIRef, rdflib.BNode)
    )
    if not new:
        assert rdflib.__version__ == version
    node, prop = blank("shared"), iri("urn:p")
    aliases = {"URIRef": iri, "BNode": blank}
    samples = {
        "blank": node,
        "iri": prop,
        "typed": Literal(7),
        "lang": Literal("chat", lang="fr"),
        "quad": (node, prop, node, node),
        "index": {node: (prop, node)},
    }

    def check(name, obj):
        assert obj == samples[name] and type(obj) is type(samples[name]), (
            version,
            name,
            obj,
        )
        if name == "quad":
            assert obj[0] is obj[2] is obj[3] and type(obj[0]) is blank
        if name == "index":
            assert obj[node][1] is next(iter(obj))

    if new:
        for module in [rdflib, rdflib.term]:
            for old, cls in aliases.items():
                assert (
                    getattr(module, cls.__name__) is cls
                    and cls.__name__ in module.__all__
                )
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", DeprecationWarning)
                    try:
                        legacy = getattr(module, old)
                    except AttributeError:
                        assert version == "v9" and old not in module.__all__
                    else:
                        assert (
                            version == "v8" and legacy is cls and old in module.__all__
                        )
                        assert any(w.category is DeprecationWarning for w in caught)
                        assert isinstance(cls("urn:a"), legacy)
                        assert {legacy("urn:a"): 1}[cls("urn:a")] == 1
                        assert pickle.dumps(legacy("urn:a")) == pickle.dumps(
                            cls("urn:a")
                        )
        assert blank() != blank()
        assert (
            type(next(iter(Graph().query("SELECT (BNODE() AS ?b) WHERE {}")))[0])
            is blank
        )

    class Reader(pickle.Unpickler):
        # All data in this experiment is generated locally. This is not a sandbox.
        def find_class(self, module, name):
            if module == "rdflib.term" and name in aliases:
                return aliases[name]
            return super().find_class(module, name)

    db = BerkeleyDB()
    codec = db.node_pickler
    directory = work / version
    directory.mkdir(exist_ok=True)
    path = work / "berkeley"
    path.mkdir(exist_ok=True)
    direct = Counter()
    warning_errors = Counter()
    mapped = Counter()
    reencoded = Counter()
    protocols = range(pickle.HIGHEST_PROTOCOL + 1)
    store_checks = []
    for name, obj in samples.items():
        for protocol in protocols:
            filename = f"{name}.{protocol}"
            raw = pickle.dumps(obj, protocol=protocol)
            (directory / filename).write_bytes(raw)
            check(name, pickle.loads(raw))
            if origin == "create":
                continue
            previous = (work / origin / filename).read_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                try:
                    result = pickle.loads(previous)
                except AttributeError as exc:
                    assert any(
                        n in str(exc) for n in ("BlankNode", "BNode", "URIRef", "IRI")
                    ), exc
                else:
                    check(name, result)
                    direct[name] += 1
            if version == "v8":
                with warnings.catch_warnings():
                    warnings.simplefilter("error", DeprecationWarning)
                    try:
                        check(name, pickle.loads(previous))
                    except DeprecationWarning:
                        warning_errors[name] += 1
            if new:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", DeprecationWarning)
                    value = Reader(io.BytesIO(previous)).load()
                check(name, value)
                mapped[name] += 1
                # Verify that an archive re-saved by v8 will survive alias removal.
                if version == "v8":
                    (directory / ("saved-" + filename)).write_bytes(
                        pickle.dumps(value, protocol=protocol)
                    )
                elif origin.startswith("7."):
                    check(
                        name,
                        pickle.loads(
                            (work / "v8" / ("saved-" + filename)).read_bytes()
                        ),
                    )
                    reencoded[name] += 1
        saved = directory / (name + ".store")
        encoded = codec.dumps(obj)
        saved.write_bytes(encoded)
        check(name, codec.loads(encoded))
        if origin != "create":
            previous = (work / origin / saved.name).read_bytes()
            check(name, codec.loads(previous))
            assert encoded == previous, (version, origin, name)
            store_checks.append(name)
    db.open(str(path), create=origin == "create")
    a = Graph(store=db, identifier=node, bind_namespaces="none")
    b = Graph(store=db, identifier=iri("urn:g"), bind_namespaces="none")
    first = (node, prop, node)
    second = (iri("urn:s"), prop, node)
    extra = (node, iri("urn:added"), blank("new"))
    if origin == "create":
        a.add(first)
        b.add(second)
    assert first in a and second in b
    if version == "v8":
        a.add(extra)
    if origin != "create":
        assert extra in a
    if new:
        assert set(a) == {first, extra} and set(b) == {second}
        assert {g.identifier for g in db.contexts()} == {node, iri("urn:g")}
    db.close()
    return {
        "reader": version,
        "writer": origin,
        "ordinary_passes": {k: direct[k] for k in samples},
        "warnings_as_errors": dict(warning_errors),
        "mapped_passes": dict(mapped),
        "v8_resaved_passes": dict(reencoded),
        "identical_store_keys": store_checks,
        "berkeley_lookups": 2 if origin == "create" else 3,
        "protocols": list(protocols),
        "store_protocol": codec.dumps(node)[1],
    }


def run(deps):
    with tempfile.TemporaryDirectory() as tmp:
        lab = Path(tmp)
        v8, v9 = lab / "v8", lab / "v9"
        paired(v8, 8)
        paired(v9, 9)
        results = {}
        for release in ("7.1.4", "7.4.0", "7.6.0"):
            old = deps / release
            work = lab / ("data-" + release)
            work.mkdir()

            def invoke(root, origin, work=work):
                env = {
                    **os.environ,
                    "PYTHONPATH": os.pathsep.join(map(str, [root, deps / "db"])),
                }
                return json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            "-B",
                            Path(__file__).resolve(),
                            "worker",
                            work,
                            origin,
                        ],
                        cwd=root,
                        env=env,
                    )
                )

            invoke(old, "create")
            results[release] = [
                invoke(v8, release),
                invoke(v9, release),
                invoke(v9, "v8"),
                invoke(old, "v8"),
            ]
            alias, removed, canonical, reverse = results[release]
            n = len(alias["protocols"])
            for row in results[release]:
                for name, count in row["ordinary_passes"].items():
                    expect = n if row in (alias, canonical) or name == "lang" else 0
                    assert count == expect, (row, name)
                assert len(row["identical_store_keys"]) == 6
            for row in (alias, removed, canonical):
                assert sum(row["mapped_passes"].values()) == 6 * n
            assert sum(removed["v8_resaved_passes"].values()) == 6 * n
            assert sum(alias["warnings_as_errors"].values()) == 5 * n
        return {"python": sys.version.split()[0], "runs": results}


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        print(json.dumps(worker(Path.cwd(), Path(sys.argv[2]), sys.argv[3])))
    elif sys.argv[1] == "--full":
        with tempfile.TemporaryDirectory() as tmp:
            suite(Path(tmp) / "src")
    else:
        print(json.dumps(run(Path(sys.argv[1]).resolve()), indent=2))
