# Compatibility and migration for RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026. This record coordinates the v8 proposals.
    It does not announce shipped APIs or accept any of the linked records.

## Context

An application can run successfully after an upgrade and silently remove
a different set of statements. An import warning alone cannot detect that.
Conversely, a renamed class can retain exactly the same identity. Treat
source compatibility, observable behaviour, plugin contracts and stored
data as separate migration questions.

## Proposed decision

Prefer one documented meaning for each operation in v8. Preserve old
spellings when a forwarding alias can preserve meaning. Where the same
call changes scope, publish the change prominently and provide an
explicit spelling that works before and after migration where possible.
Keep decisions about physical data independent from Python API versions.

| Area | Proposed v8 treatment | What to review before moving |
|---|---|---|
| Dataset | Separate it from Graph. Three positions select the default graph consistently. | Audit every three-position dataset scan and removal. Add a fourth `None` for all graphs. |
| Graph views | Select the default or a named graph. For distinct triples across graphs, collect the first three positions of each quad in a set. | Replace `graph(name)` with `get_or_create_graph(name)` when creation was intended. Use `get_graph(name)` for lookup alone. |
| Value replacement | [`Graph.set()` and `Resource.set()` replace values atomically](20261207-graph-interface.md#replace-values-atomically). | Check Store support for the target graph and terms. A plugin that can only delete and insert independently now fails before writing. |
| Graph comparisons | [Compare graph handles](20261207-graph-interface.md#distinguish-a-handle-from-its-contents) and remove implicit ordering. | Audit graph keys in sets and dictionaries. Supply a [sort key](#graph-comparisons). |
| Graph set operators | [Augmented assignment](#graph-set-operators) can now write through a graph view. | Audit intersections and symmetric differences for unintended deletions, and unions for unintended additions. |
| Collections | [Edit shared lists in place by head](20261208-collection-interface.md#edit-a-shared-list-in-place). | Deleting or clearing a shared tail can leave another list malformed. Copy the chain before editing if it needs to be independent. Clearing a non-nil head retains `rdf:rest rdf:nil`. Audit raw-triple checks, constructor writes and malformed inputs. |
| Resources | [Select a single graph](20261208-resource-interface.md) before navigating or editing. | Replace inherited dataset-wide resource access. Check callers relying on implicit ordering, equality across graphs or conversion of missing-value defaults. |
| Lookup errors | Rename [`UniquenessError` to `MultipleMatchesError`](20261208-resource-interface.md#how-many-matches-are-allowed). Keep the old name as a deprecated alias until v9. | Update imports and handlers. Both names identify the same exception class in v8. |
| Empty graphs | Keep declarations separate from quads. | Use TriG for complete interchange. Review statement-only exports and backend support. |
| SPARQL prefixes | [Resolve prefixes explicitly](20261207-sparql-processor.md#resolve-prefixes-at-preparation) for queries and updates. | Audit undeclared prefixes, including built-ins. Add `PREFIX` or supply `init_ns` at preparation. |
| Terms | Introduce `IRI` and `BlankNode`. Deprecate `URIRef` and `BNode` in v8 and remove them in v9. Keep the three legacy base classes in v8. | Replace datatype strings with IRI terms, such as `datatype=XSD.integer`. Audit concrete subclasses, lexical normalization, generic JSON encoding and implicit string operations. Final classes and literal representation await review. |
| Stores | Introduce the dataset-aware interface alongside a legacy adapter. | Verify exact reads and writes, empty graphs, scoped identities and atomic operations. Review retirement after downstream adoption. |
| Store lifecycle | [Move session ownership to Store](20261215-store-lifecycle-and-transactions.md). Deprecate Graph and Dataset lifecycle forwarding for removal in v9. | Audit `open`, `close`, `destroy`, `commit` and `rollback`. Distinguish batching and undo from transactions. Pass a graph from the transaction to helpers. |
| Parsing and plugins | Preserve the public entry points and existing plugin roles. | Check graph isolation, streaming requirements, plugin collisions and profile metadata. |
| External access | Propose grants for indirect retrieval and separate authority for remote execution. | Inventory JSON-LD contexts, redirects, federation, dataset clauses and remote updates. |
| Persistent data | Document backend-specific compatibility and verify a copy first. | Record Python and backend versions. Reconcile graph names, memberships, lexical forms and exact keys. |

### What compatibility means in v8

Apply the [public interface policy](20261207-public-api.md) to each
operation. The compatibility goal is a usable migration period for
specific calls. Applications crossing a major release still need an audit.

| Case | Example | Action |
|---|---|---|
| Equivalent name | `Literal.toPython()` | Warn and forward to `to_python()` throughout v8. |
| Compatible legacy call with different inputs | `Graph.addN()` | Warn and retain a dedicated v7 adapter while callers migrate. |
| Same spelling with changed meaning | `Dataset.remove((s, p, o))` | Explain the v8 break and audit call sites. Use a fourth `None` for deletion across graphs. |

Do not warn on every valid three-term v8 removal. A caller's intent
cannot be inferred from the arguments. Include the change in upgrade
notes even if the application runs without warnings.

[Python filters most DeprecationWarning messages by default](https://docs.python.org/3/library/warnings.html#default-warning-filter).
Publish migration examples alongside runtime warnings. Run downstream
tests with `python -m pytest -W default::DeprecationWarning` to expose
warnings, then promote remaining deprecations to errors in a migration
job. A clean run still requires checking graph scope and data round trips.

### Python names

Use [PEP 8 naming conventions](https://peps.python.org/pep-0008/#naming-conventions)
throughout the public Python interface. Use CapWords for classes and
type aliases, snake_case for methods, functions, attributes and arguments,
and uppercase with underscores for constants. Keep established acronyms
such as `IRI` and `SPARQL`. Prefer clear domain names to mechanical
conversion. Retain `Literal.language` and `Literal.direction`. Explain
language tag and base direction in their documentation.

| Old spelling | Preferred spelling in v8 |
|---|---|
| `toPython()` on existing RDF terms | `to_python()` |
| `Graph.addN()`, `Dataset.addN()` | `add_many()` with the appropriate input shape, as described below |
| `prepareQuery()`, `prepareUpdate()`, `processUpdate()` | `prepare_query()`, `prepare_update()`, `process_update()` |
| `initNs=`, `initBindings=` | `init_ns=`, `init_bindings=` |
| `publicID=` on RDF input | `public_id=` |
| `bind(..., override=..., replace=...)` | Choose the [conflict policy](20261207-namespaces.md#binding-conflicts) explicitly. |
| `result.askAnswer` | `result.answer` on ASK results |
| `Dataset(default_union=True)` and `False` | `default_graph_scope="all_union"` and `"stored"` respectively |

Keep pure renames as forwarding aliases throughout v8. For changes
in behaviour, follow the adapter or migration rules for the operation.
Emit `DeprecationWarning` at the caller's use of a deprecated spelling,
name its replacement and specify
removal in v9. Preserve import paths, positional calls, keyword binding,
return values, exceptions and override dispatch. Reject both spellings
of one argument in the same call, including when one has an explicit
default value. Translate once at the public boundary. Never retry an
operation after a plugin raises `TypeError`. Exercise legacy subclasses
and plugins that override only the old spelling.

Inventory exported names, documented attributes and accepted keywords
before release. Include aliases in type information and migration docs.
Test old calls with warnings captured, new calls with warnings promoted
to errors, and internal calls for accidental warnings. Keep external
contracts such as SAX callbacks, vocabulary IRIs, query functions,
wire fields and plugin identifiers intact. A legacy Store signature
belongs in its adapter. A change of behaviour such as replacing the
`addN` quad filter with `add_many` needs migration guidance of its own.

See [SPARQL results](20261207-sparql-results.md), [namespace management](20261207-namespaces.md)
and [datatype conversion](20261207-datatypes.md) for changes to behaviour.

### Graph comparisons

In v7, two graphs with the same identifier compare equal even in
independent stores. In v8, those graphs occupy separate entries in
a set or dictionary. Handles for the same graph in one Store still
share an entry, even as its contents change.

| Intent | Expression in v8 |
|---|---|
| Compare graph handles | `g == h` |
| Compare graph names across stores | `g.identifier == h.identifier` |
| Compare exact triples in small graphs | `set(g) == set(h)` |
| Allow blank-node renaming | `g.isomorphic(h)` |
| Sort named graphs by the text of their names | `sorted(graphs, key=lambda g: str(g.identifier))` |

Replace direct ordering comparisons and unkeyed sorts before upgrading.
The explicit sort key works on v7 too. Choose a key that includes the
term kind if an IRI and a blank node with the same text must sort
separately.

### Graph set operators

In [v7](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/graph.py#L838-L896),
`g |= h`, `g &= h` and `g ^= h` assigned a new graph to `g`. In v8 they
[modify the original graph](20261207-graph-interface.md#graph-set-operators),
just as `+=` and `-=` already do. **On a named graph, this changes the
dataset.** Intersection and symmetric difference can delete stored
triples. Audit these calls before upgrading, even if no warning appears.

To keep the original unchanged, use `g = g | h`, `g = g & h` or
`g = g ^ h` in either version. Both `g + h` and `g | h` remain supported.

Review code that relies on a particular prefix after combining graphs.
In v7 a union could assign `ex` and `ex1` to conflicting namespaces in
either order. In v8 [new graphs inherit hints](20261207-namespaces.md#combining-graphs).
Bind the desired prefix on the result if the inputs disagree. In-place
operations leave the receiver's namespace configuration unchanged.

In v8, `g * h` and `g *= h` still produce a separate intersection and
emit a caller-facing `DeprecationWarning`. Remove both in v9. Replace
`g * h` with `g & h` and **replace `g *= h` with `g = g & h`** to preserve
behaviour. Use `g &= h` only when mutation is intended in v8. Check both
deprecated forms with an alias to the original graph and verify one
warning per expression.

### SPARQL prefixes

In v7, `g.query(text)` could resolve a prefix from the graph or RDFLib's
built-in namespaces. In v8, declare each prefix in the SPARQL text to
make it portable across both versions. To reuse the graph's bindings,
pass `g.query(text, init_ns=g.namespace_manager)`. To fix the meaning
independently of imports, pass a mapping such as `init_ns={"ex": ex}`.
The same choices apply to Dataset and to updates. For a prepared
operation, supply the prefixes when preparing it.

The deprecated `initNs` spelling follows the v8 rules. An empty mapping
now supplies no prefixes. A manager includes only its effective bindings,
so [conflicting imports](20261207-namespaces.md#imported-prefixes) may
require an explicit choice even when the v7 call succeeded.

### Bulk addition

In v8 keep the two `addN()` methods for v7 callers, with a caller-facing
`DeprecationWarning` and removal in v9. Neither is a simple alias.
Leave the legacy Store plugin hook on its own compatibility schedule.

- [Graph.addN in 7.6](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/graph.py#L633-L643)
  filters quads by Graph context and identifier object identity. Preserve
  the filter in the adapter only. Even an equal, separately constructed
  identifier can be skipped. Use `g.add_many(triples)` for triples already
  selected for this graph. Blindly discarding contexts can import
  unrelated statements.
- [Dataset's inherited addN](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/graph.py#L2267-L2290)
  routes quads using legacy context objects or identifiers. Preserve
  routing on the deprecated path. In particular, translate a legacy
  default context as the default slot. Keep the old reserved identifier
  convention confined to legacy inputs. On the new path an ordinary
  graph name always denotes a named graph. Pass v8 graph keys to
  `ds.add_many(quads)`, or use triples for the default graph.

```python
# Migrate a batch whose every triple belongs to the receiving graph.
g.add_many(triples)

# Retain all memberships, including default graph statements.
target.add_many(source.quads())
```

Test one-shot iterables, mixed contexts, an equal but distinct identifier,
default and named destinations, return identity, warning location and a
late failure. Use the same cases against v7.6 and the v8 adapters.
Coordinate with [issue #3353](https://github.com/RDFLib/rdflib/issues/3353)
and [the v8 tracker](https://github.com/RDFLib/rdflib/issues/3302).
The tracker mentions changing the shape of `addN` itself. This proposal
gives the new operation a distinct name to preserve existing calls.

### Audit the calls that can succeed with different results

```python
# Match and remove all occurrences, including those in named graphs.
matches = list(ds.quads((s, p, o, None)))
ds.remove((s, p, o, None))

# In the proposed v8 interface these operate on the default graph alone.
matches = list(ds.quads((s, p, o)))
ds.remove((s, p, o))
```

Use the [Dataset migration notes](20261206-dataset-interface.md) for
other scope changes. A mechanical rewrite cannot tell whether the caller
wanted a default occurrence or every occurrence. Start with a report of
candidate call sites. Automate an edit only where intent is established.
A deprecation cycle is suitable for a true alias. Carrying two implicit
meanings for one removal call would make reviews and examples ambiguous.

### Update term imports and trusted archives

Replace `URIRef` with `IRI` and `BNode` with `BlankNode` in imports from
both `rdflib` and `rdflib.term`. The [v8 aliases](20261207-rdf-term-model.md#iri-and-blank-node-naming)
refer to the same classes. Review diagnostics, representations and code
that inspects class names. Keep SPARQL `BNODE()` and wire labels unchanged.

Before removing the aliases in v9, provide a [trusted archive reader](20261207-term-persistence.md#class-name-compatibility)
for both old names. Use it to re-save trusted v7 archives during the v8
migration. Ordinary loading through the aliases can fail if deprecation
warnings are errors. Preserve the originals for applications still on v7.

### Keep backend limitations visible

The [pickle compatibility guidance](../persistence.md#pickle-compatibility-across-python-versions)
applies to the existing BerkeleyDB implementation and other plugins that
index pickle bytes. The Python protocol dependency is an implementation
constraint. No v7 format change is proposed here. The [persistence
proposal](20261207-term-persistence.md) describes future storage and a
verified migration process. An already mixed store needs reconciliation.
A clean copy with one known encoding does not prove mixed-store recovery.

### Integrated exercise

The disposable prototype at `1613ac02` on
`edmond/prototype-term-interning`, in `prototypes/v8`, combines the
[term model](20261207-rdf-term-model.md), [graph views](20261207-graph-interface.md),
a SQLite store, a restricted TriG reader and PyOxigraph 0.5.13 for the
example queries and updates. It checks these observable results.

1. Five graph memberships give four distinct triples. Removing the default
   name leaves the survey copy. A default query no longer finds it and a
   union query does.
2. A nested triple pattern joins a shared blank node across graphs and
   returns a directional label. The embedded name remains unasserted.
3. A SPARQL insert, fresh-process reopen and TriG reimport preserve five
   memberships, the empty name and a named graph using the old default IRI.
   The new document allocates a fresh blank node.
4. A failed write rolls back. A native executor that changes an integer
   spelling from `01` to `1` is declined. Its ability to store integers
   alone did not establish suitability for the request.

This exercise uses selected statements and a whole-dataset copy. It
does not establish arbitrary SPARQL support, concurrency, remote execution
or production performance. The same commit contains six architecture
reviews, eighteen independent design briefs and two draft tutorials.
Both tutorial writers could explain the graph examples but needed a
concrete policy API, version keywords and a documented upgrade procedure.

## Release checks

Before accepting a breaking change, give it an owner, a v7 example,
a v8 replacement and a test for the observable difference. Exercise
representative plugins and applications in prereleases. Test documented
examples against the integrated implementation, including strict profile
requests, denied access, partial failures and offline migration. Compare
the [current upgrade guide](../upgrade7to8.md) with accepted decisions
before release. Keep open proposals out of instructions for shipped APIs.
