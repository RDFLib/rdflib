# The Collection interface in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 8 December 2026. Edit shared lists in place. Clearing a
    mutable head leaves one `rdf:rest rdf:nil` link so it can be refilled.

## Scope

Alice and Bob share a reading list. They both refer to the same first
cell in the same graph. When Alice adds a book, Bob should see it too.
Two separately constructed lists can have identical contents without
sharing any cells.

Sharing can also start partway through a list. Two different heads can
point to the same final cell. That cell can also carry a label or notes.
The [current deletion code](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/collection.py#L189-L213)
can remove every statement about that cell, including annotations.

[RDF Schema 1.2 §4](https://www.w3.org/TR/2026/WD-rdf12-schema-20261123/)
allows branching and partial descriptions. RDFLib needs a narrower
contract to offer a Python sequence. Callers can inspect any other
shape with ordinary [Graph](graph.md) operations.

## Specification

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
strings. Return the original [RDF terms](rdf-terms.md),
including nested list heads, directional literals and triple terms.
Membership uses RDF term equality. Reading a triple term never asserts it.

Use one iterative traversal for the sequence and `Graph.items(head)`.
Use the [SHACL list convention](https://www.w3.org/TR/shacl/#dfn-shacl-list)
for populated chains, with the following RDFLib convention for an empty
collection at the supplied head.

- Each nonterminal cell has exactly one distinct `rdf:first` and one
  distinct `rdf:rest`. The next cell is an IRI or blank node. Allow
  unrelated properties, shared tails and cells without `rdf:type`.
- At the supplied head, either `rdf:nil` or a non-nil IRI or blank node
  having no `rdf:first` and exactly one `rdf:rest rdf:nil` yields zero
  members. Recognize the latter from the asserted triples, including in
  parsed data. Unrelated metadata has no effect. This exception applies
  at the start of traversal.
- Reject outgoing first or rest links on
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
transaction. The [Store](store.md) determines those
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

Support `append`, `extend`, `+=`, item assignment, deletion and `clear()` through
the same view. Follow Python list bounds and negative indexing.
Validate the chain, all inputs and the proposed edit before writing.
For an explicit non-nil head with neither structural predicate, permit
`append(item)` to initialize the first cell after validating the item and
terminator. An invalid index, malformed list or failed input iterator leaves the
graph unchanged. Skip writes for unchanged values. Backend failures
have the same transaction limits as construction. When an edit uses
[`Graph.set()`](graph.md#replace-values-atomically)
to change one link, its atomicity covers only that replacement.
Check required Store capabilities before starting the edit.

- Appending links the last cell to fresh cells. Both reading properties
  still point to the original head. Lists sharing the last cell also
  see the addition.
- Assignment replaces the selected cell's `rdf:first`. Every list
  containing that cell sees the replacement.
- Deleting a later item sets its predecessor's `rdf:rest` to the removed
  cell's successor and removes the cell's `rdf:first` and `rdf:rest`.
- Deleting the first item of a list with two or more members copies the
  successor's first and rest values into the head, then removes those
  two triples from the successor. The head keeps its identity.

Apply these edits without checking for other references to a cell.
Preserve unrelated triples, including labels on discarded cells.
For example, Alice's and Bob's lists have different heads, each pointing
through `rdf:rest` to the same last cell. Deleting the last item through
Alice's view sets her head's rest link to `rdf:nil` and removes the shared
cell's first and rest triples. Bob's head still points to that cell.
Traversing Bob's list raises `MalformedCollectionError` upon reaching it.

For independent edits, use `Collection.create(g, list(books))` before
mutation and point the desired reference at the new head. This copies the
list structure and retains the original member terms.

### Clear and refill the same head

For a populated non-nil head, `clear()` removes its `rdf:first` and sets
its sole `rdf:rest` to `rdf:nil`. Deleting the only member produces the
same triples. Clearing removes the first and rest triples of every
discarded tail cell, including shared cells. Clearing an already empty collection is
idempotent, including a view on `rdf:nil`.

For example, after clearing Alice and Bob's shared reading list, the
following triples remain. Both views have length zero.

```turtle
@prefix : <https://example.org/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

:alice :reading _:head .
:bob   :reading _:head .
_:head rdfs:label "Our books" .
_:head rdf:rest rdf:nil .
```

Calling `alice_books.append(ex.third)` then adds exactly
`_:head rdf:first :third .` Both readers now see one book. Opening a
view on `rdf:nil` itself and appending still raises `ValueError` before
writing, since that node terminates all conventional RDF lists.

This is a Python Collection convention. RDF Schema describes a head
with only a rest link to nil as a one-item list whose first item is
unspecified. A SHACL list requires a first value at a non-nil head.
A serializer must preserve the asserted head and rest triple on a
graph round trip. Substituting Turtle `()` would change the object of
both reading-list triples to `rdf:nil`. [RDF Schema §4.4](https://www.w3.org/TR/rdf12-schema/#ch_nil)
and [Turtle collections](https://www.w3.org/TR/rdf12-turtle/#collection).

### Give a book to a reader whose list is `rdf:nil`

Suppose the graph contains `:alice :readingList () .`. A view opened on
`rdf:nil` knows only its graph and head. The caller knows which reading
list to update. Use the existing graph operations to replace that exact
triple and keep the new Collection for subsequent appends.

```python
old = (ex.alice, ex.readingList, RDF.nil)
if old not in g:
    raise ValueError("Expected an empty reading list for Alice")

books = Collection.create(g, [ex.theHobbit])
g.add((ex.alice, ex.readingList, books.head))
g.remove(old)
```

Adding the new link first keeps Alice's original triple in place until
the new list exists and is linked. Removing the exact triple preserves
any other reading lists Alice has and any other reader's empty list.
`Graph.set` would replace every value of Alice's `readingList` property.
All-or-nothing replacement under failure or concurrent edits depends
on the store's transaction and isolation guarantees.

## Design notes and migration

Keep a Collection bound to its head. A constructor reference, a
property-based factory or a dedicated Graph append method would add
another contract for choosing a triple and handling stale references.
The InfixOWL list proxy already has the subject and predicate needed to
apply the example when editing a parsed empty list such as `owl:oneOf ()`.
A user reported this first-append case in [RDFLib issue #2449](https://github.com/RDFLib/rdflib/issues/2449).
The [LD Patch processor](https://github.com/pchampin/ld-patch-py/blob/master/ldpatch/processor.py#L276-L353)
also rewrites the incoming triple as part of a more general list slice
operation. Point callers from the `rdf:nil` append error to the example
above so they can identify the triple to update.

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
or relies on deletion removing cell metadata. Today's `clear()`
removes both structural predicates. Code inspecting raw triples will see
the retained rest link in v8. Refilling the selected head continues to work.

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
edit. For deletion and clearing with a shared tail, verify that its first
and rest triples are gone, its label and the other predecessor's link
remain, and traversal from that predecessor reports the malformed cell.
Compare the exact triples after clearing a labelled shared head,
clearing it again, deleting its sole member and refilling it. Read the
rest-only head both after a local edit and after a Turtle round trip.
Exercise the empty reading list example with a second value for Alice's
property and an empty list for Bob. Check that both triples survive and
that a missing original triple fails before allocating any cells.
Verify literal zero and false remain members. Cover unrelated uses of `rdf:nil`,
backend failures, long chains, malformed links, duplicate and false-valued
members, external edits and sibling graph isolation. Test RDF/XML and
Turtle round trips. Keep [SPARQL 1.2
collection patterns and property paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
separate. Patterns can contain variables and the path
`rdf:rest*/rdf:first` gives no list-order guarantee.

## Related architecture decisions

- [Separate Graph and Dataset](../../decisions/20261217-graph-and-dataset.md)
