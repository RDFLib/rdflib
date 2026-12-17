# Guarantee atomic replacement

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

Removing old values before adding their replacements can leave an empty graph
after a failed write. A caller might catch the error and commit unrelated
work.

## Decision

Require atomic value replacement for `Graph.set()` and `Resource.set()` and
atomic graph replacement for `Dataset.replace_graph()`. Assess each capability
separately. Preserve prior edits on confirmed failure and decline unsupported
replacements before writing.

## Alternatives

Restoring a saved copy after failure exposes intermediate states and can fail
again. Rolling back the entire transaction discards unrelated edits. Requiring
full transactions would exclude stores with a native atomic operation.

## Consequences

A backend may need staging or a savepoint. A lost reply can leave the outcome
unknown and must be reported separately. Ordinary streaming additions can
still retain a successful prefix.

## Related documents

[Graph](../design/v8/graph.md#replace-values-atomically) · [Resource](../design/v8/resource.md) · [Dataset](../design/v8/dataset.md#working-with-graphs) · [Store](../design/v8/store.md#atomic-value-replacement) · [Store lifecycle and transactions](../design/v8/transactions.md#require-explicit-plugin-support)
