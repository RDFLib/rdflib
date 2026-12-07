# The Resource interface in RDFLib 8

!!! note "Status"
    Proposed on 8 December 2026. Keep automatic navigation for IRIs
    and blank nodes. The default for multiple matches in `value()`
    remains open for Graph and Resource together.

## Context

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

## Proposed decision

### Bind one subject to one graph

Keep `Resource(graph, subject)` and `graph.resource(identifier)`. Both
return live handles with read-only `.graph` and `.identifier`. Construction
requires no existing statements and performs no lookup or write. Accept
an IRI or blank node. The Graph factory also accepts a plain Python
string for an IRI. Check term kinds before string conversion so a
literal, variable or triple term cannot silently become an IRI.

Require an explicit [Graph](20261207-graph-interface.md). For a
[Dataset](20261206-dataset-interface.md), choose `ds.default_graph` or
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
intact. A Resource is a navigation aid outside the [RDF term model](20261207-rdf-term-model.md).
Use `.identifier` in raw triples and SPARQL bindings.

| Operation | Meaning |
|---|---|
| `r.objects(p)` | Follow outgoing links. Omitting the predicate selects all outgoing objects. |
| `r.subjects(p)` | Follow incoming links. With an ordinary predicate the results are resources. |
| `r.predicate_objects()` | Iterate outgoing predicate and object pairs. Iterating `r` yields outgoing triples. |
| `r.value(p, any=False)` | Require at most one match. Return the caller's default unchanged for no match and raise `MultipleMatchesError` on a second match. |
| `r.add(p, o)`, `r.set(p, o)`, `r.remove(p, o)` | Add one edge, replace all values for that predicate or remove that edge. Return `None`. |
| `r.remove(p)` | Remove all values of that predicate on this subject only. |

Keep lazy projections and the underlying graph's multiplicity. Allow
[paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/) on
directional reads. A path may reverse direction. For example,
`author.subjects(~ex.name)` can yield a literal. Type path endpoints
accordingly. Keep SPARQL evaluation on Graph and Dataset.

### How many matches are allowed?

Keep `Graph.value()` and `Resource.value()` consistent. Both currently
default to `any=True`. For one open position the proposed v8 behaviour
is as follows. Wrap matched references as described above.

| Matches | `any=True` | `any=False` |
|---|---|---|
| None | Caller’s default, normally `None` | Same |
| One | The match | Same |
| Two or more | Any one match, with no ordering guarantee | Raise `MultipleMatchesError` on the second match |

The current exception, `UniquenessError`, refers to the caller's
assumption that there is at most one match. Two different authors violate that assumption.
Two routes to the same answer can also violate it. In the catalogue
example, both authors might live in Australia.

```python
g.add((ex.alice, ex.country, ex.australia))
g.add((ex.bob, ex.country, ex.australia))
path = ex.author / ex.country
assert list(g.objects(ex.book, path)) == [ex.australia, ex.australia]
assert list(g.objects(ex.book, path, unique=True)) == [ex.australia]
```

Both `g.value(ex.book, path, any=False)` and `book.value(path, any=False)`
raise today. Checking for a single distinct country would require examining
the remaining matches for a different term.

Use `rdflib.exceptions.MultipleMatchesError` for a second match. Keep
`rdflib.exceptions.UniquenessError` as a deprecated alias of the same
class in v8, scheduled for removal in v9. Warn on access to the old
name. Existing `except UniquenessError` clauses must catch the new
exception. Raising or catching via the new name alone must stay quiet.
Use a message such as “Expected at most one match, found at least two.”
Build diagnostics from the original iterator within the selected graph.

Keep the current default in the proposal pending review. A strict default
would catch accidental selection of one answer. It would also break
existing lookups that accept any answer, including paths that reach one
term twice. Use `any=False` when a second match would be a mistake and
`objects()` when all answers matter.

Preserve zero, false and empty literals. Returning a supplied default
unchanged would change current Resource behaviour for an IRI or blank
node fallback, which is wrapped today. Review this independently of
the match policy. A reifier can have multiple `rdf:reifies` values. Use `objects(RDF.reifies)` to
retrieve them. Reading or adding a triple term leaves the described
triple's assertion status unchanged.

### Protect mutation and identity

Accept wrapped references in reads and writes consistently. Unwrap
before validating each position. IRI references can cross graphs. For
a blank node from another handle require a known shared identity scope
or reject implicit unwrapping. A [dataset can share blank nodes](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
between graphs. Equal label strings from independent imports do not
establish identity.

Require an IRI predicate for writes. Reject paths, wildcard predicates,
and missing or invalid replacement objects before any write. For removal
only, retain `remove(p, None)` as the existing spelling of `remove(p)`.
Use explicit graph patterns for broader deletion. Validate the entire
replacement before calling Graph. Backend failure guarantees remain
those of the selected Graph and Store.

Compare and hash by graph handle equality and RDF subject identity.
Apply the [Graph equality rule](20261207-graph-interface.md#distinguish-a-handle-from-its-contents)
so reacquiring the same slot in one store preserves equality and
independent stores remain distinct. Never inspect graph contents.
Drop implicit ordering. Callers should supply a sort key appropriate
to the task.

## Alternatives and migration

All six independent reviewers chose a single graph. Three favoured
automatic wrapping and three favoured raw terms. Raw results work
directly with triples and avoid allocations. Wrapping preserves the
reason to use Resource alongside Graph and supports existing mappers.
Keep one result convention. Avoid a mode switch or parallel `follow()`
method. Four reviewers preferred graph object identity. The proposal
uses the same semantics as Graph to keep repeated lookups predictable.

Choose a graph before replacing dataset-level calls. For a literal or
triple term as the starting object use `g.subjects(p, term)`. Audit
ordering, dictionary keys, missing-value defaults and invalid writes.
Keep existing indexed reads, slices, assignment, transitive navigation
and pair projections as compatibility spellings. Prefer named calls in
new examples. Reject a supplied slice step. `subject_objects()` uses
the focus as a predicate and therefore requires an IRI. `items()` wraps
the members from the [collection traversal](20261208-collection-interface.md).
Keep legacy QName formatting separate from [prefixed names](20261207-namespaces.md).

## Acceptance checks

Test the example through two handles for the same graph and two
independent stores with identical names. Verify subclass propagation,
wrapped predicate round trips, cross-graph blank nodes, inverse and
duplicate paths, unchanged default objects, and invalid replacements
under optimized Python. Test exception alias identity, warnings and
handlers imported under either name. Compare graph memberships before and after
rejection. Exercise unasserted triple terms and directional literals
when the underlying graph supports them.
