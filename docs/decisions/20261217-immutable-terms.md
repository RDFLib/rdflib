# Make concrete RDF terms immutable and final

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A term may already be a dictionary key or part of a stored triple when another
caller receives it. Changing its identity would invalidate existing lookups.

## Decision

Keep RDF identity immutable throughout the lifetime of a term. Mark all four
concrete term classes final in v8. Extend behaviour through composition and
conversion hooks. Reconstruct a term with its complete identity at creation.

## Alternatives

Allowing subclasses to redefine equality or attach mutable identity would
require every consumer to understand each extension. Freezing only the public
setters leaves other mutation paths open.

## Consequences

Callers that subclass concrete terms need to migrate. Mutable Python
conversion results must leave the term unchanged. Persistence still needs
explicit reconstruction rules to retain lexical forms.

## Related documents

[RDF terms](../design/v8/rdf-terms.md#extending-concrete-terms) · [Datatypes and Python conversion](../design/v8/datatypes.md) · [Term persistence](../design/v8/term-persistence.md#identity-and-reconstruction)
