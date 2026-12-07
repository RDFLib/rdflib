"""A throwaway versioned dictionary. Tests logical identity, not a wire standard."""

import json
import os
import pickle
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rdf12"))
from model import IRI, XSD_INTEGER, BNode, Literal, TripleTerm  # noqa: E402


def fields(t, canonical=True):
    if type(t) is IRI:
        return ["I", str(t)]
    if type(t) is BNode:
        return ["B", str(t)]
    if type(t) is Literal:
        lang = t.language
        return [
            "L",
            str(t),
            str(t.datatype),
            lang.lower() if canonical and lang else lang,
            t.direction,
        ]
    if type(t) is TripleTerm:
        return ["T", *(fields(x, canonical) for x in t._parts())]
    raise TypeError


def restore(r, depth=0):
    if depth > 32 or not isinstance(r, list):
        raise ValueError
    match r:
        case ["I", str(text)]:
            return IRI(text)
        case ["B", str(text)]:
            return BNode(text)
        case ["L", str(text), str(dt), lang, direction]:
            return Literal(text, lang, IRI(dt), direction=direction)
        case ["T", s, p, o]:
            return TripleTerm(*(restore(x, depth + 1) for x in [s, p, o]))
    raise ValueError


def pack(r):
    return b"R1" + json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode()


def decode(blob):
    if not blob.startswith(b"R1") or len(blob) > 65536:
        raise ValueError
    return restore(json.loads(blob[2:].decode("utf8")))


def key(t):
    return pack(fields(t))


def payload(t):
    return pack(fields(t, False))


def probe():
    a, b = IRI("urn:a"), IRI("urn:b")
    rtl = Literal("سلام", "AR", direction="rtl")
    examples = [
        a,
        BNode("shared"),
        Literal(""),
        Literal("a\u0000b"),
        Literal("1", datatype=XSD_INTEGER),
        Literal("01", datatype=XSD_INTEGER),
        Literal("bad", datatype=XSD_INTEGER),
        Literal("é"),
        Literal("e\u0301"),
        rtl,
        Literal("سلام", "ar", direction="ltr"),
        TripleTerm(a, b, TripleTerm(BNode("shared"), b, rtl)),
        TripleTerm(
            a, b, TripleTerm(BNode("shared"), b, Literal("سلام", "ar", direction="rtl"))
        ),
    ]
    for x in examples:
        assert fields(decode(payload(x)), False) == fields(x, False)
        for y in examples:
            assert (x == y) == (key(x) == key(y))
    deep = fields(a)
    for _ in range(34):
        deep = ["T", fields(a), fields(b), deep]
    bad = [
        b"R2[]",
        b"R1[",
        b"R1\xff",
        b"R1" + b" " * 65536,
        pack(["unknown"]),
        pack(["I", "relative"]),
        pack(["L", 4, str(XSD_INTEGER), None, None]),
        pack(["B", None]),
        pack(["L", "x", str(XSD_INTEGER), "en", "rtl"]),
        pack(["T", fields(a), fields(rtl), fields(b)]),
        pack(deep),
        pack(["B", "x", "extra"]),
    ]
    for blob in bad:
        try:
            decode(blob)
        except (TypeError, ValueError):
            continue
        raise AssertionError(blob)
    return {"pair_checks": len(examples) ** 2, "invalid_rejected": len(bad)}


def fixture():
    return [
        TripleTerm(
            BNode("shared"),
            IRI("urn:p"),
            TripleTerm(IRI("urn:s"), IRI("urn:p"), Literal("سلام", "AR", direction=d)),
        )
        for d in ["rtl", "ltr"]
    ]


def open_db(path):
    db = sqlite3.connect(path)
    if db.execute("PRAGMA user_version").fetchone()[0] != 1:
        raise ValueError("unknown store version")
    return db


def verify(path):
    conn = open_db(path)
    values = {i: decode(v) for i, k, v in conn.execute("SELECT * FROM terms")}
    for i, k, v in conn.execute("SELECT * FROM terms"):
        assert key(values[i]) == k
    graphs = {g: [] for (g,) in conn.execute("SELECT g FROM graphs")}
    for g, s, p, o in conn.execute("SELECT * FROM q"):
        graphs[g].append(tuple(values[i] for i in (s, p, o)))
    assert {str(values[g]) if g else None: len(rows) for g, rows in graphs.items()} == {
        None: 2,
        "urn:a": 5,
        "urn:b": 1,
        "urn:empty": 0,
        "urn:x-rdflib:default": 0,
    }
    expected = {IRI("urn:a"): [], IRI("urn:b"): []}
    for g, rows in graphs.items():
        if g and values[g] in expected:
            expected[values[g]] = rows
    assert {
        str(o)
        for s, p, o in expected[IRI("urn:a")]
        if getattr(o, "datatype", None) == XSD_INTEGER
    } == {"01", "1"}
    for rows in expected.values():
        assert (IRI("urn:s"), IRI("urn:p"), BNode("shared")) in rows
    assert {o for s, p, o in graphs[0]} == set(fixture())
    assert all(o.object.object.language == "AR" for s, p, o in graphs[0])
    conn.close()
    return {
        "graphs_including_default": len(graphs),
        "memberships": sum(map(len, graphs.values())),
        "terms": len(values),
    }


