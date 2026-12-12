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
   or [SPARQL Query](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/).
   Explicit declarations take precedence over inherited query bindings.
   Capture expanded names during preparation.
2. Keep explicit `bind()`, namespace sets and Store persistence for
   application preferences. Preserve document namespace hints separately
   from expansion. A binding conflict must never change a parsed IRI.
3. Give each writer a snapshot of preferences. Choose a valid preferred
   label deterministically. Generate any extra labels within that one
   serialization. Only the output document sees those labels. Later
   queries, `namespaces()` and the Store see the original bindings.
   Scope cached splits to that snapshot or invalidate them on rebinding,
   including through another graph sharing the store.

### Binding conflicts

Use `bind(prefix, namespace, *, on_conflict="error")` on both `Graph`
and `NamespaceManager`. A conflict occurs when the **same prefix** already
denotes a different namespace. Repeating a binding is a no-op. Different
prefixes for the same IRI are valid aliases. Expose all aliases
through `namespaces()` and keep each available for lookup.
Prefer the first surviving explicit binding when choosing between aliases
for output. If a Store cannot persist aliases, keep them in the active
manager and disclose that limitation. Never drop them during parsing.

| `on_conflict` | When the prefix is taken |
|---|---|
| `"error"` (default) | Raise `ValueError` before changing bindings. |
| `"keep"` | Retain the current binding. |
| `"replace"` | Change only that prefix. Preserve unrelated aliases and invalidate cached spellings. |

```python
from rdflib import Graph, Namespace

g = Graph(bind_namespaces="none")
old = Namespace("https://old.example/")
new = Namespace("https://new.example/")
g.bind("ex", old)
g.bind("archive", old)
g.bind("ex", new, on_conflict="replace")
assert g.namespace_manager.expand_prefixed_name("archive:item") == old.item
assert g.namespace_manager.expand_prefixed_name("ex:item") == new.item
```

This deliberately changes a two-argument call that used to invent an
alternate label such as `ex1`. Document the break and ask callers who
want another label to supply it. In v8, explicit legacy `override` or
`replace` arguments, including positional uses, select the old behaviour
with a deprecation warning. Reject mixing old options and `on_conflict`.
Remove legacy arguments in v9. No automatic rewrite can infer whether
an application wanted to keep a label, replace it or generate a new one.
Keep parser declarations and generated writer prefixes out of this policy.

The design addresses [query aliases #2077](https://github.com/RDFLib/rdflib/issues/2077),
[Turtle aliases #2768](https://github.com/RDFLib/rdflib/issues/2768) and
[parser overrides #1997](https://github.com/RDFLib/rdflib/issues/1997).

### Removing a binding

Provide `Graph.unbind(prefix)` and `NamespaceManager.unbind(prefix)`.
Remove only the specified prefix and invalidate its cached spellings.
Preserve every other alias and every RDF statement. If the removed
prefix was preferred for output, use the first surviving explicit alias.
Raise `KeyError` for an unknown prefix. Use `unbind("")` for the empty
prefix. Reject `None` as a namespace in `bind()`.
[Removal request #2862](https://github.com/RDFLib/rdflib/issues/2862).

### Public names

Use **prefixed name** for [Turtle §2.5](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/),
[TriG](https://www.w3.org/TR/2026/WD-rdf12-trig-20261126/) and
[SPARQL §4.1.1.1](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/).
Use two public `NamespaceManager` operations for the shared syntax.
Both use existing bindings and leave the namespace manager unchanged.

- `prefixed_name(iri)` uses existing bindings and returns a legal
  spelling or `None`.
- `expand_prefixed_name(text)` returns the resolved IRI. Reject malformed
  syntax with `ValueError` and an unknown prefix with `KeyError`.
  Respect local escapes and preserve percent escapes. Require
  `expand_prefixed_name(prefixed_name(iri)) == iri` whenever rendering
  succeeds. Each syntax reader still checks its own grammar.

An empty prefix requires the colon in `:item`. A local part can begin
with a digit or contain a colon, as in `ex:123` or `ex:a:b`. Neither
can use that spelling as an [XML QName](https://www.w3.org/TR/xml-names/#ns-qualnames).
Reserve QName terminology for XML namespace processing and
[CURIE](https://www.w3.org/TR/curie/) for host languages using that
grammar. Keep the XML writer's strict namespace splitting independent.

Retain existing `qname`, `compute_qname`, strict variants, `curie`,
`expand_curie` and `normalizeUri` for compatibility in v8. Keep them
out of the preferred Turtle, TriG and SPARQL workflow. A mechanical
rename would conflate prefix generation, XML validation, full IRI
fallbacks, variable rendering and prefixed names. Audit each use before
scheduling removal. Avoid a new public `normalize_iri()` for rendering.

## Consequences and checks

Callers relying on writer-generated labels must bind them explicitly.
Test alias expansion in queries and updates, Turtle rebinding, empty
prefixes, escaped local names, reserved XML names and stable bindings
before and after writing. Round-trip both RDF/XML writers after warming
each cache and replacing a binding from a sibling view. Verify all three
conflict policies, invalid policy values, legacy flag combinations and
unmodified bindings after failed operations. Bind two aliases, remove
the preferred one, and verify that the survivor expands and renders the
same IRI. Repeat removal through the other interface and expect `KeyError`.
Check that the graph still contains the original triples. Verify that a
prefix generated for output never appears in a later query or in the
Store. Include the XML digit
case from [#3690](https://github.com/RDFLib/rdflib/issues/3690).
Compare graphs by isomorphism and check the exact predicate IRIs.
