# Review of the Python API carried into RDFLib 8

7 December 2026 · Design review, separate from the [public API proposal](../docs/decisions/20261207-public-api.md).
Recommendations below do not schedule removals.

## What was reviewed

I compared the Python sources at tag `7.6.0` and the ADR worktree at
`f55408bb`. Counting distinct names of directly defined methods and
properties without a leading underscore gives the same counts in both
revisions. Count a setter and its getter once. Exclude overloads sharing
a name, inherited members, instance fields and operators from the counts.
Inspect the protocols separately. These 99 names are a starting sample,
not a complete inventory of RDFLib's public API.

| Class | Names | Recommendation |
|---|---:|---|
| [Graph](../rdflib/graph.py#L431) | 45 | Keep triple operations, projections, paths and graph-local bulk writes. Review formatting shortcuts and no-op conversion. |
| [Dataset](../rdflib/graph.py#L2537) | 11 | Keep explicit graph selection and atomic replacement. Check inherited behaviour when separating from Graph. |
| [Literal](../rdflib/term.py#L522) | 9 | Keep lexical access and conversion separate. Clarify value comparison before renaming. |
| [Resource](../rdflib/resource.py#L360) | 16 | Keep traversal that wraps returned resources and remove duplicated formatting from primary examples. |
| [Collection](../rdflib/collection.py) | 4 | Align indexing and mutation with Python's sequence expectations before adding convenience methods. |
| [NamespaceManager](../rdflib/namespace/__init__.py) | 12 | Separate grammar-specific rendering from resolution and namespace preferences. |
| [ResultRow](../rdflib/query.py#L106) | 2 | Keep bracket lookup canonical. Review name collisions before adding properties. |

## Cuts worth making first

- [Graph.toPython](../rdflib/graph.py#L575) and [Seq.toPython](../rdflib/graph.py#L3090)
  return the receiver. Keep the objects directly. Avoid adding new
  snake_case equivalents solely for symmetry with RDF terms.
- [Graph.print](../rdflib/graph.py#L1511) serializes to bytes, decodes and
  prints. Prefer `print(g.serialize(format="turtle"), file=out, flush=True)`
  for ordinary text output. Check the existing encoding option and
  downstream use before deprecation.
- [Graph.qname and compute_qname](../rdflib/graph.py#L1333),
  [Graph.absolutize](../rdflib/graph.py#L1384) and
  [Resource.qname](../rdflib/resource.py#L463) delegate formatting or
  resolution. Direct new code to the [namespace manager](../docs/decisions/20261207-namespaces.md).
  Keep the frequent `g.bind()` and `g.namespaces()` workflows visible.
- [Literal.neq](../rdflib/term.py#L1542) is exactly `not literal.eq(other)`.
  If deprecated, teach that expression. Replacing it with `!=` would
  confuse value comparison with RDF term identity. Test exceptions
  for incomparable inputs. Keep `value` and `to_python()` distinct until
  a policy for unknown datatypes covers both.
- [Graph.collection](../rdflib/graph.py#L1884) simply constructs
  `Collection(g, head)`. Its removal would save one spelling but cost
  discoverability. Give it lower priority. [Graph.resource](../rdflib/graph.py#L1908)
  also coerces string identifiers. A rewrite must preserve that behaviour.

## Cases where a shorter interface can hide a bug

**Resource.** In [the implementation](../rdflib/resource.py#L433-L486),
`objects()` and the other projections turn IRIs and blank nodes into
resources tied to a graph. Keep that useful behaviour and test the
documented subclass hooks. The inherited subject is already fixed.
For triples `(s, p, o)` and `(a, s, z)`, I observed that
`g.resource(s).subject_objects()` returns the pair for `a` and `z`.
It passes the resource identifier as the predicate. Document this use
of a predicate resource before deciding whether to keep the shorthand.

**Collection.** On both versions, `Collection(g, head, [Literal(1),
Literal(2)])[-1]` returned the first element. A valid first element of
`Literal(0)`, `Literal(False)` or `Literal("")` was present on iteration
but indexing raised `KeyError`. The [indexer](../rdflib/collection.py#L94-L150)
checks truthiness and treats negative indexes as zero. Use explicit
absence checks, support negative indexes consistently or reject them,
and raise `IndexError` for out-of-range access. Verify assignment and
deletion too. Resolve malformed lists, cycles and shared tails before
claiming the full mutable sequence contract.

**Dataset.** `get_graph(name) is not None` can express existence, but
`if ds.get_graph(name)` fails for empty graphs. Keep `has_graph` if the
explicit predicate prevents mistakes or enables cheaper remote checks.
Measure `graph_names()` against constructing views before removing it.
Never emulate atomic replacement with clear followed by append.

**Results.** On this checkout, `SELECT ?bindings WHERE { VALUES ?bindings
{ "Alice" } }` allows `row.bindings` to return Alice. The proposed
property would change the meaning silently. Prefer `row["bindings"]`.
The current [asdict](../rdflib/query.py#L186) uses string keys. A formal
solution mapping uses Variable keys. Retain that distinction when choosing
the method for sparse projections. A separate streaming iterator earns
its place by avoiding the replay cache.

**Execution.** The existing [processUpdate](../rdflib/plugins/sparql/processor.py#L52)
bypasses normal Store selection. A local test with initial bindings,
a relative IRI, a base and a prefix produced the same triple using
`prepareUpdate` followed by `update(..., use_store_provided=False)`.
Check plugin and permission behaviour before replacing the standalone
entry point.

## Conversion and downstream compatibility

A source scan of OWL-RL 7.6.2 found two literal conversions in
`OWLRLExtras.py`. Oxrdflib 0.5.0 had no direct `.toPython()` calls.
pySHACL 0.40.2 had 13 in its JavaScript integration, where the receiver
can be a JavaScript proxy. These observations do not establish how often
applications convert arbitrary IRIs and blank nodes. Retain a consistent
[term conversion operation](../docs/decisions/20261207-rdf-term-model.md#one-conversion-operation-for-rdf-terms)
and exercise heterogeneous result columns before removing existing paths.

## Before making removal decisions

Publish a versioned inventory of supported paths, attributes, call forms,
operators and plugin hooks. Compare against v7 examples and test
downstream consumers. Migrate equivalent names with warnings. Treat
semantic changes as explicit upgrade decisions. Track collection
correctness independently of API removal work.
