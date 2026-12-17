# SPARQL results in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. The examples describe the v8 design.

## Scope

`SELECT ?x WHERE {}` has one solution. On [the current result path](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/query.py#L340-L379),
length can report one while iteration yields nothing. A second iterator
can also miss a row already read by the first. An application should be
able to inspect a result, iterate it and serialize the same answers.

Six independent design reviews converged on three result shapes and
replayable SELECT rows. The trade-offs concern the cost of replay,
compatibility with mutable plugin objects and support for large exports.

## Specification

Keep `Graph.query()`, `Dataset.query()` and `Result.parse()`. Return one
of three concrete types from `rdflib.query`, with `Result` as their common
base. Apply the same contract to the [processor](sparql-processor.md),
[Store](store.md) and built-in readers. Use
`isinstance` for narrowing. Keep `.type` for existing code.

| Result | Public behaviour |
|---|---|
| `SelectResult` | `.vars` is an ordered tuple of variables even when no rows match. Iterate immutable `ResultRow` values. |
| `AskResult` | `.answer` is a boolean. `bool(result)` returns the answer, including `False`. |
| `GraphResult` | `.graph` is a Graph. Iterate its triples and use RDF writers. Preserve CONSTRUCT or DESCRIBE when known. Use GRAPH for an RDF response whose query form is unknown. |

### Separate a solution from its projection

Publish `SolutionMapping = Mapping[Variable, RDFTerm]` in `rdflib.typing`.
It contains only bound variables. A row projects a solution onto its
columns. Keep integer and slice access, unpacking and lookup by variable
or bare name. An unbound cell is `None`. An unknown column raises
`KeyError`. Prefer brackets for names like `index` that collide with
methods. Expose the sparse projection as read-only `row.bindings`.

```python
from rdflib import Graph
from rdflib.query import SelectResult

result = Graph().query("SELECT ?x WHERE {}")
assert isinstance(result, SelectResult)
row, = result
assert row["x"] is None
assert dict(row.bindings) == {}
assert len(result) == 1
assert list(result) == [row]
```

Keep duplicate and zero-column solutions. In particular, `SELECT * WHERE {}`
produces one zero-column row. A failed match produces none. Preserve
delivery order without promising a stable query order beyond the
[SPARQL Query rules](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/).

### Replay and resource ownership

Feed one lazy cache from the producer. Each iterator starts at row zero
and has its own position. Truth testing needs at most the first row.
Length and a complete `.bindings` snapshot exhaust the producer.
Serialization starts at zero even after partial iteration. Remember a
producer failure at its position so every reader sees the same prefix
and error. Never reissue the query to replay it.

This retains memory proportional to consumed rows. For large exports,
provide a separate context-managed `stream_select()` on Graph and
Dataset with a single-pass iterator, no length and no replay. Specify
this requirement before execution. Decline if the selected path requires
materializing the entire result. A streaming result does not guarantee
that the query plan can sort or aggregate in bounded memory.

Close owned resources on exhaustion, failure, explicit close or context
exit. Leave borrowed streams open. After early close, cached rows remain
available and advancing beyond them reports closure. Never report a
partial result as complete.

### Transport and migration

Use shared term decoding for [JSON](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/)
and SERVICE. Share blank node identities across rows and nested terms
within one response. Allocate fresh identities across independent
responses. A triple term occupies one cell. Preserve lexical spelling,
language and direction, including `its:dir` in JSON. Keep link metadata
and response [version](version-support.md) where supplied.
Test [XML](https://www.w3.org/TR/2026/WD-sparql12-results-xml-20261119/)
and [TSV](https://www.w3.org/TR/2026/WD-sparql12-results-csv-tsv-20261119/)
independently, including an all-unbound single-column TSV row. CSV is
a lossy export that can conflate unbound cells and empty strings.

Adapt legacy processor dictionaries and plugin results at dispatch.
Keep a read-only SELECT `.bindings` snapshot and attribute lookup for
non-conflicting row names. Migrate plugins that mutate result payloads
to typed constructors. Preserve legacy construction through an adapter
in v8. Deprecate `.askAnswer`, singleton ASK iteration and ASK length
in v8 for removal in v9. Use `.answer` instead. Test interleaved readers,
false ASK, both graph query forms, partial serialization, late errors,
early close and type narrowing across local, delegated and parsed results.

## Related architecture decisions

- [Select RDF and SPARQL versions per operation](../../decisions/20261217-version-selection.md)
- [Scope plugin discovery and selection](../../decisions/20261217-plugin-selection.md)
