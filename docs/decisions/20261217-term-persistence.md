# Preserve RDF term identity across storage and migration

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

Two integer literals can have the same interpreted value and different lexical
forms. A change of Python pickle protocol can also give one RDF term different
byte keys in a legacy store.

## Decision

Preserve RDF identity through exact reconstruction. Use versioned records for
new RDFLib-managed persistent formats. Migrate v7 stores by exporting RDF with
a working v7 reader and loading a fresh v8 store with literal normalization
disabled at both ends.

## Alternatives

Reconstructing from Python values loses spellings. Resolving old pickle class
names helps trusted archives but cannot repair a mixed key index. In-place
conversion would put the source at risk.

## Consequences

Reconcile graph names, memberships and lexical forms before switching stores.
Preserve empty graph declarations separately when needed. Keep the source if
the export cannot be verified. The binary encoding remains open.

## Related documents

[Term persistence](../design/v8/term-persistence.md#identity-and-reconstruction) · [Store](../design/v8/store.md#v7-dump-and-reload) · [RDF terms](../design/v8/rdf-terms.md) · [Migration guide](../migration/v8.md#keep-backend-limitations-visible)
