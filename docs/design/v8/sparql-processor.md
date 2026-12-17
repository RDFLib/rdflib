# The SPARQL processor in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. The processor contract covers local
    execution and requests delegated to stores.

## Scope

A dataset contains the same statement in its default graph and a named
graph. A user runs `CLEAR DEFAULT`. On the current Memory store, the
named copy can disappear as well. The
[query context](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/sparql/sparql.py#L256-L288)
can select the whole dataset as the active graph. The
[update evaluator](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/sparql/update.py#L43-L105)
then clears through that object. A global read preference has changed
the destination of a write.

A prepared operation also outlives any one execution. Reusing it must
never carry bindings, generated blank nodes, mutable expression state
or the evaluation clock from one call to another.

## Specification

Keep the Python processor, `Graph.query`, `Dataset.query`, their update
counterparts, [`prepare_query` and `prepare_update`](../../migration/v8.md#python-names)
and the [result entry points](sparql-results.md). Separate
preparation, execution and store selection behind these calls.

### Resolve prefixes at preparation

Running the same SPARQL text on a different graph must not silently
change which IRIs it names. Apply the same rule to `query()` and
`update()` on Graph and Dataset, and to `prepare_query()` and
`prepare_update()`. Resolve prefixes from the request's own declarations
first, then from the caller's `init_ns`. Omission, `None` and `{}` supply
no prefixes. Never add built-in, graph, dataset or Store bindings
implicitly. Reject an unresolved prefix before execution or delegation.

Accept a prefix mapping or a `NamespaceManager`.
Snapshot either input at preparation. Passing a manager has the same
effect as passing `dict(manager.namespaces())` at that point. For example,
both calls below select the same IRI.

```python
from rdflib import Graph, Namespace

g = Graph()
ex = Namespace("https://example.org/")
g.bind("ex", ex)
query = "SELECT (ex:item AS ?item) WHERE {}"
assert list(g.query(query, init_ns={"ex": ex})) == [(ex.item,)]
assert list(g.query(query, init_ns=g.namespace_manager)) == [(ex.item,)]
```

Here `g.query(query)` fails because the text omits `PREFIX ex:`. Adding
`PREFIX ex: <https://example.org/>` makes the query portable. The caller
can also pass a manager to reuse [imported hints](namespaces.md#imported-prefixes)
without copying declarations into each query.

Respect SPARQL declaration scope and redeclaration rules within the
request. Keep the caller's bindings unchanged. A prepared operation
retains its expanded IRIs across executions. Delegation must preserve
those IRIs even if the endpoint has different defaults. When sending
text, avoid [duplicate prefix declarations](https://github.com/RDFLib/rdflib/issues/1157).

### Resolve the read dataset and the write destinations independently

Use the [Dataset](dataset.md) preference and its
per-call override to select the initial default for matching. Keep named
graphs available for `GRAPH`. Respect explicit query datasets and the
different roles of `WITH` and `USING` in updates. For a single
[Graph](graph.md), supply that graph as the default
without implicitly exposing its store's other graphs. Resolve bare writes
to that graph. Reject named destinations and store-wide operations on
a graph handle before any part of the request executes. A native engine
that can change only the read default cannot implement this isolation.

```python
from rdflib import Dataset, Namespace

ex = Namespace("https://example.org/")
ds = Dataset()
team = ds.create_graph(ex.team)
t = (ex.alice, ex.knows, ex.bob)
team.add(t)

ds.update(
    "INSERT { ?s ?p ?o } WHERE { ?s ?p ?o }",
    default_graph_scope="named_union",
)
assert t in ds.default_graph
ds.update("CLEAR DEFAULT", default_graph_scope="named_union")
assert t not in ds.default_graph and t in team
```

Resolve explicit graph targets for each solution. An unbound variable
must never become a wildcard removal. Evaluate a modifying operation's
`WHERE` once against the state before the operation. Apply all deletes
before inserting the new statements. Preserve the effects of completed
operations for later operations in a request. Document the store's
transaction guarantees and the handling of uncertain remote outcomes.

Require an atomic path for each [update operation](https://www.w3.org/TR/sparql12-update/),
including operations affecting several graphs. A failed operation leaves
the pre-operation state intact, including earlier caller edits. This does
not promise rollback of a whole multi-operation request. Decline when
the available store cannot meet the requirement. Resolve graph variables
according to the selected profile and operation. A value disallowed in a
graph position must never redirect a write to the default graph.

### Describe resources locally

For local `DESCRIBE`, collect the resources named explicitly or selected
by the query and combine their [concise bounded descriptions](graph.md#describe-a-resource)
in one result graph. Use the same traversal as `Graph.cbd()` with
reification traversal enabled. Shared triples occur once.

On a Graph, describe resources in that graph alone. On a Dataset, use
the query's effective default graph, respecting explicit dataset selection
and the [default graph scope](dataset.md#sparql-12-query-and-update).
A `GRAPH` pattern can bind a resource without adding the named graph's
triples to the description source.

[SPARQL 1.2 Query §16.4](https://www.w3.org/TR/sparql12-query/#describe)
leaves the description algorithm to the query service. A remote endpoint
may return a different description. Delegation still has to respect the
selected dataset and access policy.

### Resolve graph selection before delegation

Keep the source of the selection. Never turn an implicit local preference
into HTTP parameters that override explicit query clauses. Retain repeated
graph parameters. Reject protocol `using-graph-uri` or `using-named-graph-uri`
combined with any `WITH`, `USING` or `USING NAMED` in the request before
dispatch. A service must return a 4xx response for that combination.
See [Protocol §§2.2.4 and 2.3.3](https://www.w3.org/TR/2026/WD-sparql12-protocol-20261120/).

A graph name bound by `GRAPH ?g` may be a blank node. Under the dated
[Update §4.2.3](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/)
draft a substituted `GRAPH ?g` template contributes a named graph only
for an IRI. Omit an ineligible block and retain valid siblings. Test
this asymmetry again at release, including on native stores.

### Give each execution fresh state

Preparation captures source, base, resolved prefixes, the selected
[language version](version-support.md) and a reusable plan.
Keep the plan read-only during execution. Give each call its own
bindings, active graph, clock, blank-node allocations, extension settings
and resource permissions. In particular, every `NOW()` in one query
uses the same instant. Executing a prepared `INSERT DATA` twice allocates
fresh blank nodes on the second call. In an INSERT template, allocate
one blank node per label per solution. Reuse it across graph blocks in
that solution. Test a two-row insertion spanning default and named graphs.

Preserve solution multiplicity through joins and projections unless the
algebra calls for deduplication. A solution with no bound variables is
still one solution. Iteration, length and result writers must agree.
Keep [RDF term identity](rdf-terms.md) distinct from
SPARQL value operations, including inside nested patterns.

Use `TriplePattern` for query patterns with variable positions, including
nested patterns. A concrete `TripleTerm` is an RDF value and contains
no variables. In the 1.2 algebra translate blank node labels in basic
graph patterns to fresh hidden variables excluded from `SELECT *`.
Expand reifier shorthand before validating DELETE templates. An implicit
blank node there is forbidden. See [Query §§4 and 18](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
and [Update example 8](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/).

Include escaped delimiters, surrogate rejection, duplicate VALUES
variables, implicit grouping, correlated EXISTS, triple term ordering
and the triple term and direction functions in profile tests. Compare
[datatype operations](datatypes.md) across executors too.

### Choose an executor before side effects

A native [Store](store.md) can execute a request
when it can honour the language, dataset, bindings, permissions and
result contract. Otherwise use local evaluation over suitable store
operations, or report the limitation. An explicit request for a particular
executor should fail if it cannot be honoured. A late exception from an
executor is never permission to replay a potentially completed update.
A subsequent read must not flush an uncertain write. A local join across
remote scans requires coherent blank-node identity across the inputs.

Apply the [resource access proposal](resource-access.md),
including admission checks for updates containing `SERVICE SILENT`.
For local evaluation, require explicit permission for indirect file and
network reads through dataset resolution, `LOAD` or `SERVICE`. Looking up
a registered empty graph should not fetch its name. Keep permission to
contact a chosen endpoint separate from permission to retrieve arbitrary
resources named by a query. Delegation needs a documented trust policy
because RDFLib cannot enforce the remote service's internal actions.

## Implementation and migration

Fixing individual evaluator bugs is worthwhile immediately. The existing
dispatch and global settings would still leave the meaning of calls
dependent on unrelated code. Replacing the Python engine would impose a
larger migration on extension authors and would still require consistent
scope, term and result handling.

Introduce execution-local state behind the current entry points. Adapt
existing processors and extensions incrementally. A typed, immutable
algebra is a candidate implementation. Benchmark preparation, first row,
completion and memory before committing to a full rewrite. The proposed
external access default affects existing federation users. Include
trusted endpoint examples in the migration guide.

## Acceptance checks

Exercise the prefix example locally and through a store. Test both Graph
and Dataset, queries and updates, directly and after preparation. Reject
undeclared `ex:` and `foaf:` with omitted, empty or unrelated mappings,
even on a graph that binds both. Verify that a failed update writes
nothing. Test an inline declaration overriding a supplied binding.
Rebind the manager or mutate the mapping after preparation. Only a new
preparation should see the change.

Run the graph selection example locally and through a store under all
three instance scopes and with a per-call override. On a fresh Dataset
with shipped defaults, run `INSERT DATA { <https://a.example/s>
<https://a.example/p> <https://a.example/o> }`. Repeat on a fresh
Dataset with the same terms supplied via `init_ns` and prefixed names.
Both must insert exactly one triple in the stored default graph.

Compare local `DESCRIBE <https://example.org/alice>` with `Graph.cbd()`
on the [certificate example](graph.md#describe-a-resource). Expect the
same four triples. Request Alice and the certificate together and verify
that the result still contains four triples. Move the certificate's three
triples to a named graph, leaving the birthplace in the stored default.
Expect one triple under `stored`, none under `named_union` and four under
`all_union`. Verify that an explicit query dataset takes precedence.

Include missing and empty graphs, a two-row duplicate join, one empty
solution, overlapping delete and insert sets, repeated prepared updates
and concurrent calls. Inject an error after a remote write and verify a
single attempt. Denied resource access must issue no request.

Run the [SPARQL 1.1 Query](https://www.w3.org/TR/sparql11-query/) and
[Update](https://www.w3.org/TR/sparql11-update/) suites alongside public
calls with shipped defaults. The [current test harness](https://github.com/RDFLib/rdflib/blob/3b32b155/test/utils/sparql_checker.py#L274-L285)
changes global flags. Track the [1.2 Query](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
and [Update](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/)
drafts separately, including triple patterns, directional literals,
graph names and graph management.

## Related architecture decisions

- [Select RDF and SPARQL versions per operation](../../decisions/20261217-version-selection.md)
- [Separate application bindings from imported prefix hints](../../decisions/20261217-namespace-bindings.md)
- [Scope plugin discovery and selection](../../decisions/20261217-plugin-selection.md)
- [Separate explicit resource access from indirect requests](../../decisions/20261217-resource-access.md)
