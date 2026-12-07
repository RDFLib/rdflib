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
| Empty graphs | Keep declarations separate from quads. | Use TriG for complete interchange. Review statement-only exports and backend support. |
| Terms | Introduce `IRI` and `BlankNode`. Deprecate `URIRef` and `BNode` in v8 and remove them in v9. Keep the three legacy base classes in v8. | Audit concrete subclasses, lexical normalization, generic JSON encoding and implicit string operations. Final classes and literal representation await review. |
| Stores | Introduce the dataset-aware interface alongside a legacy adapter. | Verify exact reads and writes, empty graphs, scoped identities and atomic operations. Review retirement after downstream adoption. |
| Parsing and plugins | Preserve the public entry points and existing plugin roles. | Check graph isolation, streaming requirements, plugin collisions and profile metadata. |
| External access | Propose grants for indirect retrieval and separate authority for remote execution. | Inventory JSON-LD contexts, redirects, federation, dataset clauses and remote updates. |
| Persistent data | Document backend-specific compatibility and verify a copy first. | Record Python and backend versions. Reconcile graph names, memberships, lexical forms and exact keys. |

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
| `toPython()` on terms and graph objects that support it | `to_python()` |
| `prepareQuery()`, `prepareUpdate()`, `processUpdate()` | `prepare_query()`, `prepare_update()`, `process_update()` |
| `initNs=`, `initBindings=` | `init_ns=`, `init_bindings=` |
| `publicID=` on RDF input | `public_id=` |
| `NamespaceManager.normalizeUri()` | `normalize_iri()` |
| `result.askAnswer` | `result.answer` on ASK results |
| `Dataset(default_union=True)` and `False` | `default_graph_scope="all_union"` and `"stored"` respectively |

For each replacement, keep a deprecated forwarding path throughout v8
where semantics can be preserved. Emit `DeprecationWarning` at the
caller's use of the old spelling, name its replacement and specify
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
