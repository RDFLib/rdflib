# Publish a name and keep its source in RDFLib 8

This walkthrough follows the seven December 2026 proposals. The examples show the proposed API. Run the snippets in order to follow one statement from import to publication and withdrawal.

## Read a single graph

An RDF triple gives a subject, a predicate and an object. Here the subject identifies a person, the predicate identifies the name property and the literal supplies its value. A namespace saves typing the full IRIs.

```python
from rdflib import DEFAULT_GRAPH, Dataset, Graph, Literal, Namespace, TripleTerm

ex = Namespace("https://example.org/")
g = Graph()
g.parse(
    data='<https://example.org/alice> <https://example.org/name> "Alice" .',
    format="turtle",
)
alice = (ex.alice, ex.name, Literal("Alice"))
assert alice in g
for subject, predicate, obj in g:
    print(subject, predicate, obj.n3())
```

Use `str(obj)` for a literal’s text and `obj.toPython()` for its interpreted value. Exact matches preserve spelling. Two integer literals spelled `"01"` and `"1"` can occupy separate triples even when a numeric comparison treats them as equal.

## Keep the survey and published copies separate

A dataset has one permanent default graph and can have named graphs. Copy the survey into a named graph and publish Alice’s name in the default graph.

```python
ds = Dataset()
survey = ds.get_or_create_graph(ex.survey)
survey.add_many(g)
ds.add(alice)

assert len(ds) == 2
assert len(ds.union_graph) == 1
assert set(ds.quads((*alice, None))) == {
    (*alice, DEFAULT_GRAPH), (*alice, ex.survey)
}
```

The fourth field records which graph asserts the triple. In Python, `*alice` expands the three fields. The final `None` matches every graph. Use `DEFAULT_GRAPH` for just the unnamed graph. The read-only union shows each distinct triple once.

## Withdraw the publication and check the result

```python
ds.remove(alice)
assert alice in survey
ask = "ASK { ?s <https://example.org/name> ?o }"
assert not ds.query(ask)
assert ds.query(ask, default_union=True)

ds.update("INSERT { ?s ?p ?o } WHERE { ?s ?p ?o }", default_union=True)
assert alice in ds.default_graph
```

The update republishes **everything** the union matches, just Alice’s name here. The override changes where SPARQL reads. An unqualified insert still writes to the stored default graph.

Export the publication with `ds.default_graph.serialize(format="turtle")`. Use `ds.serialize(format="trig")` to retain graph membership and empty graphs. Parse TriG through a dataset.

## Record a claim without publishing it

```python
title = Literal("مرحبا", lang="ar", direction="rtl")
claim = TripleTerm(ex.page, ex.title, title)
survey.add((ex.record, ex.describes, claim))
assert (ex.page, ex.title, title) not in survey
```

The survey now describes a proposed page title. Use a writer that supports both triple terms and text direction.

## Moving from v7

- **Audit deletions first.** Three fields now restrict dataset removal and quad matching to the default graph. Use `ds.remove((*alice, None))` only to delete every copy.
- Replace `ds.graph(name)` with `ds.get_or_create_graph(name)`. Use `ds.get_graph(name)` for lookup without creation. Pass a graph view to triple-processing functions.
- Prefer `IRI` over the deprecated `URIRef` alias. The store proposal still spells it `URIRef`.
- For a trusted persistent store, pause writes, keep the original, migrate a consistent copy and verify graph names and exact lookups after reopening. The plugin adapter alone cannot upgrade stored keys.

## Where the proposals leave me guessing

The version examples mark `rdf_version` and `sparql_version` as tentative. I could not give a definitive call for strict 1.1 export, checking a store’s support for empty graphs, granting `SERVICE` access or migrating a legacy store. The proposals also leave literal string inheritance open, so the examples use explicit conversions.
