# Introduce a versioned Store interface

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

Existing plugins disagree about which graph memberships accompany a triple.
Some endpoints expose a service-defined default graph with no membership
information. A context iterator cannot generally reconstruct what a Dataset
caller needs.

## Decision

Bind a versioned storage interface once per Store and adapt legacy plugins in
v8. Distinguish graph operations, dataset membership and optional
capabilities. Decline requests whose semantics cannot be honoured.

## Alternatives

Keeping the existing contract indefinitely leaves every integration to recover
missing information. Requiring all plugins to switch together would force
applications to coordinate upgrades across stores and wrappers.

## Consequences

RDFLib carries two plugin contracts during migration. Plugin authors need
conformance tests against observable behaviour. Target retirement of legacy
dataset dispatch in v9 after checking downstream adoption.

## Related documents

[Store](../design/v8/store.md) · [Plugins](../design/v8/plugins.md) · [Store lifecycle and transactions](../design/v8/transactions.md) · [Term persistence](../design/v8/term-persistence.md)
