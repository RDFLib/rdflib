# The Dataset interface in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 6 December 2026 for maintainer and community review.
    Examples describe the proposed v8 interface.

## Scope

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

## Specification

Give `Dataset` its own interface. A dataset contains one permanent unnamed
default graph and zero or more named graphs. A graph name is an `IRI` or
`BlankNode`. A quad records one asserted triple's membership in one graph.
The dataset also records empty named graphs, which contribute zero quads.
These are the semantics a caller can request from RDFLib. The
[Store proposal](store.md) describes how plugins provide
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
matches = set(ds.quads((*t, None)))
assert matches == {(*t, DEFAULT_GRAPH), (*t, ex.survey)}
assert {(s, p, o) for s, p, o, _ in matches} == {t}

ds.remove(t)
assert t in survey
assert t not in ds.default_graph
assert (*t, None) in ds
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
asserted quads. `len(ds)` counts them. Use `add` for one statement and
`add_many` or `+=` for an iterable. Apply the three- or four-position
rule to each item. A wildcard in a statement to insert raises `TypeError`.
A caller can feed an emitted quad straight back to any quad operation,
including removal.

```python
ds.add_many([
    (ex.bob, ex.name, Literal("Bob")),
    (ex.carol, ex.name, Literal("Carol"), ex.survey),
])
```

