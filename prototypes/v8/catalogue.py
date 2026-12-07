"""Disposable vertical slice. Only the documented fixture grammar and operations."""

import re
import sqlite3
import sys
from enum import Enum
from pathlib import Path

import pyoxigraph as ox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "term_interning" / "v8_review"))
sys.path.insert(0, str(HERE.parent / "term_interning" / "rdf12"))
from model import IRI, BNode, Literal, TripleTerm  # noqa: E402
from records import decode, key, payload  # noqa: E402


class Slot(Enum):
    DEFAULT = 1
    UNION = 2


DEFAULT_GRAPH = Slot.DEFAULT
SURVEY = IRI("urn:survey")
TITLE = (IRI("urn:alice"), IRI("urn:name"), Literal("Alice", "en"))
ASK = "ASK { <urn:alice> <urn:name> ?name }"
QUERY = """SELECT ?reviewer ?label (LANGDIR(?label) AS ?dir) WHERE {
  ?reviewer <urn:reviews> <urn:item> .
  GRAPH <urn:survey> {
    <urn:item> <urn:claim> <<( ?reviewer <urn:reports> <<( <urn:alice> <urn:name> ?label )>> )>>
  }
}"""
INSERT = 'INSERT DATA { <urn:item> <urn:status> "reviewed" }'
CLEAR = "CLEAR DEFAULT"


def read_term(term, scope):
    if isinstance(term, ox.NamedNode):
        return IRI(term.value)
    if isinstance(term, ox.BlankNode):
        if scope is None:
            return BNode(term.value)
        if term.value not in scope:
            scope[term.value] = BNode()
        return scope[term.value]
    if isinstance(term, ox.Literal):
        return Literal(
            term.value,
            term.language,
            IRI(term.datatype.value),
            direction=str(term.direction) if term.direction else None,
        )
    if isinstance(term, ox.Triple):
        return TripleTerm(*(read_term(t, scope) for t in term))
    if isinstance(term, ox.DefaultGraph):
        return DEFAULT_GRAPH
    raise TypeError(term)


def native(t):
    if type(t) is IRI:
        return ox.NamedNode(str(t))
    if type(t) is BNode:
        return ox.BlankNode(str(t))
    if type(t) is Literal:
        if t.language:
            direction = {
                "rtl": ox.BaseDirection.RTL,
                "ltr": ox.BaseDirection.LTR,
                None: None,
            }[t.direction]
            return ox.Literal(str(t), language=t.language, direction=direction)
        return ox.Literal(str(t), datatype=native(t.datatype))
    if type(t) is TripleTerm:
        return ox.Triple(*map(native, t._parts()))
    if t is DEFAULT_GRAPH:
        return ox.DefaultGraph()
    raise TypeError(t)


def events(data):
    # Restricted TriG fixture grammar. Braces on their own line or after an
    # absolute graph IRI. The statement parser handles nested RDF 1.2 terms.
    scope = {}
    name = DEFAULT_GRAPH
    for line in data.splitlines():
        line = line.strip()
        if not line or line == 'VERSION "1.2"':
            continue
        header = re.fullmatch(r"<([^<>\s]+)>\s*\{", line)
        if header and name is DEFAULT_GRAPH:
            name = IRI(header[1])
            yield name, None
        elif line == "}" and name is not DEFAULT_GRAPH:
            name = DEFAULT_GRAPH
        else:
            (q,) = ox.parse(input=line, format=ox.RdfFormat.N_TRIPLES)
            yield (
                name,
                tuple(read_term(t, scope) for t in (q.subject, q.predicate, q.object)),
            )
    if name is not DEFAULT_GRAPH:
        raise ValueError("unclosed graph")


def ident(t):
    return b"D" if t is DEFAULT_GRAPH else key(t)


def stored(t):
    return b"D" if t is DEFAULT_GRAPH else payload(t)


def unpack(blob):
    return DEFAULT_GRAPH if blob == b"D" else decode(blob)


