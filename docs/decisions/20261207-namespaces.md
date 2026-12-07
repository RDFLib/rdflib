# Namespace bindings and prefixed names in RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026.

## Context

A SPARQL query may use two labels for the same namespace. On the current
[Memory store](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/stores/memory.py#L510-L539),
the second binding can displace the first. The following query should
return true. The current evaluator reports an unknown prefix.

```sparql
PREFIX a: <https://example.org/>
PREFIX b: <https://example.org/>
ASK { FILTER(a:t = b:t) }
```

A second problem affects stored data. Cache a shortened name for
`https://a/t` under `ex`, rebind `ex` to `https://b/` and serialize
predicates `https://a/t` and `https://b/u`. The [cached split](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/namespace/__init__.py#L606-L649)
can cause the [XML writer](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/serializers/rdfxml.py#L46-L54)
to use a single prefix for both IRIs. Reopening the document changes a
predicate. Correctness fixes for both cases can proceed independently.

## Proposed decision

Treat prefixes as syntax, as in [RDF Concepts §1.4](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).
Separate three responsibilities.

1. Give each input document and SPARQL operation its own prefix-to-IRI
   map. Preserve aliases. Apply scope, redeclaration and base rules
   according to [Turtle](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/)
   or [SPARQL Query](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/).
   Explicit declarations take precedence over inherited query bindings.
   Capture expanded names during preparation.
2. Keep explicit `bind()`, namespace sets and Store persistence for
   application preferences. Preserve document namespace hints separately
   from expansion. A binding conflict must never change a parsed IRI.
3. Give each writer a snapshot of preferences. Choose a valid preferred
   label deterministically and generate any extra labels locally.
   Serialization leaves future queries and persisted bindings unchanged.
   Scope cached splits to that snapshot or invalidate them on rebinding,
   including through another graph sharing the store.

### Public names

Use **prefixed name** for Turtle and SPARQL. Propose
`NamespaceManager.prefixed_name(iri)` for a side-effect-free rendering
using existing bindings and the shared Turtle and SPARQL grammar. Return
`None` if no legal rendering is available. A writer can use a full IRI
or generate a private label. Verify expansion recovers the exact input.

Keep `qname()`, `qname_strict()` and `curie()` for their distinct
contracts. For an empty prefix `qname()` can return `item` where a
prefixed name must retain `:item`. A CURIE may use a generated binding.
Conflating them would change caller-visible behaviour. Follow the
[Python naming policy](20261207-v8-migration.md#python-names) for
`normalize_iri()` and the deprecated `normalizeUri()` spelling.

## Consequences and checks

Callers relying on writer-generated labels must bind them explicitly.
Test alias expansion in queries and updates, Turtle rebinding, empty
prefixes, escaped local names, reserved XML names and stable bindings
before and after writing. Round-trip both RDF/XML writers after warming
each cache and replacing a binding from a sibling view. Compare graphs
by isomorphism and check the exact predicate IRIs.
