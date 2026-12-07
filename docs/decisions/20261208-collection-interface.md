# The Collection interface in RDFLib 8

!!! note "Status"
    Proposed on 8 December 2026. Support mutation. The spelling of the
    editing interface and how edits handle shared lists remain open.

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

Support list edits through the property that refers to the list.
For example, Alice and Bob may point to the same two books. Appending
a third book to Alice's reading list should update her property while
Bob still sees two books. The caller supplies the property once.
RDFLib handles the change of head when the list becomes empty or shared.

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

### Mutate the list on a selected property

Propose `Collection.for_property(graph, subject, predicate)` for an
editable view. It remembers the subject and predicate, so each operation
can follow their current list head. The first example above attached
the same list to Alice and Bob.

```python
alice = Collection.for_property(g, ex.alice, ex.reading)
bob = Collection.for_property(g, ex.bob, ex.reading)
assert alice.head == bob.head

alice.append(ex.third)
assert tuple(alice) == (ex.first, ex.second, ex.third)
assert tuple(bob) == (ex.first, ex.second)

alice.clear()
assert alice.head == RDF.nil
alice.append(ex.fourth)
assert tuple(alice) == (ex.fourth,)
assert tuple(bob) == (ex.first, ex.second)
```

Require one existing value of the property. Raise `KeyError` on absence
and `UniquenessError` on multiple values. Initialize an empty property
explicitly with `g.add((subject, predicate, RDF.nil))`. Opening a view
never creates a triple. Check the binding on opening and on each new
operation. Capture one head per traversal. A view opened directly on
the original head continues to read that chain.

Support `append`, `extend`, `+=`, item assignment, deletion and `clear`
on the editable view. Follow Python list bounds and negative indexing.
Validate the chain, all inputs and the proposed edit before writing.
An invalid index, malformed list or failed input iterator leaves the
graph unchanged. Clearing keeps the property and points it to `rdf:nil`.
Removing the property is a separate graph operation.

### What changes in the graph

For Alice's append, the proposed implementation builds a new three-cell
chain, then changes only the triple that points from Alice to her list.
The original two-cell chain stays in place for Bob. The caller performs
one ordinary list operation. No application code needs to copy cells or
remove and reinsert triples.

Use fresh cells for a changed sequence, even if the original chain looks
unshared. Skip writes for an unchanged sequence. Never modify `rdf:nil`,
delete old cells or copy their annotations onto newly created cells.
This preserves references and metadata at the cost of linear writes and
potentially unreachable triples. Prefer `extend` to repeated appends.
Use explicit graph edits when shared cell identity is itself significant.

Publish the new reference only after the replacement chain is complete.
Check that the selected property still points to the expected head when
publishing. Require an atomic conditional switch or an isolated transaction
for that step. Decline before writing if neither is available. Without a
transaction covering construction, a backend failure or concurrent edit
may leave unreferenced cells. Never publish an incomplete list or retry
an uncertain write automatically.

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
Reject conflicting spellings. A view opened with only a head, including
one returned by `create`, cannot know which reference to update. Reject
mutations there before writing and point callers to `for_property`.
This changes v7 code that edits by head, appends during construction
or uses an undescribed node as an empty list. Review that migration with
downstream maintainers. The choice between retaining a separate shared
edit operation and requiring direct graph writes is open.

Migrate [SHACL construction](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/shacl.py#L133-L176)
and the [InfixOWL list proxy](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/extras/infixowl.py#L1474-L1548).
Exercise pySHACL's list cloning, named heads, stricter `Graph.items` errors
and the [empty collection case](https://github.com/RDFLib/rdflib/issues/2449).
A serializer must independently check whether shorthand loses cell
identity, metadata or sharing. See [issue #3736](https://github.com/RDFLib/rdflib/issues/3736).

## Acceptance checks

Compare exact triples before and after reading, empty creation, invalid
inputs, failure mid-iteration, replacing one of two references and editing
one list with a shared annotated tail. Exercise clearing and appending
from nil, a missing or ambiguous property, a concurrent rebind, backend
failure before publication and a no-op edit. Exercise long chains, malformed
links, duplicate and false-valued members, external edits and sibling
graph isolation. Test RDF/XML and Turtle round trips. Keep [SPARQL 1.2
collection patterns and property paths](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
separate. Patterns can contain variables and the path
`rdf:rest*/rdf:first` gives no list-order guarantee.