class Store:
    def __init__(self, file=":memory:"):
        self.db = sqlite3.connect(file)
        if self.db.execute("pragma user_version").fetchone()[0] not in (0, 1):
            raise ValueError("unknown store")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS names(k BLOB PRIMARY KEY,v BLOB);
        CREATE TABLE IF NOT EXISTS rows(g,s,p,o,sv,pv,ov,PRIMARY KEY(g,s,p,o));
        PRAGMA user_version=1;
        """)
        with self.db:
            self.create(DEFAULT_GRAPH)

    def create(self, name):
        self.db.execute(
            "insert or ignore into names values(?,?)", (ident(name), stored(name))
        )

    def add(self, t, name):
        TripleTerm(*t)
        if name is not DEFAULT_GRAPH and type(name) not in (IRI, BNode):
            raise TypeError("invalid graph name")
        self.create(name)
        self.db.execute(
            "insert or ignore into rows values(?,?,?,?,?,?,?)",
            (ident(name), *map(key, t), *map(payload, t)),
        )

    def read(self):
        for row in self.db.execute("select sv,pv,ov,v from rows join names on g=k"):
            yield tuple(map(unpack, row))

    def names(self):
        return {unpack(v) for (v,) in self.db.execute("select v from names")} - {
            DEFAULT_GRAPH
        }


class Graph:
    def __init__(self, ds, name):
        self.ds = ds
        self.identifier = name

    def __iter__(self):
        if self.identifier is Slot.UNION:
            return iter({q[:3] for q in self.ds.quads()})
        return (q[:3] for q in self.ds.quads((None, None, None, self.identifier)))

    def __len__(self):
        return sum(1 for _ in self)

    def writable(self):
        if self.identifier is Slot.UNION:
            raise TypeError("read-only union")

    def add(self, t):
        self.writable()
        self.ds.add((*t, self.identifier))
        return self

    def update(self, text):
        self.writable()
        if text != CLEAR:
            raise NotImplementedError("outside the single-graph example")
        self.ds.remove((None, None, None, self.identifier))

    def serialize(self, format="turtle"):
        if format != "turtle":
            raise NotImplementedError(format)
        return "".join(sorted(" ".join(t.n3() for t in row) + " .\n" for row in self))


class Dataset:
    def __init__(self, store=None, *, default_union=False):
        self.store = store or Store()
        self.default_union = default_union
        self.default_graph = Graph(self, DEFAULT_GRAPH)
        self.union_graph = Graph(self, Slot.UNION)

    def graph_names(self):
        return self.store.names()

    def get_graph(self, name):
        if type(name) not in (BNode, IRI):
            raise TypeError("expected a graph name")
        return Graph(self, name) if name in self.graph_names() else None

    def create_graph(self, name):
        if self.get_graph(name) is not None:
            raise ValueError("already present")
        with self.store.db:
            self.store.create(name)
        return Graph(self, name)

    def get_or_create_graph(self, name):
        graph = self.get_graph(name)
        return graph if graph is not None else self.create_graph(name)

    def remove_graph(self, name):
        if self.get_graph(name) is None:
            raise KeyError(name)
        with self.store.db:
            self.store.db.execute("delete from rows where g=?", (key(name),))
            self.store.db.execute("delete from names where k=?", (key(name),))

    def __len__(self):
        return sum(1 for _ in self.quads())

    def add(self, row):
        if len(row) not in (3, 4) or None in row:
            raise TypeError("expected concrete triple or quad")
        with self.store.db:
            self.store.add(row[:3], DEFAULT_GRAPH if len(row) == 3 else row[3])
        return self

    def quads(self, pattern=(None, None, None, None)):
        if len(pattern) == 3:
            pattern = (*pattern, DEFAULT_GRAPH)
        if len(pattern) != 4:
            raise TypeError(pattern)
        return (
            row
            for row in self.store.read()
            if all(a is None or a == b for a, b in zip(pattern, row))
        )

    def __contains__(self, pattern):
        return any(self.quads(pattern))

    def remove(self, pattern):
        with self.store.db:
            for s, p, o, g in list(self.quads(pattern)):
                self.store.db.execute(
                    "delete from rows where g=? and s=? and p=? and o=?",
                    (ident(g), key(s), key(p), key(o)),
                )
        return self

    def parse(self, *, data, format):
        if format != "trig":
            raise NotImplementedError(format)
        with self.store.db:
            for name, t in events(data):
                if t is None:
                    self.store.create(name)
                else:
                    self.store.add(t, name)
        return self

    def serialize(self, format="trig"):
        if format != "trig":
            raise ValueError("this dataset writer supports TriG only")
        out = ['VERSION "1.2"\n', self.default_graph.serialize()]
        for name in sorted(self.graph_names(), key=key):
            if type(name) is not IRI:
                raise NotImplementedError("fixture grammar requires IRI graph names")
            out.extend([name.n3() + " {\n", self.get_graph(name).serialize(), "}\n"])
        return "".join(out)

    def engine(self):
        engine = ox.Store()
        for g in self.graph_names():
            engine.add_graph(native(g))
        for row in self.quads():
            engine.add(ox.Quad(*map(native, row)))
        # Reject an unfaithful execution path before making a write.
        if set(self.quads()) != {
            tuple(read_term(x, None) for x in row) for row in engine
        }:
            raise NotImplementedError("native engine changed term identity")
        return engine

    def query(self, text, *, default_union=None):
        if text not in (ASK, QUERY):
            raise NotImplementedError("only the two fixture queries are enabled")
        union = self.default_union if default_union is None else default_union
        result = self.engine().query(text, use_default_graph_as_union=union)
        if text == ASK:
            return bool(result)
        return [tuple(read_term(t, None) for t in row) for row in result]

    def update(self, text, *, default_union=None):
        if text not in (INSERT, CLEAR):
            raise NotImplementedError("only the two fixture updates are enabled")
        # Both fixture operations are independent of the matching preference.
        engine = self.engine()
        engine.update(text)
        with self.store.db:
            self.store.db.execute("delete from rows")
            for row in engine:
                s, p, o, g = (read_term(x, None) for x in row)
                self.store.add((s, p, o), g)