def migrate(rows, path):
    conn = sqlite3.connect(path)
    conn.executescript("""
    PRAGMA user_version=1;
    CREATE TABLE terms(i INTEGER PRIMARY KEY,k BLOB UNIQUE,v BLOB);
    CREATE TABLE graphs(g INTEGER PRIMARY KEY);
    CREATE TABLE q(g,s,p,o,PRIMARY KEY(g,s,p,o)) WITHOUT ROWID;
    """)

    def number(t):
        k = key(t)
        conn.execute("INSERT OR IGNORE INTO terms(k,v) VALUES (?,?)", (k, payload(t)))
        return conn.execute("SELECT i FROM terms WHERE k=?", (k,)).fetchone()[0]

    def add(g, t):
        return conn.execute(
            "INSERT OR IGNORE INTO q VALUES (?,?,?,?)", (g, *map(number, t))
        ).rowcount

    collisions = []
    for name, triples in rows:
        g = number(restore(name))
        conn.execute("INSERT INTO graphs VALUES (?)", (g,))
        for t in triples:
            if not add(g, list(map(restore, t))):
                collisions.append([name, t[2]])
    assert len(collisions) == 2
    conn.commit()
    imported = conn.execute("SELECT COUNT(*) FROM q").fetchone()[0]
    try:
        with conn:
            conn.execute("INSERT INTO graphs VALUES (0)")
            add(0, [IRI("urn:s"), IRI("urn:p"), IRI("urn:partial")])
            raise RuntimeError("interrupted")
    except RuntimeError:
        pass
    assert conn.execute("SELECT COUNT(*) FROM q").fetchone()[0] == imported
    assert not conn.execute("SELECT * FROM graphs WHERE g=0").fetchone()
    conn.execute("INSERT INTO graphs VALUES (0)")
    conn.execute(
        "INSERT INTO graphs VALUES (?)", (number(IRI("urn:x-rdflib:default")),)
    )
    for o in fixture():
        add(0, [IRI("urn:s"), IRI("urn:p"), o])
    conn.commit()
    conn.close()
    info = json.loads(
        subprocess.check_output(
            [sys.executable, "-B", __file__, str(path)],
            env=dict(os.environ, PYTHONHASHSEED="37"),
        )
    )
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version=99")
    conn.close()
    try:
        open_db(path)
    except ValueError:
        pass
    else:
        raise AssertionError
    return {
        "imported": imported,
        "duplicate_rows": collisions,
        "reopened": info,
        "interruption_rolled_back": True,
        "unknown_version_rejected": True,
    }


def bench(tmp):
    from rdflib import BNode as B
    from rdflib import Literal as LegacyLiteral
    from rdflib import URIRef as U
    from rdflib.store import Store

    stock = Store().node_pickler
    pairs = [(f"urn:example:{i}", f"node{i}", f"café {i}", str(i)) for i in range(5000)]
    legacy = [
        t
        for a, b, c, d in pairs
        for t in (
            U(a),
            B(b),
            LegacyLiteral(c, lang="fr"),
            LegacyLiteral(d, datatype=U(str(XSD_INTEGER))),
        )
    ]
    terms = [
        t
        for a, b, c, d in pairs
        for t in (IRI(a), BNode(b), Literal(c, "fr"), Literal(d, datatype=XSD_INTEGER))
    ]

    def trial(path, terms, encode, load):
        def timed(func):
            start = time.perf_counter()
            data = func()
            return data, round(1000 * (time.perf_counter() - start), 2)

        encoded, write = timed(lambda: list(map(encode, terms)))
        restored, read = timed(lambda: list(map(load, encoded)))
        assert restored == terms
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE keys(k BLOB PRIMARY KEY) WITHOUT ROWID")

        def insert():
            conn.executemany("INSERT INTO keys VALUES (?)", ((k,) for k in encoded))
            conn.commit()

        _, build = timed(insert)
        hits, find = timed(
            lambda: sum(
                conn.execute("SELECT 1 FROM keys WHERE k=?", (k,)).fetchone()[0]
                for k in reversed(encoded)
            )
        )
        assert hits == len(terms)
        conn.close()
        return {
            "encode_ms": write,
            "decode_ms": read,
            "insert_ms": build,
            "lookup_ms": find,
            "file_bytes": path.stat().st_size,
            "key_bytes": sum(map(len, encoded)),
        }

    variants = {
        "registered": (legacy, stock.dumps, stock.loads),
        "tuple_pickle": (
            terms,
            lambda t: pickle.dumps((1, fields(t)), protocol=5),
            lambda b: restore(pickle.loads(b)[1]),
        ),
        "tagged_json": (terms, key, decode),
    }
    results = {name: [] for name in variants}
    for i in range(3):
        names = list(variants)
        for name in names[i:] + names[:i]:
            results[name].append(trial(tmp / (name + str(i)), *variants[name]))
    return {
        name: {
            "trials": r,
            "median": {k: statistics.median(t[k] for t in r) for k in r[0]},
        }
        for name, r in results.items()
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(verify(sys.argv[1])))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            data = json.loads((HERE / "upgrade.json").read_text())
            print(
                json.dumps(
                    {
                        "probe": probe(),
                        "migrations": {
                            v: migrate(row["export"], path / v)
                            for v, row in data.items()
                        },
                        "bench": bench(path),
                    },
                    indent=2,
                )
            )
