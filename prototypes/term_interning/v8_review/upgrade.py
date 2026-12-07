"""Only open trusted, disposable databases created by this invocation."""

import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rdf12"))
from migration import prepare  # noqa: E402


def worker(path, mode, root):
    import rdflib
    from rdflib import XSD, BNode, Graph, Literal
    from rdflib.plugins.stores.berkeleydb import BerkeleyDB

    assert Path(rdflib.__file__).resolve().parents[1] == root
    iri = rdflib.IRI if root.name in ("candidate", "mixed") else rdflib.URIRef
    import pickle

    if mode == "pinned":
        rdflib.store.Pickler = lambda stream: pickle.Pickler(stream, protocol=4)
    db = BerkeleyDB()
    if mode in {"exact", "append", "export", "pinned"}:
        # Override only reconstruction of registered legacy L records.
        db.node_pickler._objects["L"] = lambda text, lang=None, datatype=None: Literal(
            text, lang=lang, datatype=datatype, normalize=False
        )
    db.open(str(path), create=mode == "create")

    def graph(label):
        return Graph(store=db, identifier=iri("urn:" + label), bind_namespaces="none")

    a, b, empty = map(graph, ["a", "b", "empty"])
    s, p, shared = iri("urn:s"), iri("urn:p"), BNode("shared")

    def number(text):
        return Literal(text, datatype=XSD.integer, normalize=False)

    values = [
        number("01"),
        number("1"),
        Literal("a"),
        Literal("a", datatype=XSD.string),
        Literal("chat", lang="FR"),
        Literal("chat", lang="fr"),
        shared,
    ]
    if mode == "create":
        for value in values:
            a.add((s, p, value))
        b.add((s, p, shared))
        db.add_graph(empty)
    if mode == "append":
        a.add((s, p, number("002")))
        a.add((s, p, iri("urn:new")))

    def fields(t):
        if isinstance(t, Literal):
            return [
                "L",
                str(t),
                str(t.datatype) if t.datatype else None,
                t.language,
                None,
            ]
        return ["B" if isinstance(t, BNode) else "I", str(t)]

    if root.name == "7.1.4":
        try:
            list(a)
        except TypeError as exc:
            assert "builtin_function_or_method" in str(exc)
            print(
                json.dumps(
                    {
                        "scan_error": str(exc),
                        "matches": [
                            (s, p, v) in a
                            for v in values + [number("002"), iri("urn:new")]
                        ],
                    }
                )
            )
            db.close()
            return
    rows = list(a)
    if mode == "export":
        data = sorted(
            [
                [fields(g.identifier), [list(map(fields, t)) for t in g]]
                for g in db.contexts()
            ]
        )
    else:
        data = {
            "python": sys.version.split()[0],
            "protocol": db._dumps(s)[1],
            "literal_str": issubclass(Literal, str),
            "version": rdflib.__version__,
            "count": len(a),
            "distinct": len(set(rows)),
            "numbers": sorted(
                str(o)
                for _, _, o in rows
                if getattr(o, "datatype", None) == XSD.integer
            ),
            "matches": [
                (s, p, v) in a for v in values + [number("002"), iri("urn:new")]
            ],
            "shared": (s, p, shared) in a and (s, p, shared) in b,
            "graphs": sorted(str(g.identifier) for g in db.contexts()),
            "language_keys_equal": db._dumps(values[4]) == db._dumps(values[5]),
            "language_equal": values[4] == values[5],
            "same_term": bool(
                a.query(
                    'ASK { <urn:s> <urn:p> ?x FILTER(sameTerm(?x, "01"^^<http://www.w3.org/2001/XMLSchema#integer>)) }'
                )
            ),
            "spelled_01": bool(
                a.query('ASK { <urn:s> <urn:p> ?x FILTER(str(?x)="01") }')
            ),
        }
    db.close()
    print(json.dumps(data))


def run(deps, directory, version):
    root = directory / version
    root.mkdir()
    source = root / "source"
    source.mkdir()
    old, candidate = deps / version, directory / "candidate"

    def invoke(mode, code, db):
        env = dict(
            os.environ, PYTHONPATH=os.pathsep.join(map(str, [code, deps / "db"]))
        )
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-B", __file__, "worker", str(db), mode, str(code)],
                cwd=root,
                env=env,
            )
        )

    results = {"create": invoke("create", old, source)}
    for mode in ["baseline", "rename", "exact", "append", "export"]:
        db = root / mode
        shutil.copytree(source, db)
        results[mode] = invoke(mode, old if mode == "baseline" else candidate, db)
        if mode == "append":
            results["rollback_reader"] = invoke("rollback", old, db)
            results["reopen_exact"] = invoke("exact", candidate, db)
    mixed = directory / "mixed"
    clone = shutil.copytree(source, root / "mixed")
    results["mixed_append"] = invoke("append", mixed, clone)
    results["mixed_rollback"] = invoke("rollback", old, clone)
    results["mixed_reopen"] = invoke("exact", mixed, clone)
    assert results["mixed_reopen"]["numbers"] == ["002", "01", "1"]
    assert all(results["mixed_rollback"]["matches"])
    assert not results["mixed_reopen"]["literal_str"]
    results["source_again"] = invoke(
        "baseline", old, shutil.copytree(source, root / "verify")
    )
    assert results["source_again"] == results["baseline"]
    assert results["reopen_exact"]["numbers"] == ["002", "01", "1"]
    assert all(results["rollback_reader"]["matches"])
    return results


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        deps = Path(sys.argv[1]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            prepare(directory / "candidate", 8, False)
            mixed = shutil.copytree(directory / "candidate", directory / "mixed")
            patch = (HERE.parent / "hierarchy" / "refined.patch").read_text()
            lines = [
                x
                if "# type error:" in x or "IRI function only accepts" in x
                else x.replace("URIRef", "IRI")
                for x in patch.splitlines(True)
            ]
            subprocess.run(
                ["git", "apply", "-"],
                input="".join(lines).encode(),
                cwd=mixed,
                check=True,
            )
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                versions = ["7.1.4", "7.4.0", "7.6.0"]
                print(
                    json.dumps(
                        dict(
                            zip(
                                versions,
                                pool.map(lambda v: run(deps, directory, v), versions),
                            )
                        ),
                        indent=2,
                    )
                )
