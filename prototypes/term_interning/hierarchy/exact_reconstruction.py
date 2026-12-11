"""Exercise real BerkeleyDB files written by installed RDFLib 7 releases."""

import argparse
import io
import json
import os
import pickle
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def worker(mode, root, directory, expected_version):
    import rdflib
    from berkeleydb import db
    from rdflib import XSD, Graph, Literal, URIRef
    from rdflib.store import VALID_STORE

    assert Path(rdflib.__file__).resolve().parents[1] == root
    assert rdflib.NORMALIZE_LITERALS
    if mode == "write":
        assert rdflib.__version__ == expected_version
    else:
        assert not issubclass(Literal, str)

    def number(text):
        return Literal(text, datatype=XSD.integer, normalize=False)

    assert str(Literal("01", datatype=XSD.integer)) == "1"
    s, p, name = map(
        URIRef,
        ("https://example.org/s", "https://example.org/p", "https://example.org/g"),
    )
    g = Graph("BerkeleyDB", identifier=name, bind_namespaces="none")
    assert g.open(str(directory / "db"), create=mode == "write") == VALID_STORE
    terms = [number("01"), number("1")]
    keys = [g.store.node_pickler.dumps(term).hex() for term in terms]
    assert keys[0] != keys[1]
    archive = directory / "v7.json"
    samples = [
        *terms,
        Literal("abc"),
        Literal("chat", lang="FR"),
        Literal("test", datatype=URIRef("https://example.org/custom")),
    ]
    try:
        if mode == "write":
            for term in terms:
                g.add((s, p, term))
            # 7.1.4 has a cursor bug in graph length on this binding.
            if expected_version != "7.1.4":
                assert len(g) == 2
            assert all((s, p, term) in g for term in terms)
            pickles = [
                [pickle.dumps(term, protocol=i).hex() for i in range(6)]
                for term in samples
            ]
            archive.write_text(json.dumps({"keys": keys, "pickles": pickles}))
            return {
                "release": rdflib.__version__,
                "protocol": pickle.DEFAULT_PROTOCOL,
                "db": db.version(),
            }

        records = json.loads(archive.read_text())
        assert keys == records["keys"]
        expected = {"01", "1"}
        if mode.startswith("after-"):
            expected.remove(mode.removeprefix("after-"))
        rows = list(g.objects(s, p))
        forms = sorted(str(obj) for obj in rows)
        assert all(
            isinstance(obj, Literal)
            and obj.datatype == XSD.integer
            and obj.toPython() == 1
            for obj in rows
        )
        assert all(((s, p, term) in g) == (str(term) in expected) for term in terms)
        assert (s, p, number("001")) not in g
        assert len(g) == len(expected)
        if mode == "baseline":
            assert forms == ["1", "1"]
            return forms
        assert forms == sorted(expected)
        assert len(set(rows)) == len(expected)
        for term in terms:
            assert list(g.triples((s, p, term))) == (
                [(s, p, term)] if str(term) in expected else []
            )
        if mode.startswith("delete-"):
            g.remove((s, p, number(mode.removeprefix("delete-"))))
        if mode == "exact":
            from rdflib.term import _restore_literal_v1

            class LegacyTermReader(pickle.Unpickler):
                def find_class(self, module, name):
                    if (module, name) == ("rdflib.term", "Literal"):
                        return _restore_literal_v1
                    return super().find_class(module, name)

            ordinary_exact = legacy_exact = new_exact = 0
            for term, group in zip(samples, records["pickles"], strict=True):
                for protocol, record in enumerate(group):
                    data = bytes.fromhex(record)
                    ordinary_exact += pickle.loads(data) == term
                    restored = LegacyTermReader(io.BytesIO(data)).load()
                    assert restored == term
                    assert restored.language == term.language
                    assert (restored.toPython(), restored.ill_typed) == (
                        term.toPython(),
                        term.ill_typed,
                    )
                    legacy_exact += 1
                    assert pickle.loads(pickle.dumps(term, protocol=protocol)) == term
                    new_exact += 1
            return {
                "scan": forms,
                "v7_standard": ordinary_exact,
                "v7_scoped": legacy_exact,
                "v8_standard": new_exact,
            }
        return forms
    finally:
        g.close()


def run(args):
    def invoke(mode, root, directory, version):
        root = root.resolve()
        environment = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(map(str, [root, args.binding.resolve()])),
        )
        result = subprocess.check_output(
            [
                sys.executable,
                "-B",
                __file__,
                "worker",
                mode,
                str(root),
                str(directory),
                version,
            ],
            env=environment,
            cwd=directory,
            text=True,
        )
        return json.loads(result)

    with tempfile.TemporaryDirectory() as scratch:
        for spec in args.v7:
            version, installed = spec.split("=", 1)
            directory = Path(scratch) / version
            directory.mkdir()
            result = {"writer": invoke("write", Path(installed), directory, version)}
            # Each reader opens a fresh copy of the closed original.
            for mode, root in [("baseline", args.baseline), ("exact", args.candidate)]:
                clone = shutil.copytree(
                    directory, directory.with_name(version + "-" + mode)
                )
                result[mode] = invoke(mode, root, clone, version)
            for spelling in ("01", "1"):
                clone = shutil.copytree(
                    directory, directory.with_name(version + "-" + spelling)
                )
                invoke("delete-" + spelling, args.candidate, clone, version)
                result["after deleting " + spelling] = invoke(
                    "after-" + spelling, args.candidate, clone, version
                )
            print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        print(
            json.dumps(
                worker(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5])
            )
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for option in ("baseline", "candidate", "binding"):
            parser.add_argument("--" + option, type=Path, required=True)
        parser.add_argument(
            "--v7", action="append", required=True, metavar="VERSION=DIR"
        )
        run(parser.parse_args())
