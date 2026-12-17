# Separate Graph and Dataset

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A triple asserted in two graphs appears once in each. A graph algorithm
expects triples, while a dataset caller needs to distinguish both memberships
and observe named graphs with no triples.

## Decision

Give `Dataset` an independent interface. Expose the permanent default graph
and named graphs as live `Graph` views. Use explicit methods for graph lookup
and creation. Use quads to inspect memberships across graphs.

## Alternatives

Inheritance can deliver four values to a triple consumer. A mutable mapping
hides creation behind `setdefault` and copying behind assignment. A read-only
mapping of writable views can mutate a graph before augmented assignment
raises.

## Consequences

Algorithms choose a graph explicitly. Callers can collect the triples from
a wildcard quad scan into a set to remove duplicates. This avoids another
live graph with its own mutation, path and serialization rules. SPARQL can
still combine graphs for matching.

## Related documents

[Graph](../design/v8/graph.md) · [Dataset](../design/v8/dataset.md) · [Collection](../design/v8/collection.md) · [Resource](../design/v8/resource.md)
