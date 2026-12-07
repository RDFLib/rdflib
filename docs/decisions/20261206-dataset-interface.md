# The Dataset interface in RDFLib 8

!!! note "Status"
    Proposed on 6 December 2026 for maintainer and community review.
    Examples describe the proposed v8 interface.

## Context

A catalogue records the source of a statement by putting it in a named
graph. It may also publish the same statement in its default graph. A reader
searching across sources wants one match. An exporter needs both occurrences.
Deleting the published copy must preserve the source.

RDFLib 7 lets one object play all three roles. `Dataset` inherits graph
operations through `ConjunctiveGraph`, iterates quads and accepts triples
for writes. Adding a triple targets the default graph, while removing that
triple can delete it from every graph. The SPARQL evaluator can also use
the whole dataset as a writable active graph.
[7.6 graph operations](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/graph.py#L2216-L2407)
and [query context](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/plugins/sparql/sparql.py#L260-L291).

## Decision

Give `Dataset` its own interface. A dataset contains one permanent unnamed
default graph and zero or more named graphs. A graph name is an `IRI` or
`BlankNode`. A quad records one asserted triple's membership in one graph.
The dataset also records empty named graphs, which contribute zero quads.
These are the semantics a caller can request from RDFLib. The
[Store proposal](20261206-store-interface.md) describes how plugins provide
them and how callers learn of unsupported operations.

### A statement in two graphs

```python
from rdflib import DEFAULT_GRAPH, Dataset, Literal, Namespace

ex = Namespace("https://example.org/")
ds = Dataset()
t = (ex.alice, ex.name, Literal("Alice"))
ds.add(t)
survey = ds.get_or_create_graph(ex.survey)
survey.add(t)

assert len(ds) == 2
assert len(ds.union_graph) == 1
assert set(ds.quads((*t, None))) == {(*t, DEFAULT_GRAPH), (*t, ex.survey)}

ds.remove(t)
assert t in survey
assert t not in ds.default_graph
assert t in ds.union_graph
```

**Three positions select the default graph. A fourth position selects
the graph explicitly.** In patterns, `None` matches any value in its
position. The same pattern selects the same memberships for `quads`,
`in` and `remove`. Membership succeeds if at least one quad matches.

| Pattern | What it matches |
|---|---|
| `(s, p, o)` or `(s, p, o, DEFAULT_GRAPH)` | The default occurrence |
| `(s, p, o, name)` | The occurrence in that named graph |
| `(s, p, o, None)` | Every occurrence, including the default |
| `(None, None, None)` | All statements in the default graph |
| `(None, None, None, None)` | All statements in the dataset |

`quads()` without a pattern and iteration over the dataset enumerate all
asserted quads. `len(ds)` counts them. `add`, `addN` and `+=` accept
concrete statements under the same three- or four-position rule. A wildcard
in a statement to insert raises `TypeError`. A caller can feed an emitted
quad straight back to any quad operation, including removal.

`DEFAULT_GRAPH` is a public, pickle-stable singleton outside the RDF term
space. `ds.default_graph.identifier is DEFAULT_GRAPH` and the same marker
occupies the fourth position of its quads. Every legal graph name remains available, including
`IRI("urn:x-rdflib:default")`. An interchange format represents the
default graph using its own syntax. The marker never appears as RDF data.

### Working with graphs

| Operation | Contract |
|---|---|
| `ds.default_graph` | A live, writable view that always exists |
| `ds.union_graph` | A live, read-only view of distinct triples across the default and all named graphs |
| `ds.get_graph(name)` | Return the named view, or `None` when absent. Lookup has no side effects. |
| `ds.has_graph(name)` | Test existence, including a recorded empty graph |
| `ds.create_graph(name)` | Register an empty graph and return its view. Raise `ValueError` if present. |
| `ds.create_graph()` | Create a graph with a fresh `urn:uuid:` IRI |
| `ds.get_or_create_graph(name)` | Return the existing view or create the graph and return its view |
| `ds.named_graphs()`, `ds.graph_names()` | Iterate named views or their names, including empty graphs |
| `ds.replace_graph(name, source)` | Copy the source triples into the named graph, replacing its contents or creating it. Return its view. |
| `ds.remove_graph(name)` | Drop the named graph and its triples. Raise `KeyError` if absent. |

Named operations take names. Pass `g.identifier` to select a named graph
and pass `g` as a source to copy its contents. A graph object in a name
position raises `TypeError`. The default marker is only a selector in quad
operations. The union is a read view and has no writable graph key.
If a plugin cannot retain empty graphs, an operation that would create
one raises an unsupported-operation error. Callers can still add a named
quad directly when the plugin supports it. If a removal would empty a
named graph and the backend cannot retain that slot, decline the removal
before writing. This includes wildcard removal across multiple graphs.
When the caller intends to drop the graph, use `remove_graph` explicitly.
SPARQL graph management follows its own language rules.

Views follow their graph's slot. Clearing its triples retains the slot.
Dropping it makes an existing view read as empty. Writing a triple through
that view establishes the name again. The default view supports
`ds.default_graph += triples` and `-=` by accepting the write-back of
the view itself. Assigning a different graph raises `AttributeError`.
Union writes, including parse and update, fail before mutation.

Use `g = ds.get_or_create_graph(name)` followed by `g += source` to append.
Replacement accepts a graph or iterable of triples. It must handle a source
that reads the target, including a filtered generator or the union.
Replacement is atomic. A confirmed failure preserves the previous contents
and earlier edits in the caller's transaction. A lost reply may leave the
caller unsure which complete version is visible. Report that uncertainty
separately. An implementation unable to provide atomic replacement must
decline before clearing the target. Ordinary streaming import can retain
a successfully processed prefix on error.

### RDF 1.2 data and interchange

Use the RDF 1.2 data model throughout graph views, quads, comparison and
copying. The subject is an IRI or blank node and the predicate is an IRI.
The object may also be a literal or a recursively nested triple term.
Preserve the base direction of directional language-tagged strings.
A triple term may describe a proposition without asserting it.
[RDF 1.2 Concepts, candidate draft of 16 November 2026](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).

For example, these two statements in RDF 1.2 TriG describe a claim.
The dataset has two quads. A direct search for Alice's name finds none.

```trig
PREFIX ex: <https://example.org/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

ex:survey {
    ex:claim rdf:reifies <<( ex:alice ex:name "Alice"@en--ltr )>> .
    ex:claim ex:source ex:archive .
}
```

`parse()` appends and returns the dataset. Graph inputs go to the default
graph. Dataset inputs retain graph membership. A single input document,
copy or isomorphism check uses one blank-node mapping across graph names,
triples and nested terms. Independent document imports allocate fresh
blank nodes. A complete copy includes empty names. `addN(other.quads())`
alone copies only statements. Dataset equality and hashing use object
identity. Content comparison uses dataset isomorphism.

`Dataset.serialize()` defaults to TriG and accepts dataset-capable writers
only. Reject a triple-only format before opening the destination, even for
an empty dataset. A caller chooses the graph explicitly.

```python
ds.serialize(format="trig")
ds.default_graph.serialize(format="turtle")
survey.serialize(format="nt")
ds.union_graph.serialize(format="turtle")
```

Follow the [RDF I/O contract](20261207-rdf-io.md) for graph declarations
and streaming failures. Preserve registered empty graphs in TriG. N-Quads encodes statements and
cannot carry an empty graph declaration. Choosing N-Quads requests a
statement-only export. Document that loss. A writer
unable to encode a term must report the limitation before emitting a lossy
substitute. [TriG 1.2 draft](https://www.w3.org/TR/2026/WD-rdf12-trig-20261126/)
and [N-Quads 1.2 draft](https://www.w3.org/TR/2026/WD-rdf12-n-quads-20261120/).

### SPARQL 1.2 query and update

`Dataset(default_union=False)` starts an unqualified query in the stored
default graph. `True` selects the live union. Both `query` and `update`
accept a keyword-only `default_union: bool | None = None`. An omitted
override inherits the instance preference. Capture it once per call.
This setting affects SPARQL matching only.

```python
ask = "ASK { ?s <https://example.org/name> ?o }"
assert not ds.query(ask)                       # Only the survey copy remains
assert ds.query(ask, default_union=True)
assert not ds.query(ask)                       # The override was local
```

- Explicit query dataset clauses take precedence. `FROM` builds an RDF
  merge with blank nodes kept distinct between source graphs. The live
  union preserves shared blank nodes. `FROM NAMED` alone gives an empty
  query default. `GRAPH ?g` ranges over existing named graphs, including
  blank-node names in SPARQL 1.2. A missing graph fails to match even
  an empty graph pattern.
- A SPARQL 1.2 pattern such as `?claim rdf:reifies <<( ?s ?p ?o )>>`
  can bind the components of the term above. `LANGDIR(?o)` yields
  `"ltr"`. Query results and update templates retain term identity.
- Resolve reads and writes separately. `USING` clauses select the dataset
  for `WHERE`. Otherwise `WITH` selects its default graph when present.
  Templates target the explicit `GRAPH`, then `WITH`, then the stored
  default. Union matching can change the solutions. It cannot turn an
  unqualified deletion into deletion from all graphs.
- `CLEAR` empties graphs. `DROP` removes named graphs and restores an
  empty default when needed. SPARQL 1.2 `LOAD` merges the input dataset.
  `LOAD … INTO GRAPH` fails on input containing named graphs. Validate
  this before writing. Apply the grammar of each operation to graph
  targets, including those restricted to IRIs.

These are design targets based on working drafts. Recheck the grammar
and evaluation rules at release. Keep SPARQL 1.1 behaviour covered in
its own tests. [SPARQL 1.2 Query](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
and [SPARQL 1.2 Update](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/).

## Alternatives and consequences

Keeping inheritance lets a graph algorithm receive quads unexpectedly.
A mutable mapping hides creation behind `setdefault` and copying behind
assignment. A read-only mapping of writable views can mutate a graph
before augmented assignment raises. Explicit methods expose those effects
and cost a few more names. Requiring four positions for every deletion
would catch old calls. We prefer a single rule for matching and deletion.

The largest migration risk is silent. **In 7.x, three-term removal and
quad matching span all graphs.** Add a fourth `None` to retain that scope.
Replace `graph(name)` with `get_or_create_graph(name)`, `graph()` with
`create_graph()`, and `graphs()` with `named_graphs()` plus the default
view when needed. A library accepting a graph must choose a view or support
datasets explicitly. Move callers off `ConjunctiveGraph` and the global
union switch before removing them in v8.

Before release, run the two-graph example under both union preferences
and verify that matching and removing each pattern touch exactly the same
quads. Exercise empty graphs, the old default IRI as a real name, a blank
node shared across graph and term positions, and the reification example
through parse, query, update, copy and serialization. Repeat the same
observations on each supported execution path.
