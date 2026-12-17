# Represent the default graph with a dedicated marker

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

The unnamed default graph needs a selector that survives a quad round trip.
Every legal RDF graph name must remain available, including
`urn:x-rdflib:default`.

## Decision

Use the single non-RDF value `DEFAULT_GRAPH` as the default view identifier
and fourth component of default-graph quads. Keep `None` as a wildcard in
patterns. Three positions consistently select the default graph.

## Alternatives

A reserved IRI can collide with user data. Using `None` for both a concrete
graph and a wildcard makes replaying a quad unsafe. Requiring four positions
for deletion alone would catch old calls but break the common pattern rule.

## Consequences

A quad can be passed back to an operation without broadening its scope.
Existing three-position scans and removals need an audit. Legacy adapters must
report names they cannot distinguish.

## Related documents

[Dataset](../design/v8/dataset.md) · [Store](../design/v8/store.md#the-minimum-vocabulary) · [Term persistence](../design/v8/term-persistence.md#upgrading-a-legacy-store)
