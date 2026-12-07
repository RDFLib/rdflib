"""Compare extension policies, import compatibility, and direct uses of old bases."""

import ast
import json
import pickle
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from timeit import repeat

import rdflib
from rdflib import BNode, Graph, Literal, URIRef, Variable
from rdflib.plugins.stores.berkeleydb import BerkeleyDB
from rdflib.term import IdentifiedNode, Identifier, Node

BASES = [Node, Identifier, IdentifiedNode]


class Code(URIRef):
    def label(self):
        return "ref " + str(self)


class Unstable(Code):
    def __hash__(self):
        return 0


def code(text):
    if not text.startswith("urn:"):
        raise ValueError
    return URIRef(text)


def project(x):
    if type(x) is URIRef:
        return x
    if isinstance(x, URIRef) and all(
        getattr(type(x), name) is getattr(URIRef, name)
        for name in ("__eq__", "__ne__", "__hash__", "__str__", "n3", "__reduce__")
    ):
        return URIRef(str.__str__(x))
    raise TypeError


def extension(mode):
    s, p, o = URIRef("urn:s"), URIRef("urn:p"), Literal("v")
    supplied = code("urn:s") if mode == "factory" else Code("urn:s")
    subject = project(supplied) if mode in ("project", "by_kind") else supplied
    g = Graph()
    g.add((subject, p, o))
    result = {
        "dict_hit_before": s in {supplied: o},
        "graph_hit": (s, p, o) in g,
        "ask": bool(g.query('ASK { <urn:s> <urn:p> "v" }')),
        "same_term": bool(
            g.query('ASK { ?s <urn:p> "v" FILTER(sameTerm(?s,<urn:s>)) }')
        ),
        "pickle_equal": pickle.loads(pickle.dumps(subject)) == subject,
        "key_equal": g.store.node_pickler.dumps(subject)
        == g.store.node_pickler.dumps(s),
    }
    g.add((s, p, o))
    result.update(
        memory=len(g), nt_unique=len(set(g.serialize(format="nt").splitlines()))
    )
    with tempfile.TemporaryDirectory() as d:
        db = BerkeleyDB()
        db.open(d, create=True)
        named = Graph(store=db, identifier=URIRef("urn:g"))
        named.add((subject, p, o)).add((s, p, o))
        result.update(berkeley=len(named))
        db.close()
    return result


def census(root):
    data = {}
    for file in sorted(root.rglob("*.py")):
        tree = ast.parse(file.read_bytes())
        names = {c.__name__: c.__name__ for c in BASES}
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module in ("rdflib", "rdflib.term"):
                for a in n.names:
                    if a.name in names:
                        names[a.asname or a.name] = a.name

        def collect(n, role, names=names, file=file):
            if n is None:
                return
            found = set()
            for elem in ast.walk(n):
                if isinstance(elem, ast.Name):
                    found.add(elem.id)
                elif isinstance(elem, ast.Attribute):
                    found.add(elem.attr)
                elif isinstance(elem, ast.Constant) and isinstance(elem.value, str):
                    import re

                    found.update(re.findall(r"\b\w+\b", elem.value))
            for name in sorted({names[f] for f in found if f in names}):
                rel = str(file.relative_to(root))
                data.setdefault(name, {}).setdefault(role, {}).setdefault(
                    rel, []
                ).append(n.lineno)

        for n in ast.walk(tree):
            if isinstance(n, (ast.arg, ast.AnnAssign)):
                collect(n.annotation, "annotation")
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                collect(n.returns, "annotation")
            if isinstance(n, ast.ClassDef):
                for base in n.bases:
                    collect(
                        base.value if isinstance(base, ast.Subscript) else base, "base"
                    )
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id in ("isinstance", "issubclass")
                and len(n.args) == 2
            ):
                collect(n.args[1], n.func.id)
    return data


