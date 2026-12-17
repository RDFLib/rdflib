# Make transaction participation explicit

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A graph saved before a transaction can send writes outside it. Rolling back
the transaction leaves those writes intact. A fresh Dataset with default
settings can also change query answers.

## Decision

Let the Store own the session. Use `store.transaction()` or `ds.transaction()`
and work through the returned view. Preserve Dataset settings. Block access
through the original session while the transaction is active and expire
transaction views on exit.

## Alternatives

Automatic participation can enlist an unrelated callback. Store-only entry
requires callers to restore Dataset settings. A Graph shortcut would suggest
that one graph controls work on its siblings.

## Consequences

Helpers must receive a participating view. Independent sessions remain usable.
A plugin must route the whole operation through the bound session or decline
it. The [transaction
experiment](../design/v8/transactions.md#transaction-experiment) illustrates
the effect on queries and cached prefixes.

## Related documents

[Store lifecycle and transactions](../design/v8/transactions.md#pass-a-graph-from-the-transaction) · [Store](../design/v8/store.md#capabilities-and-failure-behaviour) · [Dataset](../design/v8/dataset.md)
