# Separate explicit resource access from indirect requests

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A caller may choose one document without authorizing the remote contexts it
mentions. A SPARQL request can select a service only when it runs.

## Decision

Distinguish caller-selected access from requests triggered by content or
queries. Require a separate grant for indirect access. Propagate the
operation's policy through plugins, nested loads, deferred evaluation and
delegation. Check the resolved target at the point of access.

## Alternatives

A global switch can leak permissions between applications. Permitting indirect
requests by default makes common imports convenient but lets content choose
destinations on the caller's behalf.

## Consequences

Applications may need pinned context mappings or explicit federation grants.
Prepared queries convey no authority. Trust in a plugin or a remote executor
is a separate decision. Policy spelling and detailed defaults remain under
review.

## Related documents

[Resource access](../design/v8/resource-access.md) · [RDF parsing and serialization](../design/v8/rdf-io.md) · [SPARQL processor](../design/v8/sparql-processor.md) · [Plugins](../design/v8/plugins.md)
