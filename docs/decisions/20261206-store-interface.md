# A dataset-aware Store interface for RDFLib 8

!!! note "Status"
    Proposed on 6 December 2026. The transition through v8 and retirement
    of the legacy interface in v9 require maintainer and plugin review.

## Context

The [Dataset decision](20261206-dataset-interface.md) defines which
statements a caller can see or change. A store must be able to answer two
different questions about a triple shared by two graphs. Which graphs
assert it? How many matches does a single SPARQL triple pattern produce
over their union? The first answer contains two graph keys. The second
is one.

Today `Store.triples` pairs each triple with an iterator of contexts.
Some stores report every context even on a scoped lookup. Others yield
one row per quad. A SPARQL endpoint may expose only a service-defined
default graph, and the corresponding plugin can return no membership
information at all. Counting rows or flattening context iterators gives
different answers depending on the plugin.
[Released Store](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/store.py),
[SPARQLStore](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/plugins/stores/sparqlstore.py)
and [Oxrdflib 0.5.0](https://github.com/oxigraph/oxrdflib/blob/v0.5.0/src/oxrdflib/store.py#L102-L187).

## Decision

Introduce a versioned dataset storage interface in v8. New plugins can
implement it directly. RDFLib selects the interface once when binding a
store. Existing plugins enter through a legacy adapter. All graph views,
dataset operations and local evaluation use the same bound store, including
any transaction or audit wrapper supplied by the caller.

Keep graph-only storage available to `Graph`. A plugin can support selected
dataset operations without implementing a SPARQL engine, transactions or
an empty-graph catalogue. An operation that the plugin and its adapter
cannot implement faithfully raises an explicit unsupported-operation error.
Report known capability gaps before starting a write. In a streaming
batch, check each item before admitting it. An unsupported late item can
leave a prefix unless atomicity was requested. Check atomic operations as
a whole. See [plugin binding](20261207-plugin-architecture.md).

### The minimum vocabulary

An exact graph key is an IRI, a blank node or the distinguished default
key. `None` is a wildcard in patterns. A scan across all keys preserves
each matching graph membership.
The storage interface takes keys and RDF terms directly. RDFLib resolves
public shorthands and constructs graph views above this interface.

The following signatures describe the proposed responsibilities. A
concrete plugin can offer optimised implementations of derived operations.

```python
from rdflib.typing import GraphName, Object, Predicate, Subject

GraphKey = GraphName | DefaultGraph       # DEFAULT_GRAPH is the sole value of DefaultGraph
Quad = tuple[Subject, Predicate, Object, GraphKey]
QuadPattern = tuple[Subject | None, Predicate | None, Object | None, GraphKey | None]

class DatasetStore(Protocol):
    def quads(self, pattern: QuadPattern) -> Iterator[Quad]: ...
    def graph_names(self) -> Iterator[GraphName]: ...
    def add_quads(self, statements: Iterable[Quad]) -> None: ...
    def remove_quads(self, pattern: QuadPattern) -> None: ...
    def create_graph(self, name: GraphName) -> None: ...
    def drop_graph(self, name: GraphName) -> None: ...
```

The sketch covers dataset access. See [Store lifecycle and transactions](20261215-store-lifecycle-and-transactions.md)
for session ownership and [namespace bindings](20261207-namespaces.md)
for prefix management. Put transaction control, native query execution
and atomic replacement behind explicit optional interfaces.
Register support by interface version and capabilities, since an existing third-party plugin
may already have a method called `quads` with different semantics.

| Operation | Required observation |
|---|---|
| Quad scan | Each matching asserted membership appears once. An exact key restricts both the lookup and the emitted key. |
| Named graph enumeration | Each existing name appears once. Include registered empty graphs. Enumeration causes no writes. |
| Insert | Repeated insertions of a quad have the same effect as one. A first statement establishes its named graph. |
| Pattern deletion | Remove exactly the memberships visible to the equivalent scan. Preserve registered graph names on clear. |
| Create and drop | Create fails on an existing name. Drop removes the name and its memberships. Both take named keys only. |

Allow native `quad_count`, graph existence and graph-local triple scans.
An adapter can derive these from exact quad scans and the graph catalogue.
For SPARQL union matching, an executor can deduplicate the selected
triples by RDF term identity or use a native optimization. A set-based
fallback needs memory proportional to the distinct matches. Never use
deduplicated triples to reconstruct graph memberships.

### RDF 1.2 term identity

The store accepts the same RDF 1.2 terms as the graph interface. Keep
the ordinary subject and predicate restrictions. The object type also
admits literals and nested triple terms. A storage engine can intern
components or use native values as long as equality, matching, counts,
deletion and a reopen preserve these properties.

- Store a triple term structurally and recursively. Indexing the inner
  triple never creates an asserted membership. Deleting an assertion
  leaves terms describing it intact. A reifier has its own identity.
- Keep literal lexical form, datatype, language tag and base direction
  as required for RDF term identity. Values that compare equal under a
  SPARQL numeric operation may represent distinct RDF terms. Preserve
  the RDF terms delivered to the store.
- Maintain blank-node identity across names, statements and nested terms
  within a dataset. Allocate fresh blank nodes at independent import
  boundaries. Preserve sharing across batches from the same import.
- Keep N3 formula membership separate from asserted data, even when a
  formula and an asserted graph share an identifier. A formula-aware
  extension supplies that distinction. A scan of asserted quads excludes
  formula-only statements. An asserted N3 implication can itself have
  formula operands. Carry those assertions through an extended N3 path
  outside the standard RDF positions. Reject an unsupported formula
  import before presenting it as an ordinary dataset.

For example, replacing `"Alice"@en--ltr` with `"Alice"@en--rtl` inside a
triple term produces a distinct term. After indexing both, deleting one
outer quad must leave the other queryable. A backend may choose its own
physical encoding. Converting either term to an ordinary string loses
information required for equality and query evaluation.
[RDF 1.2 Concepts, candidate draft of 16 November 2026](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).

### SPARQL 1.2 execution

The processor owns the grammar, algebra and choice of query dataset.
For example, it can match a nested triple pattern by scanning candidate
quads then binding components recursively. A native implementation may
push that match into an index. Both paths must produce the same bindings,
including triple terms and directional literals, and preserve solution
multiplicity after graph matching.

Replace the overloaded `queryGraph` argument in the new execution interface
with an explicit request. It carries the query or update and its language
version, initial bindings and namespaces, dataset selection, and the
initial read scope. An update also carries its write destination policy.
Explicit SPARQL clauses control their respective scopes. The evaluator
resolves variable graph targets for each solution. It must keep an
unbound variable distinct from a wildcard deletion.

- Carry the [requested read scope](20261206-dataset-interface.md#sparql-12-query-and-update)
  explicitly. Distinguish the stored default, the named union and the
  inclusive union. To derive the named union, exclude the default key
  before deduplicating triples. Subtracting default triples afterwards
  loses statements shared with named graphs. Preserve shared blank nodes.
  Keep `GRAPH ?g` access to named graphs, including blank-node names in
  SPARQL 1.2. Bare inserts still target the stored default in the absence
  of `WITH`. A service advertising `sd:UnionDefaultGraph` describes the
  named union alone. Require separate evidence for the other scopes.
- A native engine must preserve the request's scope, version, bindings
  and term semantics. An endpoint can choose its own default dataset.
  A generic endpoint query therefore cannot prove that a statement
  belongs to the stored default graph. Without an exact access path,
  decline operations such as a provenance-preserving export.
- Delegate when supported, otherwise evaluate locally over exact reads
  and writes where possible. Decline before execution if neither path
  can satisfy the request. Once a remote write might have executed,
  propagate an uncertain outcome to the caller. Retrying locally could
  apply the update twice. Quarantine a pending batch with an unknown
  outcome. Later reads, commits and close operations cannot resubmit it.

An exact remote scan also needs reusable blank-node identities. A
[SPARQL result label](https://www.w3.org/TR/sparql12-query/#BlankNodes)
can be meaningful only within one result. Combining independent scans
can invent joins or miss real ones. Require a stable backend mapping for
bound lookups, removals and reusable graph names. A single coherent
snapshot can suffice for a read-only local join. It cannot by itself
address a later remote deletion. Delegate the complete operation where
possible or decline the affected contract. Preserve audit and transaction
wrappers when delegating.

For native results, preserve the term kind, recursively encoded components
and string direction through result decoding. Validate with `LANGDIR`,
`TRIPLE`, `SUBJECT`, nested patterns and a variable graph target.
Track the working drafts of [Query](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/),
[Update](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/),
[Protocol](https://www.w3.org/TR/2026/WD-sparql12-protocol-20261120/)
and [JSON results](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/).

### Capabilities and failure behaviour

Report capabilities for the opened store, including remote configuration.
Distinguish exact membership reads, writes, empty-graph retention,
supported RDF terms and graph keys, atomic operations and native query
and update versions. A read-only endpoint can support exact scans.
A writable endpoint can lack visibility of its physical default graph.
One `graph_aware` flag cannot describe these cases.

On a backend without empty-graph retention, a named quad can still be
inserted directly. A request to register an empty graph must report the
limitation. For ordinary pattern removal, prove that all affected named
slots will survive or decline before any mutation. A preliminary count
without isolation cannot provide that guarantee under concurrent writes.
SPARQL graph management follows its own rules for stores
that discard empty graphs, including successful `CREATE` of a missing name
and successful `CLEAR` or `DROP` of a missing graph in that case.

Each SPARQL update operation needs an atomic execution path, including
multi-graph inserts and clears. A streaming batch alone is insufficient.
Atomic replacement needs a native operation, a staged swap or an isolated
transaction scope such as a savepoint. A store-wide rollback could erase
earlier caller edits. Validate the source and handle aliasing before
destructive work. Apply the same failure test to individual SPARQL update
operations such as `MOVE`, including failure after writing the destination.
Suppressing an error with `SILENT` cannot undo a partial write. Document
transaction guarantees for a whole request separately from each operation.

### Atomic value replacement

Treat [`Graph.set()`](20261207-graph-interface.md#replace-values-atomically)
as one operation on an exact graph, subject and predicate. The default
Memory implementation must support it. Other plugins can opt in for
the graph keys and RDF terms they can handle exactly. Support for
whole-graph replacement and general transactions is assessed separately.

Use a native operation, stage the change and publish it atomically, or
run it in a private transaction. Inside a caller's transaction, use an
operation that can fail independently, such as a savepoint covering
the deletion and insertion. Never commit or roll back the caller's
other edits. A legacy adapter with only independent `remove` and `add`
calls must decline before either call. Restoring a saved copy after
failure can itself fail and exposes intermediate states.

For an exact, writable target, one SPARQL `DELETE/INSERT WHERE`
operation can implement replacement. An optional old-value match allows
insertion when no old value exists. Verify the endpoint's guarantees
and the identity of every supplied term. A fresh blank node in an
insert template cannot identify a supplied existing node. Decline
unsupported cases before sending an update. See
[SPARQL 1.2 Update §4.1.2](https://www.w3.org/TR/sparql12-update/)
for the atomicity of an individual operation.

### Compatibility and persistence

The legacy adapter translates keys into the context objects expected by
the old plugin. It normalises bare names and graph objects, filters extra
contexts on scoped reads and uses exact per-graph scans where necessary.
Only the adapter knows the historical default key and `"__UNION__"`.
Use the same translation for single writes, bulk writes, direct graph
views, parsers and delegated execution. Audit wrappers must observe every
write and retain the identity of the affected graph.

An interface upgrade and a disk-format upgrade are separate decisions.
New storage encodings distinguish the unnamed slot from every RDF name.
For an existing store, interpret the old default key according to its
recorded format. If a legacy backend cannot represent a named graph
called `urn:x-rdflib:default`, reject that operation explicitly. A store
that already merged two graphs needs the original source or an operator's
decision to recover provenance. Opening a store must never trigger an
implicit destructive migration.

Follow the [term persistence proposal](20261207-term-persistence.md)
for exact reconstruction and version checks. A lookup miss must leave
the dictionary unchanged. Verify the storage format before using any
legacy operation that can allocate IDs, including reads. Reconcile
physical memberships when migrating a store with multiple encodings
for the same graph name. Where distinct legacy keys denote one RDF
term, exact lookup and deletion must cover every matching ID. Decline
operations that cannot meet this guarantee until the data is migrated.
Test false, zero and empty literals as bound values. Only `None` is a
wildcard.

### V7 dump and reload

Export with the v7 reader and load the RDF into a fresh v8 store. A
backend may offer direct reopening as an additional capability. The
portable migration path works independently of the v7 key encoding.
Set `rdflib.NORMALIZE_LITERALS = False` in **both** processes, before
opening and reading the v7 source and before parsing the dump in v8.

For one graph, use N-Triples. For a dataset, preserve the default graph,
named graph memberships and blank nodes shared across graphs in one
dataset export. Verify empty named graphs explicitly. A quad-only dump
needs a separate record of those names. See the
[legacy store migration procedure](20261207-term-persistence.md#upgrading-a-legacy-store).

**Migration acceptance check.** With released v7 BerkeleyDB, add
`Literal("01", datatype=XSD.integer, normalize=False)` and
`Literal("1", datatype=XSD.integer, normalize=False)` as objects of
the same subject and predicate. Close the store. In the v7 export
process, check that the N-Triples dump contains both typed spellings.
Load it into a fresh persistent v8 graph, close it, and reopen the v8
graph in a fresh process. Check the following observations.

- `g.objects(s, p)` yields exactly two literals with datatype
  `XSD.integer` and lexical forms `"01"` and `"1"`.
- Each fully bound triple lookup finds its own term. An exact lookup
  for `"001"^^xsd:integer` misses.
- On separate copies, deleting either term leaves the other retrievable.

## Alternatives and rollout

| Option | Tradeoff |
|---|---|
| Keep the existing Store contract indefinitely | Lowest immediate plugin cost. Context objects, implicit query scope and unreliable membership recovery remain part of every future integration. |
| Require every plugin to switch in v8 | A single implementation path at release. Applications must coordinate upgrades across all stores and wrappers at once. |
| Introduce the new interface and adapt old plugins in v8 | Recommended. RDFLib carries one compatibility adapter and two plugin contracts during migration. Plugin authors can test against observable behaviour before switching. |

In v8 publish a plugin migration guide and reusable conformance tests.
Deprecate legacy dataset dispatch at plugin registration or initialisation,
once per plugin. Exercise direct and adapted stores against the same
fixtures. Target removal of legacy dataset dispatch in v9 after verifying
that supported plugins have a migration path and their v7 data can be
exported and reloaded. Version each backend's on-disk format independently.

## Acceptance checks

1. Put the same triple in the default and a named graph. Verify two quads
   and one result per exact scan. A single matching SPARQL triple pattern
   under `"all_union"` yields one solution. Remove the default copy and
   verify the named copy remains. Repeat with a graph named by the old IRI.
2. Reopen a persistent store with an empty graph, a shared blank node
   and nested directional terms. Check graph existence, exact lookup,
   isomorphism, counts, clearing and dropping independently.
3. Run the Dataset examples through Memory, a reopened persistent store,
   an audit wrapper and a remote adapter. Check local and delegated
   results and update destinations under all three read scopes.
4. Inject an invalid late source term and a confirmed write failure.
   Verify the old graph and earlier uncommitted edits survive both.
   Lose the reply to a remote replacement and verify that the caller
   sees an uncertain outcome, only one write was attempted and the graph
   contains one complete version. Test a read-only backend and a service whose
   configured default is a union. Unsupported scopes must be observable.
5. For value replacement, inject failure after deleting multiple old
   values but before inserting the new one. Check independent readers
   during the operation and after failure. Repeat inside a transaction,
   catch the error and commit an earlier unrelated edit. Verify the old
   values and the earlier edit survive. Test a successful replacement
   followed by outer rollback, an unsupported target with zero writes and
   a lost reply with no replay.
