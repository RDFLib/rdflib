# Select RDF and SPARQL versions per operation

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A query written with SPARQL 1.1 syntax can return a directional literal. The
input syntax alone cannot tell a result writer what it must preserve.

## Decision

Use one RDF term model and select compatibility separately for RDF input, RDF
output, SPARQL execution and results. During draft development, default to 1.1
query syntax while allowing unversioned local `GRAPH ?g` to match both IRI and
blank-node names. Make strict 1.1 an explicit choice.

## Alternatives

A process-wide switch couples applications. A graph-wide version forces
callers to copy data to communicate with different peers. Automatic downgrades
can change term identity.

## Consequences

A writer must check the actual terms and report incompatible output. A caller
who wants a lossy transformation must choose it explicitly.

## Related documents

[RDF and SPARQL versions](../design/v8/version-support.md) · [RDF parsing and serialization](../design/v8/rdf-io.md) · [SPARQL processor](../design/v8/sparql-processor.md) · [SPARQL results](../design/v8/sparql-results.md)
