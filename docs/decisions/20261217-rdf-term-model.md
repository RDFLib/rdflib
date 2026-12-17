# Adopt the RDF 1.2 term model

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

RDFLib has historically grouped literals, variables and graph identifiers
under broad base classes. These classes give little guidance about which
values belong in an RDF triple.

## Decision

Describe RDF terms as a union of `IRI`, `BlankNode`, `Literal` and
`TripleTerm`. Use narrower types for each RDF position. A triple term can
occur as an object without asserting the triple it describes. Keep variables
and graph selectors in the APIs that need them.

## Alternatives

A single required base class would still need additional restrictions for each
position. A plain triple tuple would conflate a term with its components.

## Consequences

Type checkers can identify invalid positions. Parsers, stores and result
writers must preserve nested terms and direction. Legacy base classes can
support migration without defining the new model.

## Related documents

[RDF terms](../design/v8/rdf-terms.md#public-terms-and-positions) · [Datatypes and Python conversion](../design/v8/datatypes.md) · [Graph](../design/v8/graph.md#distinguish-graph-nodes-nested-terms-and-reification)
