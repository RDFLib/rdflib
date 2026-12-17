# Compare graphs by the handles they represent

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

Repeated lookups can return different Python objects for the same mutable
graph. Independent stores can both contain a graph with the same name.

## Decision

Base equality and hashing on the Store instance, effective graph selector and
asserted or quoted role. Keep comparisons local and remove implicit ordering.

## Alternatives

Object identity makes repeated lookups unreliable as dictionary keys.
Identifier-only equality conflates stores. Content equality can require remote
reads and changing content makes a poor hash key.

## Consequences

A key survives mutation and recreation of the same graph slot. A transaction
view has a distinct session. Applications choose explicitly between comparing
names, comparing triples and testing graph isomorphism.

## Related documents

[Graph](../design/v8/graph.md#distinguish-a-handle-from-its-contents) · [Dataset](../design/v8/dataset.md#working-with-graphs) · [Resource](../design/v8/resource.md) · [Store lifecycle and transactions](../design/v8/transactions.md#protect-existing-references)
