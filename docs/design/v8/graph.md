# The Graph interface in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. Examples describe the proposed interface.

## Scope

A caller passes a named graph to a function that takes a `Graph`.
The function should be able to add triples, follow paths and replace a
value without knowing whether any other graphs exist in the store.

Today a dataset can be passed anywhere a graph is expected, even though
iterating it yields quads. A graph view can also expose its entire store
to a plugin. For example, the [N-Quads parser](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/nquads.py#L75-L94)
can replace the default graph of a temporary dataset and remove the
original from shared storage. Parsing through a named view can therefore
erase unrelated statements.

## Specification

A `Graph` is a mutable view of one set of asserted triples. Preserve
ordinary construction, iteration, membership, tuple patterns, slicing,
projections, property paths and fluent mutation. A
[Dataset](dataset.md) provides live views and owns
graph creation and removal. It has its own interface and does not inherit
from `Graph`.

```python
from rdflib import Dataset, Literal, Namespace

ex = Namespace("https://example.org/")
ds = Dataset()
alice = (ex.alice, ex.name, Literal("Alice"))
ds.default_graph.add(alice)
team = ds.create_graph(ex.team)
team.add_many([alice, (ex.bob, ex.name, Literal("Bob"))])
team.remove((None, ex.name, None))

assert len(team) == 0
assert ds.has_graph(ex.team)
assert alice in ds.default_graph
```

### Keep operations within the selected graph

- `add_many(triples)` consumes a triple iterable and supplies the receiving
  graph to the bulk writer. Return the receiving graph. Use the same path
  for `+=`. Retain the v7 `addN` quad filter as a [deprecated adapter](../../migration/v8.md#bulk-addition)
  in v8 and remove it in v9. Callers with mixed input must explicitly
  select their triples or send quads to a Dataset.
- Streaming batches may retain a successful prefix. For replacement of
  one subject's values for a predicate, use [`set()`](#replace-values-atomically).
- Send dedicated dataset syntaxes such as N-Quads and TriG to Dataset
  for parsing. For formats such as JSON-LD that can express either shape,
  restrict the parser to a graph sink and reject named graph output.
  No plugin may redirect a graph write to a sibling. A graph serialization
  includes only its own triples.
- An ordinary [SPARQL](sparql-processor.md) call on a graph sees
  that graph as its initial default. It cannot reach sibling graphs by
  knowing their names. Use Dataset for multi-graph operations. External
  resolution requires a separate [policy](resource-access.md).
  The receiving graph is also the sole write destination. For example,
  `team.update("CLEAR DEFAULT")` clears only the team. Reject requests
  requiring named targets or store-wide management before execution,
  even if a target is computed or the native engine accepts the request.
- A graph borrows the Store supplied to it. Acquire a graph from the
  [transaction view](transactions.md#pass-a-graph-from-the-transaction)
  to include its edits. A borrowed graph cannot finish the transaction
  or close the shared session on the new interface.

### Replace values atomically

`g.set((s, p, o))` replaces **all** objects of `(s, p)` in this graph
with exactly `o` and returns `g`. If there were no values, it inserts
the triple. If `o` was already one of several values, only `o` remains.
Other predicates, subjects and graphs are unaffected.

```python
from rdflib import Graph, Literal, Namespace

ex = Namespace("https://example.org/")
g = Graph()
g.add((ex.alice, ex.name, Literal("Alice")))
g.add((ex.alice, ex.name, Literal("Ally")))
g.set((ex.alice, ex.name, Literal("Alice Smith")))
assert set(g.objects(ex.alice, ex.name)) == {Literal("Alice Smith")}
```

Validate the complete triple before writing, including under optimised
Python. A confirmed failure preserves every previous value. Readers
must never see an intermediate deletion or a mixture of old and new
values from the replacement. If the [Store](store.md#atomic-value-replacement)
cannot guarantee this for the selected graph and terms, raise an
unsupported-operation error before mutation. If a remote write may
have succeeded, report the uncertainty separately and do not retry.

The same guarantee applies inside a [transaction](transactions.md).
A caller who catches a confirmed replacement failure can continue with
the previous values and earlier edits intact. If the backend can only abort
the entire transaction, decline the replacement before writing. Success
remains subject to the caller's eventual commit or rollback. A standalone
`set()` does not require the application to open a transaction.

### Graph set operators

For two graphs, ordinary binary operators return a new, independent
Graph. Augmented assignment updates the left graph and returns that
same object. Other handles for the graph see the changes.

- Union uses `g + h` or `g | h`. Both `g += h` and `g |= h` add to `g`.
- Intersection uses `g & h`. Use `g &= h` to keep only shared triples.
- Difference uses `g - h`. Use `g -= h` to remove the triples in `h`.
- Symmetric difference uses `g ^ h`. Use `g ^= h` to remove shared
  triples and add those found only in `h`.

New graphs inherit [namespace hints](namespaces.md#combining-graphs)
from both operands for union, intersection and symmetric difference.
Difference (`g - h`) inherits hints only from `g`, since only its triples
can survive. The deprecated intersection spellings follow the same rule
as `g & h` while available.

In-place operations change triples only. Preserve the receiving graph's
bindings and hints, including those shared with sibling views. For
example, `g += h`, `g |= h` and `g.add_many(iter(h))` have the same effect
on the receiving graph even when `h` supplies additional prefixes.

Compare triples by RDF term identity. Preserve shared blank nodes and
include each matching triple once. For example, a catalogue can preview
an intersection before applying it.

```python
from rdflib import Graph, Namespace

ex = Namespace("https://example.org/")
catalogue, available = Graph(), Graph()
first = (ex.library, ex.holds, ex.book1)
second = (ex.library, ex.holds, ex.book2)
catalogue.add(first).add(second)
available.add(first)
original = catalogue

preview = catalogue & available
assert set(preview) == {first}
assert second in original

catalogue &= available
assert catalogue is original
assert set(original) == {first}
```

Keep `+` alongside `|` for existing uses such as
[combining RDF responses](https://github.com/RDFLib/pyLDAPI/blob/c9be295b4ed772437d1a3c31b0de2c28140c4c20/pyldapi/helpers.py#L47-L66)
and `sum(graphs, Graph())`. This also preserves the familiar pairing
with `+=`. The in-place union
rule addresses [#1188](https://github.com/RDFLib/rdflib/issues/1188).
Deprecate `*` and `*=` for removal in v9. Both keep returning a separate
intersection during v8. See the [migration guide](../../migration/v8.md#graph-set-operators)
before replacing `*=`.

### Look up one value

Keep the existing `Graph.value()` signature and positional arguments.
The predicate defaults to `RDF.value`. For a pattern with one open
position, return the caller's `default` (normally `None`) on a miss
under either setting of `any`.

| Matches in this graph | `any=True` (default) | `any=False` |
|---|---|---|
| Zero | Return the fallback. | Return the fallback. |
| One | Return the matching term. | Return the matching term. |
| Two or more | Return the first term yielded. Ordering is unspecified. | Raise `MultipleMatchesError` on the second match. |

Count each result yielded by the lookup, including two paths to the same
term. Keep the at-most-one check in `Graph.value()`. Resource delegates
to it. The proposed public and private `one()` helpers are dropped.

Fix the strict lookup's error path in place. As soon as the original
iterator yields a second match, raise `rdflib.exceptions.MultipleMatchesError`.
Use the lookup pattern and the two observed matches for diagnostics.
The current implementation rescans the store with an unrestricted context.
That can expose sibling graph data or fail while formatting store-specific
context information. The two matches already establish the error.

Deprecate `rdflib.exceptions.UniquenessError` in v8 and remove the old
name in v9. During v8 both names resolve to the same class, so existing
imports and exception handlers still work. Emit `DeprecationWarning` on
access to the old name. Using the new name alone emits no warning.

### Bind convenience views to one graph

Use `g.collection(head)` to read and edit an [RDF list](collection.md)
and `g.resource(subject)` to [navigate references](resource.md).
Both bind the selected graph without inserting any triples. On a Dataset,
first select the default graph or a named graph. Neither view inherits
the SPARQL default graph scope.

### Distinguish graph nodes, nested terms and reification

Follow [Concepts §§3.1–3.2](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).
Keep `all_nodes()` limited to subjects and objects of asserted triples.
A triple term in object position counts as one node. Its nested blank
nodes still matter for groundness, skolemization and isomorphism.
Traverse nested terms for these operations with one blank-node mapping
across the input, including graph names for a dataset.

Model [reification](https://www.w3.org/TR/2026/WD-rdf12-schema-20261123/)
with ordinary triples. Use `g.subjects(RDF.reifies, term)` to find
reifiers and `g.objects(reifier, RDF.reifies)` to inspect their objects.
Both directions may have multiple answers. Check assertion in the
specific graph. Avoid a single reifier or assertion flag on a term.
Retain the legacy `rdf:Statement` vocabulary. Test that descriptions
using it survive independently of `rdf:reifies`.

### Describe a resource

Keep `g.cbd(resource, *, target_graph=None, include_reifications=True)`.
Build a [concise bounded description](https://www.w3.org/submissions/CBD/)
from `g` alone. Add it to the supplied target and return that graph, or
return a new graph if the caller omitted the target.

1. Include every triple in `g` whose subject is the resource.
2. Recursively describe blank nodes in object position. When an object
   is a triple term, follow blank nodes in its subject and object,
   descending through nested triple terms at any depth. Apply this rule
   for every predicate, including `rdf:reifies`.
3. By default, for each triple included from `g`, recursively describe
   every matching legacy reification and every RDF 1.2 reifier linked by
   `rdf:reifies` to that exact triple term. Include all outgoing triples
   of each reifier, even when it reifies several propositions.

Stop revisiting resources on cycles. Setting `include_reifications=False`
skips step 3 for both vocabularies. Steps 1 and 2 still apply, so describing
a reifier directly includes its outgoing `rdf:reifies` statements.

For example, this [RDF 1.2 Turtle](https://www.w3.org/TR/rdf12-turtle/)
graph asserts Alice's birthplace. The certificate also describes a claim
about Bob.

```turtle
@prefix : <https://example.org/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

:alice :birthPlace :Brisbane .
:certificate rdf:reifies <<( :alice :birthPlace :Brisbane )>> ,
                         <<( :bob :fatherOf :alice )>> ;
             :issuedBy :registry .
```

Alice's description contains all four triples. Bob's is empty. Mentioning
Bob inside a triple term neither asserts the fatherhood claim nor makes
the certificate discoverable from Bob. These distinctions follow
[RDF 1.2 Concepts §1.5](https://www.w3.org/TR/rdf12-concepts/).
[Local SPARQL `DESCRIBE`](sparql-processor.md#describe-resources-locally)
uses the same traversal.

A blank node inside a triple term can have a description of its own.
Consider this separate graph.

```turtle
@prefix : <https://example.org/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

:claim rdf:reifies <<( :alice :address _:address )>> .
_:address :city "Brisbane" ;
          :country "Australia" .
```

Describing `:claim` returns all three triples, even with
`include_reifications=False`. Step 2 follows `_:address` so the reader
can identify the place. The result leaves `:alice :address _:address`
unasserted. Describing `:alice` still returns an empty graph.

### Distinguish a handle from its contents

Two graph handles compare equal when they refer to the same Store
instance and select the same graph in the same role (asserted or
quoted). A single-graph store has one effective graph selector. Two
stores can use the same graph name and still have distinct handles.

Use the same information for hashing. Comparing or hashing handles
never reads triples or contacts a backend. A dictionary keyed by
`team` still finds its entry through `ds.get_graph(ex.team)` after
`team.remove((None, None, None))`. This also holds if the named graph
is dropped and recreated in the same Store, because [views follow the
graph slot](dataset.md#working-with-graphs).

Use `set(g) == set(h)` for exact triple equality on small graphs. Use
`g.isomorphic(h)` to allow blank-node renaming. Share one implementation
with `rdflib.compare.isomorphic` and apply one mapping across ordinary
and nested [RDF terms](rdf-terms.md). A change of predicate
cannot be explained by renaming a blank node. This distinction follows
the concept of [graph isomorphism](https://www.w3.org/TR/rdf11-concepts/#graph-isomorphism).
Python handle equality remains a library design choice. See the
discussions of [content equality](https://github.com/RDFLib/rdflib/issues/2105)
and [hashing mutable graphs](https://github.com/RDFLib/rdflib/issues/719).

Remove implicit graph ordering in v8. Comparing two graphs with `<`,
`<=`, `>` or `>=` raises `TypeError`. Sorting by name is an application
choice. Interpreting these operators as subset tests could silently
turn a comparison into a scan of a remote graph. See the
[migration examples](../../migration/v8.md#graph-comparisons).

## Migration

Applications that group by name should key on
the identifier explicitly. For a graph algorithm, choose the dataset's
default graph or a named graph. To run it over all distinct triples,
[copy the triples into a separate graph](dataset.md#rdf-12-data-and-interchange).

## Acceptance checks

Run the opening example with independent handles for the same name. Verify
bulk insertion with equal but separately constructed IRIs, isolation
after an invalid replacement, and unchanged sibling data after rejected
input. Give a sibling graph a third matching object. Verify that a
strict lookup sees only local matches and that the exception cannot
mention the sibling object or trigger another store scan. Exercise a store
that supplies no context iterator and a lookup iterator that fails on a
third pull. Both must report `MultipleMatchesError` on the second match.

Run the replacement example on the default Memory store and a named
graph. Cover absent values, an existing target among several values,
false-valued literals and the same triple in a sibling. Verify that
`set()` returns the receiving graph. Repeat invalid inputs with
`python -O` and verify that the Store receives no writes. Exercise the
[Store failure checks](store.md#acceptance-checks).

Run the set operator example and repeat with a named graph. Check both
the result and the original through a second handle. Editing a binary
result must leave both inputs unchanged. For each in-place operation,
verify object identity, exact triples and unchanged sibling graphs.
Include a shared blank node and two handles for the same graph. In the
latter case, union and intersection preserve its triples, while difference
and symmetric difference clear them without dropping the graph.
Give the two operands distinct prefixes. Verify that each new graph
inherits the expected hints, even for an empty intersection. Run every
in-place operator on a named graph and check that the namespace listings
of the receiver, source and a sibling view remain unchanged.

For the [certificate example](#describe-a-resource), compare exact triples.
With reification traversal disabled, Alice's description contains only
her birthplace and the certificate's own description still contains all
three outgoing triples. Remove the birthplace assertion and verify that
Alice's description is empty even if a sibling graph asserts it. Repeat
with legacy reification, multiple reifiers for one triple and a cycle
through a blank node. Verify termination and preservation of existing
target triples. Never add an assertion by unpacking a triple term.

For the address example, verify the same three triples under both
settings of `include_reifications`. Repeat with the blank node in the
subject of a nested triple term under an ordinary predicate. Reach the
same node through two terms and a cycle. Preserve its identity, include
each triple once and exclude statements found only in a sibling graph.

Use two handles for the same graph as interchangeable dictionary keys.
Check equal hashes and stable lookup after mutation and recreation.
Verify that different names in a dataset, identical names in independent
stores and asserted and quoted graphs with the same name remain distinct
in a set. Check comparisons and hashing with backend reads disabled.
Exercise all four ordering operators, including a graph compared with
itself. Verify that an explicit sort key works and that changing a
predicate in a blank-node graph makes isomorphism fail.

For ordinary [streaming parsing](rdf-io.md), permit a valid
prefix in the receiving graph on late failure. Test a mixed-format
document with a final named graph. It must never write to a sibling.
Require staging or an equivalent atomic path for SPARQL loads.

## Related architecture decisions

- [Adopt the RDF 1.2 term model](../../decisions/20261217-rdf-term-model.md)
- [Separate application bindings from imported prefix hints](../../decisions/20261217-namespace-bindings.md)
- [Separate Graph and Dataset](../../decisions/20261217-graph-and-dataset.md)
- [Compare graphs by the handles they represent](../../decisions/20261217-graph-identity.md)
- [Guarantee atomic replacement](../../decisions/20261217-atomic-replacement.md)
