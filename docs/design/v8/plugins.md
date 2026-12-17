# Plugin discovery and selection in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. Registry construction and metadata
    packaging remain open for review.

## Scope

Two applications in one process install different handlers for the same
format. An RDF graph result is serialized later, after a registration
change. It should still use the provider chosen by the originating
application. The [existing registry](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugin.py)
indexes classes by name and role in a process-wide dictionary. Registration
order can silently replace a provider. The vocabulary already distinguishes
eight roles, including stores, processors and result codecs.

## Specification

Keep named selection, direct store injection, the existing entry-point
groups and role-specific APIs. Let an application supply a registry when
constructing a graph or dataset and at standalone result entry points.
Give each operation a stable snapshot. Derived views, nested parsers,
prepared execution and deferred result serialization must use the intended
snapshot. Resolve a prepared request against the execution's registry,
without binding the preparer's permissions.

For example, a tenant may select a private parser under `format="acme"`
without changing another tenant's parser. Existing calls such as
`Graph(store="Memory")` need no registry argument. Keep module-level
registration and discovery helpers for the application default. Changes
affect future bindings. Document when an already bound graph needs to
be recreated.

### Resolve before construction

1. Discover names, roles, distributions and aliases from metadata. Listing
   candidates or building an HTTP Accept header must not import every
   implementation. Treat loading Python code as a trust decision.
2. Resolve the role and explicit name first. Prefer an explicit scoped
   choice, then a built-in, then a unique installed provider. Require an
   explicit override to shadow an existing scoped registration. Report
   ambiguous installed matches with their distributions. Follow the
   [Python entry-point specification](https://packaging.python.org/en/latest/specifications/entry-points/).
3. Import only the selected provider. Distinguish unknown name, ambiguity,
   failed import, unsupported interface and unsupported operation. Never
   conceal a broken selected provider by trying a different one.
4. Bind the role-specific contract. Preserve class lookup for existing
   clients. Class factories, store instances, result objects and extension
   functions have different lifetimes. Keep their contracts distinct.

Keep interface generations, RDF and SPARQL versions, syntax families
and on-disk versions separate. A parser can accept TriG 1.2 while a store
cannot retain empty graphs. A store can hold directional literals while
its query engine or result codec loses them. Static metadata narrows
selection. Ask the opened provider about configuration-dependent
capabilities. A role's adapter owns its semantic checks. Avoid a universal
feature matrix and avoid inferring support from method names.

### Preserve the selected operation

Pass the explicit format through adapters. Match the base media type
without losing parameters needed for [version selection](version-support.md).
Resolve graph-result writers through the same [RDF I/O](rdf-io.md)
registry at use time. Keep row and boolean codecs distinct. Preserve
`use_store_provided=False`. Native [SPARQL](sparql-processor.md)
execution must honour the active transaction, wrappers, graph scope,
[access policy](resource-access.md) and result contract.
Choose fallback before side effects. A timeout cannot trigger a replay.

## Plugin migration

Introduce scoped lookup behind current helpers, provide
adapters for legacy contracts and issue diagnostics for collisions.
Keep custom evaluators and datatype callbacks on their own contracts.
Review eager imports and global callbacks separately before promising
isolation across every extension.

## Acceptance checks

Reverse installation order and require identical resolution or identical
ambiguity errors. List a deliberately broken plugin without importing it.
Run two registries with the same alias through a nested parse and a lazy
result. Register a graph codec after startup and select it explicitly for
a graph result. Exercise an adapter, a native provider and an audit wrapper
with a lost update reply. Verify a single submission. Compare startup
time and a normal format lookup before and after the change.

## Related architecture decisions

- [Scope plugin discovery and selection](../../decisions/20261217-plugin-selection.md)
- [Introduce a versioned Store interface](../../decisions/20261217-store-interface.md)
- [Separate explicit resource access from indirect requests](../../decisions/20261217-resource-access.md)
