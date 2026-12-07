# The Collection interface in RDFLib 8

!!! note "Status"
    Proposed on 8 December 2026. Examples describe the proposed interface.

## Context

Two reading lists share their final cell. Removing the last book from
one list should leave the other list and the librarian's note intact.
Given a head alone, RDFLib cannot tell which references the caller owns.
The [current deletion code](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/collection.py#L189-L213)
can remove every statement about that cell. Even an unshared list changes
head when it becomes empty. Every empty list uses `rdf:nil`.

[RDF Schema 1.2 §4](https://www.w3.org/TR/2026/WD-rdf12-schema-20261123/)
allows branching and partial descriptions. RDFLib needs a narrower
contract to offer a Python sequence. Callers can inspect any other
shape with ordinary [Graph](20261207-graph-interface.md) operations.

## Proposed decision

### Open an existing list without writing

Keep `Collection(graph, head)` and `graph.collection(head)`. Both give a
live, read-only sequence bound to exactly one graph and one IRI or blank
node. Expose `.graph` and `.head` as read-only properties. Opening a view
checks the arguments without reading or changing the graph. Each new
traversal follows the current graph. Capture `tuple(iter(view))` for a
one-pass snapshot of the values.

```python
from rdflib import Graph, Namespace, RDF
from rdflib.collection import Collection

g = Graph()
ex = Namespace("https://example.org/")
books = Collection.create(g, [ex.first, ex.second])
g.add((ex.alice, ex.reading, books.head))
g.add((ex.bob, ex.reading, books.head))
assert g.collection(books.head)[-1] == ex.second
assert Collection.create(g, []).head == RDF.nil
```

Follow `rdf:rest` in order. Preserve duplicates, zero, false and empty
strings. Return the original [RDF terms](20261207-rdf-term-model.md),
including nested list heads, directional literals and triple terms.
Membership uses RDF term equality. Reading a triple term never asserts it.

Use one iterative traversal for the sequence and `Graph.items(head)`.
Adopt the [SHACL list convention](https://www.w3.org/TR/shacl/#syntax-rule-SHACL-list)
for this interface.

- Each nonterminal cell has exactly one distinct `rdf:first` and one
  distinct `rdf:rest`. The next cell is an IRI or blank node. Allow
  unrelated properties, shared tails and cells without `rdf:type`.
- Only `rdf:nil` represents the empty list. Reject outgoing first or rest links on
  `rdf:nil`, an undescribed nonterminal head, missing or multiple values,
  invalid targets and cycles. Raise `MalformedCollectionError(ValueError)`
  with the head, offending cell and reason. Never choose an arbitrary fork.
- A prefix read checks the cells it visits. Exhaustion checks the whole
  chain, including the terminator. A late error can follow valid items.
  Do not infer snapshot isolation during concurrent edits.

Support integer indexing, negative positions, tuple slices, length,
membership, `index` and `count`. Use `IndexError` for out-of-range
positions and `ValueError` for a failed search. Length and negative
indexes can require a full walk. Avoid [quadratic sequence mixins](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)
by traversing links directly. A full walk needs linear cell visits and
a visited set. Remote execution needs coherent blank node identities
across the walk or one structural graph response.

### Build a new chain explicitly

Use `Collection.create(graph, values, *, head=None)`. Consume a finite
iterable once, validate its members and check the terminator before
writing. For empty input return the `rdf:nil` view without writing.
Reject a supplied non-nil head in that case. For nonempty input allocate
fresh blank cells. An optional IRI or blank node can name the first cell
if it is distinct from `rdf:nil` and has no existing first or rest arcs.
Reject a conflicting head before mutation. Choosing an existing name
makes its new structure visible to every reference to that name.

Write two structural triples per member, following the chain in
[Turtle 1.2 §7.3.6](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/).
Return the view. A failing source or invalid member leaves the graph
unchanged. A backend failure can leave partial writes without a suitable
transaction. The [Store](20261206-store-interface.md) determines those
guarantees.

### Replace only the reference the caller selects

```python
# Alice drops the last book. Bob keeps both.
replacement = Collection.create(g, books[:-1])
g.remove((ex.alice, ex.reading, books.head))
g.add((ex.alice, ex.reading, replacement.head))
assert tuple(g.collection(books.head)) == (ex.first, ex.second)
assert (ex.bob, ex.reading, books.head) in g
```

The example shows separate writes. Use an isolated transaction covering
construction and relinking when atomicity matters. Avoid a broad `set`
when the owner can have other values for that predicate. Never reclaim
cells automatically. Copying costs linear writes and can leave unreachable
triples. Cell metadata and reification stay with their original terms.
Use precise graph edits when shared changes are intentional.

## Alternatives and migration

All six independent designs separated reading from creation. Five favoured
live reads. Five proposed a sequence and one preferred iteration alone.
A validated snapshot gives cheap repeated indexing but can
become stale after graph edits. A streaming-only interface loses common
sequence operations. Keep one creation path and use ordinary Python
materialization for repeated random access.

Deprecate `.uri` and the `uri=` constructor keyword in v8 for removal in
v9. Use `.head` and `head=`. For legacy construction with a fresh head and
nonempty initial sequence, warn and delegate to the factory through v8.
Reject conflicting spellings. Treat appending through construction, using
an undescribed node as an empty list, and in-place writes as v8 breaks.
Reject item assignment, deletion, `append`, `clear` and `+=` before any
graph write. A transparent copy would silently leave the owner's reference
unchanged. Review this break with downstream maintainers before acceptance.

Migrate [SHACL construction](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/shacl.py#L133-L176)
and the [InfixOWL list proxy](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/infixowl.py#L1474-L1548).
Exercise pySHACL's list cloning, named heads, stricter `Graph.items` errors
and the [empty collection case](https://github.com/RDFLib/rdflib/issues/2449).
A serializer must independently check whether shorthand loses cell
identity, metadata or sharing. See [issue #3736](https://github.com/RDFLib/rdflib/issues/3736).

## Acceptance checks

Compare exact triples before and after reading, empty creation, invalid
inputs, failure mid-iteration, replacing one of two references and editing
one list with a shared annotated tail. Exercise long chains, malformed
links, duplicate and false-valued members, external edits and sibling
graph isolation. Test RDF/XML and Turtle round trips. Keep [SPARQL 1.2
collection patterns and property paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
separate. Patterns can contain variables and the path
`rdf:rest*/rdf:first` gives no list-order guarantee.