Use the streaming batch rules of the [Store](store.md).
Return the receiving dataset. Retain the v7 quad-routing behaviour of
`Dataset.addN()` as a [deprecated adapter](../../migration/v8.md#bulk-addition)
in v8 and remove it in v9.

`DEFAULT_GRAPH` is a public, pickle-stable singleton outside the RDF term
space. `ds.default_graph.identifier is DEFAULT_GRAPH` and the same marker
occupies the fourth position of its quads. Every legal graph name remains available, including
`IRI("urn:x-rdflib:default")`. An interchange format represents the
default graph using its own syntax. The marker never appears as RDF data.

### Namespace management

Provide `ds.namespace_manager`, `ds.namespaces()`, `ds.bind()` and
`ds.unbind()` directly on Dataset. Follow the [namespace rules](namespaces.md)
for aliases, imported hints, binding conflicts and removal. Accept the
same `bind_namespaces` constructor option as Graph. For example,
`Dataset(bind_namespaces="none")` starts without built-in bindings.

The dataset, its default graph and its named views share effective
bindings. A change through one view is visible through the others.
Apply the initial binding strategy once. Creating, retrieving or listing
graphs must never install additional prefixes. SPARQL still requires
declarations or [explicitly supplied prefixes](sparql-processor.md#resolve-prefixes-at-preparation).
A [transaction](transactions.md) keeps its own changes isolated.

### Working with graphs

| Operation | Contract |
|---|---|
| `ds.default_graph` | A live, writable view that always exists |
| `ds.get_graph(name)` | Return the named view, or `None` when absent. Lookup has no side effects. |
| `ds.has_graph(name)` | Test existence, including a recorded empty graph |
| `ds.create_graph(name)` | Register an empty graph and return its view. Raise `ValueError` if present. |
| `ds.create_graph()` | Create a graph with a fresh `urn:uuid:` IRI |
| `ds.get_or_create_graph(name)` | Return the existing view or create the graph and return its view |
| `ds.named_graphs()`, `ds.graph_names()` | Iterate named views or their names, including empty graphs |
| `ds.replace_graph(name, source)` | Copy the source triples into the named graph, replacing its contents or creating it. Return its view. |
| `ds.remove_graph(name)` | Drop the named graph and its triples. Raise `KeyError` if absent. |

Use `ds.graph_names()` when only names are needed. A Store can supply
them without constructing graph views. Both iterators cover each named
graph once and exclude the default. Use `ds.has_graph(name)` to test
existence or check `ds.get_graph(name) is not None`. An empty graph is
false in a truth test. None of these reads registers a graph.

Named operations take names. Pass `g.identifier` to select a named graph
and pass `g` as a source to copy its contents. A graph object in a name
position raises `TypeError`. The default marker is only a selector in quad
operations.
If a plugin cannot retain empty graphs, an operation that would create
one raises an unsupported-operation error. Callers can still add a named
quad directly when the plugin supports it. If a removal would empty a
named graph and the backend cannot retain that slot, decline the removal
before writing. This includes wildcard removal across multiple graphs.
When the caller intends to drop the graph, use `remove_graph` explicitly.
SPARQL graph management follows its own language rules.

Views follow their graph's slot in the [same Store session](graph.md#distinguish-a-handle-from-its-contents).
Clearing a graph retains its name. Dropping it leaves an existing view
empty. Reading the view leaves the name absent. Writing a triple through
the view creates the graph again. If another caller recreates the graph
first, the old view sees its new contents. Transaction views still expire
when their scope ends.

The default view supports
`ds.default_graph += triples` and the other [in-place Graph operators](graph.md#graph-set-operators)
(`-=`, `|=`, `&=` and `^=`) by accepting the write-back of the view
itself. Assigning a different graph raises `AttributeError`.

Use `g = ds.get_or_create_graph(name)` followed by `g += source` to append.
Replacement accepts a graph or iterable of triples. It must handle a source
that reads the target, including a generator filtering the dataset's quads
and yielding triples.
Replacement is atomic. A confirmed failure preserves the previous contents
and earlier edits in the caller's transaction. A lost reply may leave the
caller unsure which complete version is visible. Report that uncertainty
separately. An implementation unable to provide atomic replacement must
decline before clearing the target. Ordinary streaming import can retain
a successfully processed prefix on error.

Use [`ds.transaction()`](transactions.md#pass-a-graph-from-the-transaction)
on a supporting Store to group operations. Work through the Dataset
returned by the context manager. It preserves the original query settings
and expires on exit. Existing views on the same session cannot access
the Store until the transaction finishes.

### Copying and quad operators

Use `ds.copy()` for an independent, editable in-memory dataset. Copy all
asserted quads and all graph declarations, including empty named graphs.
Copy namespace preferences and hints, the base IRI and `default_graph_scope`
so that later changes on either side stay local. The copy has its own
Store and does not share the source's transaction or commit it.

**Operators combine statements.** Compare all four positions of each
asserted quad. The same triple in two different graphs gives two distinct
quads, regardless of the SPARQL read scope. Both copying and combining
preserve RDF terms, including the identity of a blank node shared across
graph names, triples and nested triple terms.

For two datasets `a` and `b`, each of these expressions returns a new
independent in-memory dataset with a permanent default graph. Its named
graphs are exactly the names that occur in the resulting quads.

- `a + b` and `a | b` keep quads present in either dataset.
- `a & b` keeps quads present in both.
- `a - b` keeps quads present only in `a`.
- `a ^ b` keeps quads present in exactly one dataset.

The corresponding in-place operators `+=`, `|=`, `&=`, `-=` and `^=`
produce the same quads in the existing dataset. They keep its settings
and all its registered names, even when the last quad in a graph is
removed. Register new names only for inserted quads. Use `remove_graph()`
to drop a name. The [rules for Stores that cannot retain empty graphs](#working-with-graphs)
apply before writing.

For example, suppose `a` contains one quad in `ex:people` and an empty
graph `ex:archive`. Each row starts with the original `a`.

| Operation | Quads afterwards | Named graphs in the result |
|---|---|---|
| `a.copy()` | The original quad | `ex:people` and `ex:archive` |
| `a + a` | The original quad | `ex:people` |
| `a - a` or `a ^ a` | None | None |
| `a -= a` or `a ^= a` | None | `ex:people` and `ex:archive` |

`destination += source`, `destination += iter(source)` and
`destination.add_many(source)` all add the same statements. None imports
empty graph declarations from `source`. This keeps `+=` consistent for
all iterables. Separate `add_dataset()` and `merge()` methods are deferred.

See the [migration guide](../../migration/v8.md#dataset-operators) before
using augmented assignment on a persistent dataset.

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
graph. Dataset inputs retain graph membership. A single input document
or isomorphism check uses one blank-node mapping across graph names,
triples and nested terms. Independent document imports allocate fresh
blank nodes. Dataset equality and hashing use object identity. Content
comparison uses dataset isomorphism.

`Dataset.serialize()` defaults to TriG and accepts dataset-capable writers
only. Reject a triple-only format before opening the destination, even for
an empty dataset. A caller chooses the graph explicitly.

```python
ds.serialize(format="trig")
ds.default_graph.serialize(format="turtle")
survey.serialize(format="nt")
```

For a single graph containing all distinct triples, copy the first
three positions of each quad into a separate graph. This discards graph
membership and empty graph names. Later edits to the dataset do not
change the copy.

```python
from rdflib import Graph

snapshot = Graph()
snapshot.add_many((s, p, o) for s, p, o, _ in ds.quads())
snapshot.serialize(format="turtle")
```

Follow the [RDF I/O contract](rdf-io.md) for graph declarations
and streaming failures. Preserve registered empty graphs in TriG. N-Quads encodes statements and
cannot carry an empty graph declaration. Choosing N-Quads requests a
statement-only export. Document that loss. A writer
unable to encode a term must report the limitation before emitting a lossy
substitute. [TriG 1.2 draft](https://www.w3.org/TR/2026/WD-rdf12-trig-20261126/)
and [N-Quads 1.2 draft](https://www.w3.org/TR/2026/WD-rdf12-n-quads-20261120/).

### SPARQL 1.2 query and update

An unqualified pattern reads the stored default graph unless the caller
chooses another scope. Set `default_graph_scope` on `Dataset` or override
it by keyword on `query` or `update`. Omission inherits the instance
setting. Capture the choice once per execution. This affects matching,
including an update's `WHERE`. It leaves graph access, quads, exports
and write targets unchanged.

| `default_graph_scope` | Initial default graph for matching | Stored default only | Named only |
|---|---|---|---|
| `"stored"` (default) | Stored default graph | Visible | Hidden |
| `"named_union"` | Union of all named graphs | Hidden | Visible |
| `"all_union"` | Union of the stored default and all named graphs | Visible | Visible |

The last two columns refer to triples present only in the indicated
part of the dataset. Both unions collapse duplicate triples and preserve
the identity of a blank node shared across graphs. An empty set of named
graphs gives an empty named union. A triple that is also in a named graph
remains visible there even if the stored default contains another copy.

```python
# Continue the examples. Alice is in the survey and Bob is in the default.
alice = "ASK { <https://example.org/alice> ?p ?o }"
bob = "ASK { <https://example.org/bob> ?p ?o }"
assert not ds.query(alice)
assert ds.query(alice, default_graph_scope="named_union")
assert not ds.query(bob, default_graph_scope="named_union")
assert ds.query(bob, default_graph_scope="all_union")
assert ds.query(bob)  # The override was local.
```

[SPARQL Query §13](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
allows different dataset arrangements. [Protocol §2.2.4](https://www.w3.org/TR/2026/WD-sparql12-protocol-20261120/)
leaves the dataset to the implementation in the absence of an explicit
selection. Only `"named_union"` corresponds to the feature
[`sd:UnionDefaultGraph` in Service Description §4.4.7](https://www.w3.org/TR/2026/WD-sparql12-service-description-20261202/).
This matches [Jena TDB](https://jena.apache.org/documentation/tdb/datasets.html)
on which graphs participate. The inclusive option supports callers
accustomed to [RDF4J's unconfigured statement matching](https://github.com/eclipse-rdf4j/rdf4j/blob/main/core/queryalgebra/evaluation/src/main/java/org/eclipse/rdf4j/query/algebra/evaluation/impl/evaluationsteps/StatementPatternQueryEvaluationStep.java#L688-L732).
These comparisons concern graph selection alone.

A **union** lets a query join facts about a shared blank node. An
[RDF merge](https://www.w3.org/TR/2026/CRD-rdf12-semantics-20260924/)
separates the blank nodes from different source graphs. Test this by
putting `(_:b, :p, :a)` in one graph and `(_:b, :q, :c)` in another
using the same blank node. `ASK { ?x :p :a . ?x :q :c }` succeeds over
either union and fails over a merge of those two sources.

- Explicit query dataset clauses override the local scope. `FROM` builds
  the default by RDF merge. `FROM NAMED` alone gives an empty query
  default in every mode. An explicit protocol dataset takes precedence
  over conflicting query clauses. `GRAPH ?g` ranges over the selected
  named graphs, including blank-node names in SPARQL 1.2. A missing
  graph fails to match even an empty graph pattern.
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

## Graph views and migration

Expose live graph handles only for the default graph and named graphs.
A wildcard quad scan already covers every graph. Callers can stream
each membership or collect distinct triples when they need them. A live
combined graph would also need rules for mutation, paths and serialization.
SPARQL can still combine graphs for matching without exposing another
graph handle.

The largest migration risk is silent. **In 7.x, three-term removal and
quad matching span all graphs.** Add a fourth `None` to retain that scope.

### Legacy graph access

Deprecate `graph()`, `add_graph()` and `graphs()` in v8 for removal in v9.
Emit `DeprecationWarning` at the call site. Retain the v7 calling conventions,
return values and effects in these adapters wherever compatible with the
new graph model.

| Legacy call | Migration |
|---|---|
| `ds.graph()` or `ds.add_graph(None)` | Use `ds.create_graph()` for a fresh name. |
| `ds.graph(name)` or `ds.add_graph(name)` | Use `ds.get_or_create_graph(name)` to allow creation or `ds.get_graph(name)` for lookup alone. |
| `ds.graph(source)` or `ds.add_graph(source)` with a Graph | Select the target by `source.identifier` and append the source triples. Preserve existing target triples. |
| `ds.graphs()` | Use `ds.named_graphs()` and include `ds.default_graph` separately when needed. |

Keep the legacy `graphs(triple)` filter and default-view behaviour during
migration. Use `ds.quads((*triple, None))` to find actual memberships.
An import through a legacy Graph argument must never call `replace_graph`.
The [default marker](../../decisions/20261217-default-graph.md) rule applies
throughout v8. An IRI spelling alone cannot select the default graph.

Remove the already deprecated `contexts()`, `default_context` and
`identifier` in v8. Use explicit graph enumeration and `default_graph`.
A Dataset has no graph identifier. Remove `ConjunctiveGraph` and the global
union switch in v8. For triple operations such as `triples()`, `value()`
or `cbd()`, select a graph first. Libraries that accept datasets must
handle their quad interface explicitly.

Remove the inherited `get_context()` in v8 with the
[separation of Dataset from ConjunctiveGraph](https://github.com/RDFLib/rdflib/issues/3302).
The old method could return a writable handle without registering a
missing name. Use `ds.get_graph(name)` for lookup and handle `None`
explicitly. Use `ds.get_or_create_graph(name)` when an empty graph
should exist immediately. To defer creation until the first statement,
add the quad directly with `ds.add((s, p, o, name))`.

### Legacy union configuration

Preserve the old Dataset constructor option in v8 with a deprecation
warning. Map `default_union=True` to `"all_union"` and `False` to
`"stored"`. Reject both keywords together. Keep the deprecated boolean
property for those two scopes. Reading it under `"named_union"` raises
a clear error pointing to `default_graph_scope` because neither boolean
represents that scope. Remove the legacy option and property in v9.
The per-call interface is new and needs only the explicit scope.

## Acceptance checks

- Start with `bind_namespaces="none"`. Bind through the Dataset, rebind
  through a named view and unbind through the default. Check all views
  after each change and after creating, looking up and enumerating graphs.
  Verify that these operations never introduce built-in prefixes.
- Compare the names from both iterators with an empty graph present.
  Verify existence and lookup before and after clearing, dropping and
  recreating the graph. Try recreation through both a saved view and a
  second handle. A saved transaction view must fail after exit.
- Copy a dataset containing an empty graph and a blank node shared
  across a graph name and a nested term. Verify term identity and change
  data, bindings, base and scope on each side independently. Check that
  copying inside a transaction leaves the source transaction open.
- Check each operator against the corresponding set operation on quads
  under all three read scopes. Include identical triples in different
  graphs, distinct lexical forms and empty names on each side. Verify
  the table above and check that new results leave both inputs unchanged.
- Repeat in place with a saved graph view and a second reference to the
  receiver. Check that both see the changes. Compare all three ways to
  add a source with an empty graph. On a Store unable to retain an emptied
  name, verify that the operation fails before any changes.
- Exercise each legacy adapter and its warning. Import a Graph into a
  nonempty target with the same name and retain both sets of triples.
  Compare filtered `graphs(triple)` results with v7, including the default
  view. Check that removed members are absent, including `get_context`,
  and triple operations work on explicitly selected views.
- Start with a missing name. Verify that `get_graph` returns `None` and
  leaves the name absent. Add a quad directly and check that the graph
  now exists with that triple. For another missing name, check that
  `get_or_create_graph` immediately registers an empty graph.

Before release, run the two-graph example under all three read scopes
and verify that matching and removing each pattern touch exactly the same
quads. Test a stored-only triple, a named-only triple and a duplicate
across the two, including a dataset with no named graphs. Verify the
legacy boolean mappings, warnings and conflicting-keyword error.
Apply each in-place operator directly to `ds.default_graph`. Verify
that the write-back succeeds and all named graphs remain unchanged.
Exercise empty graphs, the old default IRI as a real name, a blank
node shared across graph and term positions, and the reification example
through parse, query, update, copy and serialization. Repeat the same
observations on each supported execution path.

## Related architecture decisions

- [Separate Graph and Dataset](../../decisions/20261217-graph-and-dataset.md)
- [Compare graphs by the handles they represent](../../decisions/20261217-graph-identity.md)
- [Represent the default graph with a dedicated marker](../../decisions/20261217-default-graph.md)
- [Make transaction participation explicit](../../decisions/20261217-transactions.md)
- [Guarantee atomic replacement](../../decisions/20261217-atomic-replacement.md)
