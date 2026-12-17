# RDFLib 8 design specifications

!!! note "Proposed design"
    These specifications describe work under review. For implemented changes,
    see [Upgrading from version 7 to 8](../../upgrade7to8.md).

## Architectural overview

[Public API](public-api.md) → [RDF terms](rdf-terms.md) → [Graph](graph.md) → [Dataset](dataset.md) → [Store](store.md)

RDF terms are the values shared across RDFLib. A Graph exposes triples.
A Dataset tracks which graphs contain each triple and which named graphs
are empty. Read Dataset before Store to understand
what callers can observe and change before looking at how plugins provide
those guarantees.

## How to review a proposal

Use each specification for the proposed behaviour, examples and acceptance
checks. Follow its links to [decision records](../../decisions.md#decisions-list)
for the reasons behind significant choices. The [migration guide](../../migration/v8.md)
collects changes that applications and plugins need to plan for.

As implementation proceeds, turn acceptance checks into executable tests
and document the supported behaviour in the public reference. At release,
move verified upgrade advice into the release guide and archive superseded
design material. Keep the decision records as architectural history.

## Reading order

### 1. Scope of v8

- [Public API](public-api.md)
- [RDF and SPARQL versions](version-support.md)

### 2. RDF terms and names

- [RDF terms](rdf-terms.md)
- [Datatypes and Python conversion](datatypes.md)
- [Namespace bindings and prefixed names](namespaces.md)

### 3. Working with RDF

- [Graph](graph.md)
- [Dataset](dataset.md)
- [Collection](collection.md)
- [Resource](resource.md)

### 4. Implementing storage

- [Plugins](plugins.md)
- [Store](store.md)
- [Store lifecycle and transactions](transactions.md)
- [Term persistence](term-persistence.md)

### 5. I/O and queries

- [Resource access](resource-access.md)
- [RDF parsing and serialization](rdf-io.md)
- [SPARQL processor](sparql-processor.md)
- [SPARQL results](sparql-results.md)

### 6. Upgrading

- [Migration guide](../../migration/v8.md)
