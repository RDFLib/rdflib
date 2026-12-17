# Scope plugin discovery and selection

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A process can host two applications that use different providers for the same
format. A deferred result may outlive a change to the process registry.

## Decision

Allow application-scoped registries and give each operation a stable
selection. Discover candidates through metadata, resolve the role and name
before construction, and report ambiguous matches. Carry the selection through
nested work and deferred results.

## Alternatives

Duplicate checks in a global registry still allow unrelated code to change a
lookup. Requiring new factories everywhere would disrupt class-based plugins.

## Consequences

Existing entry points and direct Store injection remain useful. Providers need
enough metadata for selection. A prepared request resolves providers at
execution and cannot carry permissions from a previous call.

## Related documents

[Plugins](../design/v8/plugins.md#resolve-before-construction) · [RDF parsing and serialization](../design/v8/rdf-io.md) · [SPARQL processor](../design/v8/sparql-processor.md) · [SPARQL results](../design/v8/sparql-results.md)
