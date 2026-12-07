"""Run the catalogue exercise in two processes with a disposable SQLite store."""

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pyoxigraph as ox
from catalogue import (
    ASK,
    CLEAR,
    HERE,
    INSERT,
    IRI,
    QUERY,
    SURVEY,
    TITLE,
    Dataset,
    Literal,
    Store,
)

data = (HERE / "catalogue.trig").read_text()


def inspect(ds):
    ((reviewer, label, direction),) = ds.query(QUERY)
    assert (
        label == Literal("أليس", lang="ar", direction="rtl") and str(direction) == "rtl"
    )
    assert (reviewer, IRI("urn:reviews"), IRI("urn:item")) in ds
    assert (TITLE[0], TITLE[1], label, None) not in ds
    assert ds.get_graph(IRI("urn:empty")) is not None
    assert len(ds.get_graph(IRI("urn:empty"))) == 0
    assert len(ds.get_graph(IRI("urn:x-rdflib:default"))) == 1
    return {
        "memberships": len(ds),
        "default": len(ds.default_graph),
        "union": len(ds.union_graph),
        "named": {str(n): len(ds.get_graph(n)) for n in sorted(ds.graph_names())},
        "label": label.n3(),
        "langdir": str(direction),
        "ask": ds.query(ASK),
        "union_ask": ds.query(ASK, default_union=True),
    }


def rejects(operation, exception):
    try:
        operation()
    except exception:
        return True
    raise AssertionError("unexpected success")


def reopen(file):
    ds = Dataset(Store(file))
    now = inspect(ds)
    text = ds.serialize()
    assert len(list(ox.parse(input=text, format=ox.RdfFormat.TRIG))) == len(ds)
    imported = Dataset().parse(data=text, format="trig")
    assert inspect(imported) == now
    assert next(iter(ds.query(QUERY)))[0] != next(iter(imported.query(QUERY)))[0]
    assert imported.serialize().replace(
        str(imported.query(QUERY)[0][0]), "local"
    ) == text.replace(str(ds.query(QUERY)[0][0]), "local")
    ds.store.db.close()
    return now


def run(file):
    ds = Dataset(Store(file)).parse(data=data, format="trig")
    original = inspect(ds)
    assert len(ds) == 5 and len(ds.union_graph) == 4
    ds.remove(TITLE)
    removed = inspect(ds)
    assert not removed["ask"] and removed["union_ask"]
    ds.update(INSERT, default_union=True)
    updated = inspect(ds)
    before = ds.serialize()
    checks = {
        "read_only": rejects(lambda: ds.union_graph.add(TITLE), TypeError),
        "format": rejects(lambda: ds.serialize(format="turtle"), ValueError),
        "sibling": rejects(
            lambda: ds.get_graph(SURVEY).update("DROP GRAPH <urn:empty>"),
            NotImplementedError,
        ),
        "malformed": rejects(
            lambda: ds.parse(
                data="<urn:bad> {\n<urn:s> <urn:p> <urn:o> .", format="trig"
            ),
            ValueError,
        ),
    }
    db = ds.store.db
    db.execute("""create temp trigger interrupt before insert on rows
                 begin select raise(abort,'simulated storage failure'); end;""")
    checks["atomic"] = rejects(lambda: ds.update(CLEAR), sqlite3.IntegrityError)
    db.execute("drop trigger interrupt")
    assert ds.serialize() == before
    db.close()
    fresh = json.loads(
        subprocess.check_output([sys.executable, "-B", __file__, str(file)])
    )
    assert fresh == updated
    other = Dataset().parse(data=data, format="trig")
    other.update(CLEAR, default_union=True)
    assert len(other.default_graph) == 0 and TITLE in other.get_graph(SURVEY)
    handle = other.get_graph(SURVEY)
    other.remove_graph(SURVEY)
    assert len(handle) == 0
    handle.add(TITLE)
    assert TITLE in other.get_graph(SURVEY)
    other.remove((*TITLE, None))
    assert (*TITLE, None) not in other and SURVEY in other.graph_names()
    lex = Dataset().parse(
        data='<urn:s> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .',
        format="trig",
    )
    checks["lossy_engine_declined"] = rejects(
        lambda: lex.query(ASK), NotImplementedError
    )
    assert '"01"' in lex.serialize()
    raw = ox.Store()
    raw.load(input=data, format=ox.RdfFormat.TRIG)
    return {
        "pyoxigraph": ox.__version__,
        "parse": original,
        "remove": removed,
        "insert": updated,
        "reopen": fresh,
        "native_empty_preserved": raw.contains_named_graph(ox.NamedNode("urn:empty")),
        "checks": checks,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(reopen(sys.argv[1])))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            print(
                json.dumps(
                    run(Path(tmp) / "scratch.sqlite"), indent=2, ensure_ascii=False
                )
            )