def downstream(pkg, mode):
    import importlib

    seen = []
    import types

    class Exports(types.ModuleType):
        def __getattribute__(self, name):
            if name in {"Node", "Identifier", "IdentifiedNode"} and name in vars(self):
                caller = sys._getframe(1).f_globals.get("__name__", "")
                if not caller.startswith(("rdflib", "importlib", "_frozen_importlib")):
                    seen.append(name)
                    if mode == "remove":
                        raise AttributeError(name)
                    if mode == "shim":
                        warnings.warn(name, DeprecationWarning, stacklevel=2)
            return super().__getattribute__(name)

    for module in (rdflib, rdflib.term):
        module.__class__ = Exports
    try:
        plugin = importlib.import_module(pkg)
        if pkg == "pyshacl":
            shapes = Graph().parse(
                data="@prefix sh: <http://www.w3.org/ns/shacl#>. <urn:S> a sh:NodeShape; sh:targetNode <urn:s>; sh:property [sh:path <urn:p>;sh:minCount 1].",
                format="turtle",
            )
            g = Graph()
            assert not plugin.validate(g, shacl_graph=shapes)[0]
            g.add((URIRef("urn:s"), URIRef("urn:p"), Literal(2)))
            assert plugin.validate(g, shacl_graph=shapes)[0]
        if pkg == "oxrdflib.store":
            from oxrdflib._converter import from_ox, to_ox

            for obj in (URIRef("urn:u"), BNode("x"), Literal("abc", lang="fr")):
                assert from_ox(to_ox(obj)) == obj
        print(json.dumps(["pass", sorted(set(seen))]))
    except (ImportError, AttributeError) as e:
        print(json.dumps([str(e).split(" (")[0], sorted(set(seen))]))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        downstream(*sys.argv[1:])
    else:
        root = Path(sys.argv[1])
        result = {
            "extensions": {m: extension(m) for m in ["stock", "project", "factory"]},
            "legacy": {
                type(x).__name__: [isinstance(x, c) for c in BASES]
                for x in [
                    URIRef("urn:u"),
                    BNode("b"),
                    Literal("x"),
                    Variable("v"),
                    Graph(),
                ]
            },
            "census": {n: census(root / n) for n in ["base/rdflib", "integrations"]},
        }

        def closed(cls, **kwargs):
            raise TypeError("final")

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rdf12"))
        import model

        for c in [model.IRI, model.BNode, model.Literal, model.TripleTerm]:
            c.__init_subclass__ = classmethod(closed)
            try:
                type("Attempt", (c,), {})
            except TypeError as exc:
                assert str(exc) == "final"
            else:
                raise AssertionError
        result["sealed"] = 4
        # Simulate the minority proposal for IRI only, in this process.
        URIRef.__eq__ = lambda self, other: (
            isinstance(other, URIRef) and str.__eq__(self, other)
        )

        class Other(Code):
            pass

        assert len({Code("urn:s"), Other("urn:s"), URIRef("urn:s")}) == 1
        result["extensions"]["by_kind"] = extension("by_kind")
        # Runtime overrides can still defeat dictionaries before admission.
        result["override_before_projection"] = len({Unstable("urn:s"), URIRef("urn:s")})

        try:
            project(Unstable("urn:s"))
        except TypeError:
            result["overridden_hash_rejected"] = True
        from statistics import median

        custom, exact = Code("urn:s"), URIRef("urn:s")
        result["ns_per_call"] = {
            name: round(median(repeat(callable_, number=50000, repeat=5)) * 20000)
            for name, callable_ in [
                ("factory", lambda: code("urn:s")),
                ("project", lambda: project(custom)),
                ("exact", lambda: project(exact)),
            ]
        }
        result["consumers"] = {
            pkg: {
                mode: json.loads(
                    subprocess.check_output([sys.executable, "-B", __file__, pkg, mode])
                )
                for mode in ["keep", "shim", "remove"]
            }
            for pkg in ["pyshacl", "oxrdflib.store", "owlrl"]
        }
        print(json.dumps(result, indent=2))
