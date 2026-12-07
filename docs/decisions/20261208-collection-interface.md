# The Collection interface in RDFLib 8

!!! note "Status"
    Proposed on 8 December 2026. Edit shared lists in place. How to
    handle transitions to and from the empty list remains open.

## Context

Alice and Bob share a reading list. They both refer to the same first
cell in the same graph. When Alice adds a book, Bob should see it too.
Two separately constructed lists can have identical contents without
sharing any cells.

Sharing can also start partway through a list. If two lists share a
final cell, unlinking it from one predecessor should preserve the
other link and any notes on the cell.
The [current deletion code](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/collection.py#L189-L213)
can remove every statement about that cell. Even an unshared list changes
head when it becomes empty. Every empty list uses `rdf:nil`.

[RDF Schema 1.2 §4](https://www.w3.org/TR/2026/WD-rdf12-schema-20261123/)
allows branching and partial descriptions. RDFLib needs a narrower
contract to offer a Python sequence. Callers can inspect any other
shape with ordinary [Graph](20261207-graph-interface.md) operations.

## Proposed decision

A Collection follows the cells starting at its head. Edits change
those cells in the graph. Every traversal through an edited link sees
the change. Creating an independent list is an explicit operation.

### Open an existing list without writing

Keep `Collection(graph, head)` and `graph.collection(head)`. Both give a
live, mutable sequence bound to exactly one graph and one IRI or blank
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

### Edit a shared list in place

Continue the example above. Each reader opens the list independently.

```python
alice_books = g.collection(g.value(ex.alice, ex.reading, any=False))
bob_books = g.collection(g.value(ex.bob, ex.reading, any=False))
assert alice_books.head == bob_books.head == books.head

alice_books.append(ex.third)
assert tuple(bob_books) == (ex.first, ex.second, ex.third)

bob_books[0] = ex.fourth
assert tuple(alice_books) == (ex.fourth, ex.second, ex.third)
```

Support `append`, `extend`, `+=`, item assignment and deletion through
the same view. Follow Python list bounds and negative indexing.
Validate the chain, all inputs and the proposed edit before writing.
An invalid index, malformed list or failed input iterator leaves the
graph unchanged. Skip writes for unchanged values. Backend failures
have the same transaction limits as construction.

- Appending links the last cell to fresh cells. Both reading properties
  still point to the original head. Lists sharing the last cell also
  see the addition.
- Assignment replaces the selected cell's `rdf:first`. Every list
  containing that cell sees the replacement.
- Deleting a later item redirects its predecessor's `rdf:rest`. Only
  traversals through that predecessor follow the new link. A second
  predecessor can still lead to the removed cell.
- To delete the first item while keeping a nonempty list, copy the
  successor's first and rest values into the head. Other references to
  the successor still see its original values. The two cells now have
  independent first values. Metadata stays with its original cell.

Change only the required structural triples. Never delete all statements
about a cell or automatically reclaim detached cells. A caller who wants
an independent chain can use `Collection.create(g, list(books))` and
explicitly point the desired reference at the new head. This copies the
list structure and retains the original member terms.

### Open question about empty lists

Could a blank node with just a rest link stand for an empty list?

```turtle
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

_:list rdf:rest rdf:nil .
```

This is valid RDF. The **tail** is empty. [RDF Schema 1.1 §5.2.4](https://www.w3.org/TR/rdf-schema/#ch_nil)
and the [RDF 1.2 Schema draft §4.4](https://www.w3.org/TR/rdf12-schema/#ch_nil)
use this exact pattern for a one-item list whose item is unspecified.
That convention imposes no formal cardinality constraint on RDF graphs.
Adding `_:list rdf:first "Tea" .` in the same document completes the cell.

Today RDFLib skips the missing item and yields no values. Treating
that as an empty list would hide incomplete data. Under the proposed
[SHACL list convention](https://www.w3.org/TR/shacl/#dfn-shacl-list),
traversal raises `MalformedCollectionError` at this cell. Ordinary
graph operations can still read or write the triple. Use `rdf:nil`
itself for an empty list, written `()` in [Turtle](https://www.w3.org/TR/rdf12-turtle/#collection).

Every list ends at `rdf:nil`, which also represents every empty list.
If Alice and Bob both point to `rdf:nil`, the graph cannot tell us
whether they intend to share future additions. Writing a first item
on `rdf:nil` would also change the terminator of every unrelated list.

Clearing a nonempty list or deleting its sole item poses the reverse
problem. The old head cannot become `rdf:nil` in place. Redirecting
every incoming triple could change unrelated statements about that node.

For review, keep a head fixed and reject edits that require a different
head before writing. Clearing an already empty list is a no-op. To cross
the boundary, callers could explicitly relink the intended references
to `rdf:nil` or to a newly created list. Decide whether these operations
warrant a convenience method. Ordinary shared edits need no referring
property and never copy the whole chain automatically.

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
Reject conflicting spellings. Existing callers can continue to edit
nonempty lists by head while the head remains stable. Audit code that
appends during construction, treats an undescribed node as an empty list
or relies on destructive cleanup of detached cells.

Migrate [SHACL construction](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/shacl.py#L133-L176)
and the [InfixOWL list proxy](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/infixowl.py#L1474-L1548).
Exercise pySHACL's list cloning, named heads, stricter `Graph.items` errors
and the [empty collection case](https://github.com/RDFLib/rdflib/issues/2449).
A serializer must independently check whether shorthand loses cell
identity, metadata or sharing. See [issue #3736](https://github.com/RDFLib/rdflib/issues/3736).

## Acceptance checks

Compare exact triples before and after reading, empty creation, invalid
inputs, failure mid-iteration and a no-op edit. Exercise two views on one
head, two independent chains with equal members, two predecessors of an
annotated tail and deletion at the head. Check both readers after each
edit. Cover transitions to and from empty, unrelated uses of `rdf:nil`,
backend failures, long chains, malformed links, duplicate and false-valued
members, external edits and sibling graph isolation. Test RDF/XML and
Turtle round trips. Keep [SPARQL 1.2
collection patterns and property paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
separate. Patterns can contain variables and the path
`rdf:rest*/rdf:first` gives no list-order guarantee.
