# Remove string inheritance from Literal

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

Python string operations can silently discard datatype, language and
direction. Generic JSON encoding can turn a literal into text without giving
the caller a chance to preserve its metadata.

## Decision

Give `Literal` its own representation. Require a deliberate choice between
lexical text, an interpreted Python value and RDF syntax. Keep `IRI` and
`BlankNode` as string subclasses in v8.

## Alternatives

Keeping every string subclass minimises migration but leaves accidental
metadata loss in place. Changing all three classes would also disrupt IRI
workflows. The [prototype
measurements](../design/v8/rdf-terms.md#literal-and-blank-node-results) showed
different costs for labels and blank nodes.

## Consequences

String consumers must convert explicitly and term-aware encoders must retain
metadata. Parser reuse and interning can be evaluated independently of
representation.

## Related documents

[RDF terms](../design/v8/rdf-terms.md#string-inheritance-in-v8) · [Datatypes and Python conversion](../design/v8/datatypes.md) · [Migration guide](../migration/v8.md)
