# Single-result lookups in RDFLib 8

8 December 2026 · Evidence for the [Graph](../docs/decisions/20261207-graph-interface.md)
and [Resource](../docs/decisions/20261208-resource-interface.md) proposals.
The [prototype comparison](20261209-lookup-prototypes.md) examines
required and optional results in existing callers.

**Recommendation for review.** Keep valid `value()` calls working with
their existing match policy in v8. Try one small operation over the
existing iterators before adding methods to Graph and Resource.
A display label, a required list link and an existence check have
different failure conditions even when the Python calls look identical.

## What the historical record establishes

- On 3 April 2005 [the original change](https://github.com/RDFLib/rdflib/commit/6c40150978cccd260c000b29d9a17f67540fed40)
  introduced `Graph.value`, `check_uniqueness=True` and `UniquenessError`.
  [Later that day](https://github.com/RDFLib/rdflib/commit/bbd198f9faf00c1cfe056430d995a32925fcafdd)
  the signature changed to `any=False`. Label and comment lookups
  explicitly requested `any=True`.
- On 12 March 2007 [one line changed the default](https://github.com/RDFLib/rdflib/commit/a910163f1562b9ac74e3ae7458fa766ea89866e2)
  to `True`. The commit gives no rationale. The [2011 description
  wrapper](https://github.com/RDFLib/rdflib/commit/76469c29) already used
  that default before its [rename to Resource](https://github.com/RDFLib/rdflib/commit/5fbcb381).
  The [graph guide](../docs/intro_to_graphs.md#L80-L87) teaches both modes.
- [Issue 530](https://github.com/RDFLib/rdflib/issues/530) raised the
  problem of chaining singular lookups through multiple paths. The
  response used `objects()` with a path. [Issue 837](https://github.com/RDFLib/rdflib/issues/837)
  debated memory use when suppressing duplicate results. [PR 1520](https://github.com/RDFLib/rdflib/pull/1520)
  added opt-in `unique` to projections. These discussions address
  navigation and duplicates. They give no rationale for the 2007 change.

## Three different questions about one graph

A book has two authors who both live in Australia. A sequence path
emits Australia twice, just as the [SPARQL 1.2 sequence path example](https://www.w3.org/TR/sparql12-query/#propertypaths)
projects away two different intermediate nodes. The Python API chooses
what to do with those results.

```python
from rdflib import Graph, Namespace

ex = Namespace("https://example.org/")
g = Graph()
for author in (ex.alice, ex.bob):
    g.add((ex.book, ex.author, author))
    g.add((author, ex.country, ex.australia))

path = ex.author / ex.country
assert g.value(ex.book, path) == ex.australia
assert list(g.objects(ex.book, path)) == [ex.australia, ex.australia]
assert list(g.objects(ex.book, path, unique=True)) == [ex.australia]
```

| Question | Answers examined | Result here |
|---|---|---|
| Can I have any answer? | Stop on the first match. | Australia |
| Is there at most one match? | Stop on a second emission, even an equal one. | `value(..., any=False)` raises. |
| Is there at most one distinct term? | Compare with the first term until a different term appears or the iterator ends. | Australia |

The last check can use constant extra space. General-purpose
deduplication can require memory proportional to the distinct results.
Use RDF term equality before converting literals to Python values.

### Behaviour verified with the Memory store

Probes against [7.6.0](https://github.com/RDFLib/rdflib/tree/7.6.0)
and [main at 3b32b155](https://github.com/RDFLib/rdflib/tree/3b32b155)
gave the same results.

- [Graph](../rdflib/graph.py#L1139-L1202) returns the fallback on
  absence with either policy, so `any=False` permits zero matches.
  A false-valued literal survives. [Resource](../rdflib/resource.py#L445-L449)
  also [wraps](../rdflib/resource.py#L479-L483) an IRI supplied as a
  fallback. Returning that object unchanged would be a migration change.
- Two open positions silently return `None` even with a fallback.
  A fully bound pattern triggers `UnboundLocalError`. Validate the
  documented one-open-position rule after applying the `rdf:value`
  default. Offer triple membership for fully specified existence checks.
- With two local authors and a third in a sibling graph, a strict
  lookup reported the sibling author in the exception. With one local
  author the lookup succeeded. The diagnostic [performs another store
  scan with no graph constraint](../rdflib/graph.py#L1180-L1199).
  Use the original two results and stop. Test that no extra query,
  third pull or sibling identifier appears, including for paths.
- [List selectors](../rdflib/graph.py#L914-L1020) restart deduplication
  per input. `g.objects([ex.alice, ex.bob], ex.country, unique=True)`
  returned Australia twice. The reverse `subjects()` call with both
  authors returned the book twice too. Define whether deduplication
  spans the whole call before composing it with a cardinality check.
  Resource currently lacks the `unique` keyword.

## Where the calls occur

Scan Python syntax trees for calls whose function is an attribute named
`value`. Exclude comments, doctest text, dynamic dispatch and indirect
calls. Inspect arguments and surrounding source manually. For projection
counts use the same rule with `subjects`, `predicates` and `objects`.
These counts describe code sites in the sampled distributions. They
cannot measure execution frequency or infer the contract of omitted
arguments.

In the 136 Python files under `rdflib` at `3b32b155`, 35 calls omit
`any` and one forwards it from Resource. The table groups all 35 by
the work the caller performs.

| Work | Calls | What a migration must check |
|---|---:|---|
| [Graph list traversal](../rdflib/graph.py#L1204-L1219) and [Collection](../rdflib/collection.py) | 6 | Require one first and rest per nonterminal cell under the proposed list contract. |
| [Container](../rdflib/container.py) | 4 | Indexing and moving a member depend on choosing a particular position. |
| [Reification in concise bounded descriptions](../rdflib/graph.py#L2073-L2080) | 2 | A chosen predicate and object can silently omit alternatives. |
| [SHACL paths](../rdflib/extras/shacl.py#L64-L102) | 6 | One presence check and five reads of path structure. |
| [DOT](../rdflib/tools/rdf2dot.py#L98-L102) and [schema DOT](../rdflib/tools/rdfs2dot.py#L89) | 2 | Display labels can be multilingual. |
| [JSON-LD](../rdflib/plugins/serializers/jsonld.py), [Turtle](../rdflib/plugins/serializers/turtle.py#L310-L336) and [original Turtle](../rdflib/plugins/serializers/origturtle.py#L464-L485) | 11 | Five presence checks, six list reads. Malformed lists may need ordinary triple output. |
| [RDF-encoded SPARQL results](../rdflib/plugins/sparql/results/rdfresults.py#L27-L59) | 4 | The result-set reader assumes one root when present. Check required binding fields separately. |

### Downstream sample

Inspect Python source distributed in these releases. Zero means no
direct call was found by this scan. Even an application with zero
direct calls can exercise RDFLib's own lookups.

| Distribution | `.value()` | Omitted `any` | Explicit `True` | Explicit `False` | Three projections combined |
|---|---:|---:|---:|---:|---:|
| [pySHACL 0.40.2](https://pypi.org/project/pyshacl/0.40.2/) | 3 | 3 | 0 | 0 | 231 |
| [Ontospy 2.7](https://pypi.org/project/ontospy/2.7/) | 5 | 5 | 0 | 0 | 43 |
| [Skosify 2.3.0](https://pypi.org/project/skosify/2.3.0/) | 8 | 1 | 7 | 0 | 31 |
| [OWL-RL 7.6.2](https://pypi.org/project/owlrl/7.6.2/) | 0 | 0 | 0 | 0 | 68 |
| [BrickSchema 0.9.0](https://pypi.org/project/brickschema/0.9.0/) | 0 | 0 | 0 | 0 | 5 |
| [RDFLib-Neo4j 1.1](https://pypi.org/project/rdflib-neo4j/1.1/) | 0 | 0 | 0 | 0 | 0 |
| [oxrdflib 0.5.0](https://pypi.org/project/oxrdflib/0.5.0/) | 0 | 0 | 0 | 0 | 0 |

Of 16 calls, nine only check presence. Skosify samples a concept to
infer a namespace. Six read a particular field. The call sites break down as follows.

- pySHACL, `validator_conformance.py` lines 55, 275 and 291, checks for
  a detail and reads a query and an expected result. Missing required
  fields get application-specific errors. Its graph abstraction also
  forwards `unique`, a compatibility concern for keyword changes.
- Ontospy, `core/shacl_helper.py` lines 158, 164, 290, 297 and 380,
  checks twice for a path and reads three path components.
- Skosify, `skosify.py` lines 105, 416, 544, 566 and 583–591,
  samples a concept, reads a union list and makes six existence checks.
  All except the union lookup explicitly allow any result.

The nine omissions include three presence checks and six field reads.
The source does not establish how many of the six would welcome an
exception on a second match. No sampled downstream call establishes
a separate convention for Resource.

### Changing just the default

In a temporary archive of `3b32b155`, repeat the same tests after
setting only the final Python default of both `Graph.value` and
`Resource.value` to `False`. Include their module doctests and
Collection's, the graph, graph items, generator, bounded description
and container tests, the Collection and Resource tests, SHACL extras,
Turtle serialization, JSON-LD shared cells and SPARQL functions. All
271 cases passed in each mode, including six local HTTP cases rerun
with socket access. This exercise leaves the match counting rule intact.

A separate counterexample exposed a break. Add an author edge and
two `rdfs:label` literals, `"Book"@en` and `"Livre"@fr`, to the book.
Call `rdf2dot(g, StringIO())`. The existing default produced a diagram.
The strict default raised `UniquenessError`. A caller upgrading with
only single-language fixtures could miss this until deployment.

## Six independent design reviews

Three Astra and three Sol reviewers at extra-high reasoning each received
a fresh context, the same checkout, historical references and usage
counts. The brief withheld candidate designs, ADRs, other reviews and
maintainer preferences. The following are reviewer recommendations.

| Reviewers | Proposed interface | What counts as two? |
|---|---|---|
| Astra 1, 2 and 3 | Add `one(iterable, *, default=...)` to `rdflib.util`. Keep valid `value()` calls compatible in v8. Only Astra 1 proposed deprecating both methods now. | Two emissions. Ask the projection for distinct results when needed. |
| Sol 1 | Change both `value()` defaults to strict. Use `any=True` for sampling. | Two different RDF terms, even for strict legacy calls. |
| Sol 2 and 3 | Preserve `value()`. Add `object`, `subject` and `predicate` to Graph and Resource. | Two different RDF terms in the new singular methods. |

All six supported bounded diagnostics from the original iterator and
retaining lazy plural projections with opt-in deduplication. All used
the existing exception in their designs. The [proposed exception
rename](../docs/decisions/20261208-resource-interface.md#how-many-matches-are-allowed)
reflects maintainer feedback.

### Which operation earns a public name?

| Candidate | Benefit | Cost |
|---|---|---|
| Keep `value(..., any=False)` | Existing callers already express at most one match. | The negative flag takes explanation. No built-in requirement for a result. |
| Use `value(..., multiple="raise")` | Reads clearly at the call site. | Needs a migration from `any` and a separate decision for missing results. |
| Split `any_value()` and strict `value()` | Choice visible in the name. | Existing calls change meaning. Python already has `next()`. |
| Make `value()` strict and use `next()` for sampling | Keeps the method count low. | Changes existing callers and still encodes direction through the missing position. |
| Add three singular methods per class | Discoverable and easy to type by return position. | Six more methods alongside the compatibility interface. |
| Add one iterator helper | Covers all directions, pairs and filtered iterators. Distinguishes an omitted default from explicit `None`. | Extra import, less discoverable and lacks the original graph pattern for diagnostics. |

My preferred trial keeps `value()` compatible and compares the helper
with the singular methods in real callers. The following is illustrative
v8 syntax. No helper has been added.

```python
from rdflib.util import one

has_author = (ex.book, ex.author, None) in g
sample = next(g.objects(ex.book, ex.author), None)
editor = one(g.objects(ex.book, ex.editor), default=None)
country = one(g.objects(ex.book, path, unique=True))
```

Here the editor is optional and the country is required. Without
`unique=True`, two routes to Australia would raise `MultipleMatchesError`.
On empty input without a default the proposed helper would raise
`NoResultError`. Return an explicit fallback unchanged. Consume at most
two emitted items and propagate iterator failures. The projection may
do more work internally, especially with deduplication.

Before adopting a new operation, compare it with existing calls in
a list reader, the SPARQL result parser and a Resource mapper. Check
reverse and predicate lookups, false-valued literals, fallback identity,
subclass wrapping, duplicate paths, inverse paths ending in literals,
triple terms when supported and static inference. Measure remote reads.
Keep any new helper and the long-term fate of `value()` open for review.
