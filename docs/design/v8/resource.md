# The Resource interface in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 8 December 2026. Keep automatic navigation for IRIs
    and blank nodes. Resource delegates single-value lookups to Graph.

## Scope

A catalogue editor follows a link from a book to its author and corrects
the author's name in one graph. The editor must be able to tell which
graph will change. In the current implementation,
`ds.resource(author).set(name, value)` can remove a name from a named
graph and insert its replacement in the default graph. See the
[Resource delegation](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/resource.py#L406-L446)
and [aggregate removal](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/graph.py#L2291-L2311).

### What a Resource does today

A Resource remembers the graph and the thing we are looking at. Suppose
the graph says a book has an author, Alice, and Alice has a name.

```python
from rdflib import Graph, Literal, Namespace

ex = Namespace("https://example.org/")
g = Graph()
g.add((ex.book, ex.author, ex.alice))
g.add((ex.alice, ex.name, Literal("Alice")))

# Graph returns the author's IRI. Supply it to the next lookup.
author_id = g.value(ex.book, ex.author)
assert g.value(author_id, ex.name) == Literal("Alice")

# Resource remembers the graph while we follow the author link.
book = g.resource(ex.book)
author = book.value(ex.author)
assert author.identifier == ex.alice
assert author.value(ex.name) == Literal("Alice")
```

Both styles work today. The proposed v8 interface keeps both. If we
add a second author, the question is how many answers the caller expects.

```python
book.add(ex.author, ex.bob)
assert {a.identifier for a in book.objects(ex.author)} == {ex.alice, ex.bob}
```

Both authors are valid. The caller may want all authors, any one author,
or a check that the book has at most one author. These are different
questions about the same graph.

## Specification

### Bind one subject to one graph

Keep `Resource(graph, subject)` and `graph.resource(identifier)`. Both
return live handles with read-only `.graph` and `.identifier`. Construction
requires no existing statements and performs no lookup or write. Accept
an IRI or blank node. The Graph factory also accepts a plain Python
string for an IRI. Check term kinds before string conversion so a
literal, variable or triple term cannot silently become an IRI.

Require an explicit [Graph](graph.md). For a
[Dataset](dataset.md), choose `ds.default_graph` or
a named view. Neither SPARQL union matching nor other graph names can
widen the handle's scope.

```python
from rdflib import Dataset, Literal, Namespace
from rdflib.resource import Resource

ex = Namespace("https://example.org/")
ds = Dataset()
team = ds.create_graph(ex.team)
book = team.resource(ex.book)
book.add(ex.author, ex.alice)
author = book.value(ex.author, any=False)
assert isinstance(author, Resource)
author.set(ex.name, Literal("Alice"))
assert (ex.alice, ex.name, Literal("Alice")) in team
assert len(ds.default_graph) == 0
```

### Preserve navigation

Use Graph operations for raw terms. With Resource, wrap each returned
IRI or blank node in a handle on the same graph, including predicates.
Preserve the wrapper subclass for ordinary mapper subclasses that
accept `(graph, subject)`. This is documented [mapper behaviour](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/resource.py#L303-L348).
Keep the wrapping mechanism internal. Return literals and triple terms
unchanged, with their lexical form, language, direction or nested terms
intact. A Resource is a navigation aid outside the [RDF term model](rdf-terms.md).
Use `.identifier` in raw triples and SPARQL bindings.

| Operation | Meaning |
|---|---|
| `r.objects(p)` | Follow outgoing links. Omitting the predicate selects all outgoing objects. |
| `r.subjects(p)` | Follow incoming links. With an ordinary predicate the results are resources. |
| `r.predicate_objects()` | Iterate outgoing predicate and object pairs. Iterating `r` yields outgoing triples. |
| `r.value(p, any=False)` | Require at most one match. On a miss, use the fallback rules below. Raise `MultipleMatchesError` on a second match. |
| `r.add(p, o)`, `r.set(p, o)`, `r.remove(p, o)` | Add one edge, replace all values for that predicate or remove that edge. Return `None`. |
| `r.remove(p)` | Remove all values of that predicate on this subject only. |

Keep lazy projections and the underlying graph's multiplicity. Allow
[paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/) on
directional reads. A path may reverse direction. For example,
`author.subjects(~ex.name)` can yield a literal. Type path endpoints
accordingly. Keep SPARQL evaluation on Graph and Dataset.

### How many matches are allowed?

Keep `Resource.value(p=RDF.value, o=None, default=None, any=True)`.
Delegate the lookup to the bound graph. With `any=True`, return any
matching value. With `any=False`, Graph raises `MultipleMatchesError` as
soon as the iterator yields a second match. Both settings allow zero
matches and use the supplied fallback. See the
[Graph lookup contract](graph.md#look-up-one-value).

Wrap a matching IRI or blank node in a Resource on the graph being
searched, preserving the wrapper subclass. Apply the same rule to a raw
IRI or blank node supplied as a fallback. If the fallback is already a
Resource, return that exact Python object on a miss, even when it belongs
to another graph. It retains its original graph and subclass. A literal,
including zero, false or an empty string, is returned unchanged. The
default fallback is `None`.

Two authors can yield two matches even when both live in Australia.

```python
g.add((ex.alice, ex.country, ex.australia))
g.add((ex.bob, ex.country, ex.australia))
path = ex.author / ex.country
assert list(g.objects(ex.book, path)) == [ex.australia, ex.australia]
assert list(g.objects(ex.book, path, unique=True)) == [ex.australia]
```

Both `g.value(ex.book, path, any=False)` and `book.value(path, any=False)`
raise on the second path to Australia. Resource propagates the error
from Graph, which builds the diagnostic from the first two matches in
the original iterator. The v8 deprecated name `UniquenessError` catches
the same exception and is scheduled for removal in v9.

A reifier can have multiple `rdf:reifies` values. Use `objects(RDF.reifies)`
to retrieve them. Reading or adding a triple term leaves the described
triple's assertion status unchanged.

### Protect mutation and identity

When a caller supplies a Resource as a term in a read or write, use its
`.identifier` and validate that term for the requested position. An IRI
or blank node can come from another graph, including one in a different
store. The receiving Resource's graph determines where the operation
takes place. Passing a blank node explicitly reuses that term. A label
such as `_:alice` in separately parsed Turtle documents has local scope.
See [RDF Concepts on blank nodes](https://www.w3.org/TR/rdf12-concepts/#section-blank-nodes).

For example, the authority graph describes Alice and the catalogue
records her authorship. Passing `alice` has the same effect as passing
`alice.identifier`.

```python
from rdflib import BlankNode, Graph, Literal, Namespace

ex = Namespace("https://example.org/")
authority = Graph()
catalogue = Graph()
alice = authority.resource(BlankNode())
alice.add(ex.name, Literal("Alice"))
book = catalogue.resource(ex.book)
book.add(ex.author, alice)

assert set(catalogue) == {(ex.book, ex.author, alice.identifier)}
assert set(authority) == {(alice.identifier, ex.name, Literal("Alice"))}
assert book.value(ex.author).graph is catalogue
```

Require an IRI predicate for writes. Reject paths, wildcard predicates,
and missing or invalid replacement objects before any write. For removal
only, retain `remove(p, None)` as the existing spelling of `remove(p)`.
Use explicit graph patterns for broader deletion. Validate the entire
replacement before calling Graph. Delegate `r.set(p, o)` and item
assignment to the selected graph's [atomic replacement](graph.md#replace-values-atomically).
Keep the `None` return from `r.set()` and propagate the graph's errors.

Compare and hash by graph handle equality and RDF subject identity.
Apply the [Graph equality rule](graph.md#distinguish-a-handle-from-its-contents)
so reacquiring the same slot in one store preserves equality and
independent stores remain distinct. Never inspect graph contents.
Drop implicit ordering. Callers should supply a sort key appropriate
to the task.

## Design notes and migration

All six independent reviewers chose a single graph. Three favoured
automatic wrapping and three favoured raw terms. Raw results work
directly with triples and avoid allocations. Wrapping preserves the
reason to use Resource alongside Graph and supports existing mappers.
Keep one result convention. Avoid a mode switch or parallel `follow()`
method. Four reviewers preferred graph object identity. The proposal
uses the same semantics as Graph to keep repeated lookups predictable.

Choose a graph before replacing dataset-level calls. For a literal or
triple term as the starting object use `g.subjects(p, term)`. Audit
ordering, dictionary keys and invalid writes.
Keep existing indexed reads, slices, assignment, transitive navigation
and pair projections as compatibility spellings. Prefer named calls in
new examples. Reject a supplied slice step. `subject_objects()` uses
the focus as a predicate and therefore requires an IRI. `items()` wraps
the members from the [collection traversal](collection.md).
Keep legacy QName formatting separate from [prefixed names](namespaces.md).

## Acceptance checks

Test the example through two handles for the same graph and two
independent stores with identical names. Verify subclass propagation,
wrapped predicate round trips, inverse and duplicate paths, and invalid
replacements under optimized Python. Inject a confirmed failure during
`r.set(p, o)` and item assignment. Both must preserve all prior objects
in the selected graph and leave sibling graphs untouched.

On a miss with either setting of `any`, check the default `None`, identity
of a literal fallback and subclass-aware wrapping of raw IRI and blank
node fallbacks. Supply an existing Resource from another graph as
`default=alice`. Assert `result is alice` and `result.graph is authority`,
where `authority` is Alice's original graph. Then add a match for the
same identifier in the graph being searched. Repeat the lookup and
assert that the result wraps that identifier on the searched graph.

Test exception alias identity, warnings and
handlers imported under either name. Compare graph memberships before and after
rejection. Exercise unasserted triple terms and directional literals
when the underlying graph supports them.

Exercise wrapped blank-node arguments across two graphs in one dataset
and across independent stores. Compare reads and each of `add`, `set`
and `remove` with passing the same raw identifier. Check the exact graph
contents after each write and the graph of each returned Resource. A
wrapped blank node in predicate position still fails write validation.

## Related architecture decisions

- [Separate Graph and Dataset](../../decisions/20261217-graph-and-dataset.md)
- [Compare graphs by the handles they represent](../../decisions/20261217-graph-identity.md)
- [Guarantee atomic replacement](../../decisions/20261217-atomic-replacement.md)
