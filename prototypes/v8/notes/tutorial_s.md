# Getting started with RDFLib 8

These examples follow the proposed v8 interface.

## Read, edit, and export a graph

Use a `Graph` for one set of asserted triples. Construct IRIs with `IRI` or a `Namespace`, and use `Literal` for values with optional datatype or language metadata.

```python
from rdflib import Dataset, Graph, IRI, Literal, Namespace, TripleTerm

ex = Namespace("https://example.org/")
alice = (IRI("https://example.org/alice"), ex.name, Literal("Alice"))

g = Graph()
g.parse(
    data='<https://example.org/bob> <https://example.org/name> "Bob" .',
    format="turtle",
)
g.add_many([alice])
assert alice in g
assert g.query("ASK { ?s <https://example.org/name> ?o }")
turtle = g.serialize(format="turtle")
```

Iterate over `g` for triples. Use `g.remove((None, ex.name, None))` to remove every name in this graph. Use `g.isomorphic(other)` to compare graph contents up to blank-node renaming. Python equality compares handles.

RDF 1.2 supports directional labels and triple terms. Here the graph gains one assertion describing a claim. The triple inside the term remains unasserted.

```python
label = Literal("مرحبا", lang="ar", direction="rtl")
claim = TripleTerm(ex.page, ex.title, label)
g.add((ex.record, ex.describes, claim))
```

## Preserve graph membership with a dataset

```python
ds = Dataset()
ds.add(alice)
survey = ds.get_or_create_graph(ex.survey)
survey.add(alice)

assert len(ds) == 2 and len(ds.union_graph) == 1
ds.remove(alice)
assert alice in survey
assert list(ds.quads((*alice, None))) == [(*alice, ex.survey)]
```

The fourth position selects a graph. `DEFAULT_GRAPH` identifies the default graph in quads, and a fourth `None` matches every graph. Three positions target the default graph. Pass TriG or N-Quads input to `ds.parse` to append it with graph membership intact. Export with `ds.serialize(format="trig")` to preserve named graphs, including empty ones. N-Quads cannot carry empty graph declarations. Serialize an individual graph view as Turtle.

```python
ask = "ASK { ?s <https://example.org/name> ?o }"
assert not ds.query(ask)
assert ds.query(ask, default_union=True)
ds.update("INSERT { ?s ?p ?o } WHERE { ?s ?p ?o }", default_union=True)
assert alice in ds.default_graph
```

The per-call option changes matching. Unqualified update templates still write to the stored default graph.

## Migrate v7 code and data

- Replace `URIRef` with `IRI`. The old name is a deprecated alias in v8. Text literals now preserve their lexical forms by default, so typed integers spelled `"01"` and `"1"` can coexist. Use `str(literal)` for lexical text and `literal.toPython()` for the interpreted value.
- Replace graph-level `addN` with `add_many` for triples. Move off `ConjunctiveGraph`, choose a dataset view for graph functions, and replace `graph(name)` with `get_or_create_graph(name)` and `graph()` with `create_graph()`. Replace `graphs()` with `named_graphs()` and include `default_graph` when needed. Audit three-position dataset scans and removals. Add a fourth `None` wherever you need the old cross-graph scope. Replace the global union switch with the dataset preference or a per-call override.
- Legacy store plugins use an adapter, with capabilities varying by backend. For a trusted persistent store, retain the original, migrate a consistent copy, and verify graph names, counts, and exact lookups after reopening. Plugin compatibility and disk compatibility are separate.

## Syntax still under review

The proposals use both `IRI` and `URIRef` in examples. This tutorial uses the canonical name from the term proposal. Unversioned SPARQL uses 1.1 as the proposed compatibility baseline during draft development. The version proposal illustrates `rdf_version` and `sparql_version`, and the persistence proposal illustrates `Literal.from_lexical`. Both leave the spellings open. The processor proposes explicit permission for indirect reads through operations such as `LOAD` and `SERVICE` without showing the permission API. The persistence proposal gives verification steps but names no upgrade command. The examples use the proposed in-memory APIs and avoid assuming a final decision on term subclassing or `Literal` string inheritance.
