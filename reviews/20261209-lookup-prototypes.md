# Should a single-result lookup live on Graph?

9 December 2026 · Follow-up to the [historical and downstream review](20261208-single-result-lookups.md).
This experiment informs the [Graph](../docs/decisions/20261207-graph-interface.md)
and [Resource](../docs/decisions/20261208-resource-interface.md) proposals.
The public interface remains open.

**Recommendation.** Keep the existing default for `value()` in v8.
If RDFLib adds a way to require exactly one result, prefer
`one(iterable, *, default=...)` over another Graph parameter or a family
of singular methods. Use one internal implementation of the match check,
including for `value(any=False)`. The public helper is a separate choice.

## Try the comparison

The disposable branch `edmond/prototype-v8-lookups` at `c18b6825` contains
the Python experiments and a self-contained HTML file. Its parent is
RDFLib `3b32b155`. In that checkout, open `reviews/lookup_prototype.html`
and try **Two routes** followed by **Missing data**. The page displays 32
recorded Python cases. Both Graph and Resource use the same Memory store
data. The prototype extends Resource with opt-in object deduplication.

From that branch's root, run `uv run --frozen python -m reviews.lookup_prototype`
to exercise callers and the simulated SPARQL store. Add `--refresh` to
regenerate the HTML results. Run `uv run --frozen python -m reviews.lookup_trials`
to repeat the three compatibility trials in disposable archives. The
middle run intentionally records failures. Six tests use a local HTTP
fixture. The prototype contains no production changes.

## Same data, different questions

| Approach | Exactly one author | Optional author | Two authors in the same country, looking up country |
|---|---|---|---|
| Current `value()` | Caller checks for absence after `any=False`. | `g.value(book, author, any=False)` | The default samples. The strict check raises. |
| Required by default | `g.value(book, author)` | `g.value(book, author, default=None)` | Both raise on a second match. |
| Explicit policy | `g.value(book, author, cardinality="one")` | `g.value(book, author, cardinality="zero_or_one")` | Both raise. Omission still samples. |
| Iterator helper | `one(g.objects(book, author))` | `one(g.objects(book, author), default=None)` | Raises for two matches. With `unique=True` on the projection it returns the country. |
| Singular methods | Check for absence after `g.object(book, author)`. | `g.object(book, author)` | Returns the sole distinct country. |

The singular design also adds `subject` and `predicate` on each class.
Changing which answers count as equal and changing the method name are
independent decisions. The table preserves the rule each design proposed.

For ordinary direct lookups the strict method is the shortest spelling.
Where a caller has already selected or transformed the results, the helper
can apply the same rule without having to describe the query again.

```python
# Prototype syntax
author = one(book.objects(ex.author))
name = one(author.objects(ex.name), default=None)
country = one(g.objects(ex.book, ex.author / ex.country, unique=True))
title = one(label for label in g.objects(ex.book, RDFS.label) if label.language == "en")
```

The existing Python expression `(author,) = g.objects(book, predicate)`
also requires one result. Both zero and several results raise
`ValueError`. A helper can distinguish these cases and return an explicit
fallback, including `None`. Sampling already works via
`next(g.objects(book, predicate), None)`. For presence use
`(book, predicate, None) in g`.

## What changed when a result became mandatory?

Run the same 271 focused cases as the earlier review. The Python plugin
replaces both methods in the test process. It uses a sentinel for an
omitted fallback. Explicit `any=True` and `any=False` continue to permit
a miss. The experiment covers the change of lookup behaviour, excluding
exception alias warnings and production typing.

| Mode | Passed | Failed |
|---|---:|---:|
| Unmodified checkout | 271 | 0 |
| Require exactly one when both `default` and `any` are omitted | 173 | 98 |
| Same rule with `default=None` added to the 35 internal lookups | 271 | 0 |

All 98 failures reported `NoResultError`. Of these, 67 were JSON-LD
shared-list cases and 19 were SHACL extras. The remaining 12 covered
doctests, graph traversal, collections and Turtle. Many cases exercise
the same lookup sites. These counts cannot predict a downstream failure
rate. The earlier `any=False` experiment permitted zero matches and
passed all 271 cases.

The mechanical migration illustrates the cost of changing the default.
It still rejects several answers and cannot recover arbitrary selection.
A production migration should choose the operation for each caller.

| Caller exercised | Observation | Preferred expression or rule |
|---|---|---|
| [Graph.items](../rdflib/graph.py#L1204-L1219) | The existing traversal probes `rdf:nil` for a first item. A valid list containing `false` failed at the terminator. | Stop at nil. Require one first and rest for other cells, preserve false-valued members and map structural failures to the collection error. |
| [SHACL inverse path](../rdflib/extras/shacl.py#L63-L78) | The parser checks for a sequence first. An absent `rdf:first` prevented it from reaching the inverse branch. | Check presence with membership. Validate the operand once the form is known. |
| [RDF-encoded SELECT](../rdflib/plugins/sparql/results/rdfresults.py#L27-L59) | No ASK boolean is expected on the SELECT fixture. | Permit a missing boolean and require a value for each supplied binding. |
| [DOT labels](../rdflib/tools/rdf2dot.py#L98-L105) | With two book labels and unlabelled nodes, the first failure varied between absence and excess across hash seeds. | Choose a display label explicitly, with a fallback for missing labels. |
| [Resource navigation](../rdflib/resource.py#L475-L483) | All four adapted examples preserved the custom wrapper subclass. | Select over wrapped objects. Return an explicit helper fallback unchanged. |

The caller probes exercised unmodified functions with the candidate
graphs and then the corresponding lookup expressions on the same data.
Only the strict replacement and its mechanical migration ran across
the whole focused suite. Production integrations remain unimplemented.

A mypy probe inferred `Node` for `one(g.objects(...))`, `Node | None`
with `default=None` and a pair of nodes for `one(g.predicate_objects(...))`.
It inferred `Any` for `one(resource.objects(...))`. Accurate Resource
projection annotations are a prerequisite for equivalent type information.

## What does the store have to do?

An offline [SPARQLStore](../rdflib/plugins/stores/sparqlstore.py#L368-L394)
subclass intercepted `_query` and supplied an iterator of 1,000 rows.
The repeated-term stream models a projection with repeated results.
These are Python rows consumed and query invocations. Real endpoints may
buffer results. This experiment measures neither network bytes nor latency.

| Operation | Different terms | All terms equal |
|---|---:|---:|
| Current default | 1 row | 1 row |
| `one()`, strict `value()`, explicit `"one"` policy | 2 rows | 2 rows |
| Singular lookup or `one()` over `unique=True` | 2 rows | 1,000 rows |

Each entry above made one query. The existing `any=False` path made
two queries, pulled three rows in total and raised `TypeError`.
The [error formatter](../rdflib/graph.py#L1180-L1199) tries to iterate
the `None` context supplied by this store. Remove the diagnostic rescan
regardless of which spelling wins. The Graph ADR already requires this.

**Open decision.** Is the convenience of a public helper worth one
more import? Its strongest cases are optional single results, filtered
iterators, pairs and distinguishing missing data from excess matches.
If those are uncommon, preserve the existing API and keep the shared
check private. No new method or deprecation of `value()` follows from
this experiment.

The [filtered cardinality survey](20261209-filtered-cardinality.md) found
concentrated use on application records and recommends keeping the match
check private for v8.
