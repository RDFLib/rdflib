# Upgrading from version 7 to 8

!!! warning "In Development"
    This page is in development and will only be completed with the release of RDFLib v8.

## Python version

RDFLib 8 requires Python 3.11 or later. Python 3.10 reached end of life on
1 October 2026. Users who need Python 3.10 must remain on RDFLib 7.x.

The optional `lxml` dependency now requires version 4.9.1 or later for
Python 3.11 compatibility.

## Graph and dataset canonicalization

RDFLib now uses [RDFC-1.0](https://www.w3.org/TR/rdf-canon/) by default in
`rdflib.compare` and for `canon=True` in N-Triples, Turtle and LongTurtle.
Ordinary serialization still skips canonicalization. `Graph.isomorphic()`
now checks whether a single renaming of blank nodes makes all statements
match. Previously, two graphs of the same size with identical statements
about named resources could compare equal even when their blank nodes had
different properties. The separate `similar()` function remains an approximation.

Blank node labels, statement order and integer graph digests can change.
RDFC labels start at `_:c14n0` and may shift even for unrelated edits.
`graph_diff()` matches whole groups of statements connected by blank nodes.
Adding a separate blank node leaves existing groups in the common result.
Changing a property of a blank node reports its entire group as removed and
the replacement group as added. Each copy of a repeated group matches once.
Labels are local to the three results of a single diff.

### Replacing isomorphic graph wrappers

RDFLib 8 removes `rdflib.compare.IsomorphicGraph` and `to_isomorphic()`.
Remove their imports and use ordinary graphs directly. Graph equality
(`g1 == g2`) still compares graph identifiers.

| RDFLib 7 | RDFLib 8 |
| --- | --- |
| `to_isomorphic(g1) == to_isomorphic(g2)` | `g1.isomorphic(g2)` |
| `graph_diff(to_isomorphic(g1), to_isomorphic(g2))` | `graph_diff(g1, g2)` |
| `to_isomorphic(g).graph_digest(stats)` | `graph_digest(g, stats)` |
| `to_isomorphic(g).internal_hash()` | `graph_digest(g)` |

Code supporting both major versions can use `rdflib.compare.isomorphic(g1, g2)`.
Use `Graph()` for direct construction, parsing and mutation. For an independent
mutable snapshot of a single graph, use `copy = Graph(identifier=g.identifier)`
followed by `copy += g`. If a set, dictionary or dataclass previously relied on
content equality, use `canonical_nquads(g)` as an immutable content key. Take
a new snapshot after changes to the graph.

A `Graph` over a shared store reads its own context. To compare the old
wrapper's union of asserted triples, explicitly project a dataset's quads
into a graph. To retain graph names during comparison or serialization,
use the dataset itself. In particular, ordinary N-Quads serialization of
a plain graph omits its identifier.

### Digests and legacy compatibility

[`graph_digest()`][rdflib.compare.graph_digest] returns the SHA-256 digest of
UTF-8 canonical N-Quads as an unsigned big-endian integer. The default digest
includes dataset graph names. Store the algorithm with persisted digests.

**RGDA1 is deprecated in RDFLib 8 and will be removed in RDFLib 9.**
For migration, pass `algorithm="RGDA1"` to `Graph.isomorphic()`, `isomorphic()`,
`graph_diff()`, `to_canonical_graph()`, `graph_digest()` or a canonical N-Triples,
Turtle or LongTurtle serializer. This emits a `DeprecationWarning`.
RGDA1 operates on triples and has no computational work limit. Canonical
N-Quads supports RDFC-1.0 only.

Verify stored digests against the original RDF before migrating them.
RGDA1 uses RDFLib's term serialization, so changes to literal escaping
or normalization between versions can affect the result even with the
legacy algorithm selected.

```python
from rdflib import BNode, Dataset, Graph, URIRef
from rdflib.compare import (
    canonical_bnode_map, canonical_nquads, graph_digest, to_canonical_dataset,
)

data = Dataset()
node = BNode()
data.add((node, URIRef("urn:p"), URIRef("urn:o")))
data.graph(node).add((node, URIRef("urn:p"), URIRef("urn:o")))
assert canonical_bnode_map(data)[node] == BNode("c14n0")
assert canonical_nquads(data) == data.serialize(format="nquads", canon=True)
assert data.isomorphic(to_canonical_dataset(data))
assert graph_digest(data) == graph_digest(to_canonical_dataset(data))

union = Graph()
union += ((s, p, o) for s, p, o, name in data.quads())
assert len(union) == 1
assert graph_digest(union) == graph_digest(data.default_graph)
legacy = graph_digest(union, algorithm="RGDA1")
```

### Datasets and work limits

Use `Dataset` to preserve named graphs and blank nodes shared across graphs.
`to_canonical_dataset()` returns a new dataset. `to_canonical_graph()` still
returns a read-only graph. If either input to `graph_diff()` is a dataset,
all three results are datasets. As in N-Quads, empty named graphs are
omitted. RGDA1 only supports graphs. Comparison functions treat a legacy
`ConjunctiveGraph` as its union of triples, including when calling
`canonical_nquads()`. Its N-Quads serializer preserves the original contexts.
Use a `Dataset` for consistent graph names across both APIs.

RDFC-1.0 operates on RDF 1.1 terms. RDFLib lowercases language tags in
canonical N-Quads and N-Triples and preserves the lexical forms present in
the store. Turtle and LongTurtle retain the original language tag spelling
and namespace bindings. Use canonical N-Quads for byte comparisons.
To retain source spellings such as `"007"^^xsd:integer`, set
`rdflib.NORMALIZE_LITERALS = False` before parsing, or construct the literal
with `normalize=False`. The parser setting is process-wide.

Highly symmetric data can require factorial work. By default, RDFLib raises
`rdflib.compare.CanonicalizationError` after a budget of 100,000 N-degree
calls and distinct permutations in searches with competing neighbors per
input. Pass `max_work` to comparison,
digest and canonicalization functions or canonical serializers to adjust that
budget. Long chains of indistinguishable blank nodes can also exhaust the
budget because each starting point may require walking the entire chain.
The order in which statements are read can affect how much work the search
requires. Near the limit, one ordering may succeed while another raises
`CanonicalizationError`. Successful runs produce the same canonical output.
Only use `max_work=None` for trusted data. The canonical N-Triples
and N-Quads serializers, `canonical_nquads()` and `canonical_bnode_map()`
accept `hash_algorithm` with `"sha256"` (default), `"sha384"`
or `"sha512"`. All parties must use the same hash algorithm to compare output.

## Dataset.contexts

`Dataset.contexts()` was deprecated in RDFLib 7 and is now removed. Use
[`Dataset.graphs()`][rdflib.graph.Dataset.graphs], which takes the same
optional triple argument and yields the same graphs, including the default
graph.

Accessing `contexts` on a `Dataset` now raises `AttributeError`, rather than
falling back to the inherited `ConjunctiveGraph.contexts()`.
`ConjunctiveGraph.contexts()` is unchanged.

## Dataset length

`len(dataset)` now counts quads: identical triples in different graphs count
separately, including occurrences in the default graph. Empty named graphs
and the contents of quoted N3 formulas do not contribute to the count.
`Graph.__len__()` and `ConjunctiveGraph.__len__()` retain their existing behavior.

Counting delegates to
[`Store.quad_count()`][rdflib.store.Store.quad_count], which stores can override
with an equivalent native operation. The Memory store scans asserted graph
memberships. RDF4JStore uses a single repository-wide size request for RDF4J
and GraphDB. Other stores may enumerate graphs and count each graph separately,
potentially issuing multiple remote requests.

`bool(dataset)` and `if dataset:` perform the same count as `len(dataset)`.
Results are not cached, so repeated checks repeat the work. Avoid assuming
these operations are constant-time, especially in loops over large or remote
datasets. A dataset containing only empty named graphs has length zero and is
false, even though those graph names remain present.

## `Dataset.default_context`

`Dataset.default_context`, deprecated since RDFLib 7.3, is removed. Use
`Dataset.default_graph` instead. Reading or setting `default_context` on a
`Dataset` raises `AttributeError`.

`ConjunctiveGraph.default_context` is unchanged.

## SPARQL multiplication and division

SPARQL `*` and `/` now give the result the promoted type of their operands, as
XPath's `op:numeric-multiply` and `op:numeric-divide` define it and as `+` and
`-` already did:

- An integer times an integer is an `xsd:integer`, and exact for large values.
  It was an `xsd:decimal`, rounded to 28 digits.
- A product or quotient with an `xsd:float` or `xsd:double` operand is a float
  or double, also when that operand comes first, so `toPython()` gives a
  Python `float` where it gave a `Decimal`.
- A float or double divided by zero is `INF`, `-INF` or `NaN` instead of an
  error. Integer and decimal division by zero are still errors.
- An ill-typed operand, such as `"abc"^^xsd:integer`, is an error.

`DATATYPE()`, `sameTerm()`, `DISTINCT` and joins on such computed values change
accordingly.

## Infinite and NaN doubles

A [`Literal`][rdflib.term.Literal] made from an infinite or NaN float, or
parsed as an infinite or NaN `xsd:double` or `xsd:float`, now has the lexical
form `INF`, `-INF` or `NaN`, the canonical XML Schema forms. RDFLib 7 used
Python's spelling, `inf`, `-inf` and `nan`, which is not a valid `xsd:double`
or `xsd:float`. Turtle and N3 output already used the new forms; `str()`,
N-Triples, N-Quads, RDF/XML, TriX, HexT, Patch and SPARQL results change.

- A literal made with `normalize=False` keeps its lexical form. Only `n3()`,
  and so Turtle, N3, TriG and the SPARQL stores, writes a special value spelled
  as Python does, such as `infinity`, `INFINITY` or `NAN`, in its XSD form, as
  it already did for `inf` and `nan`; a numeral is kept, even when it
  overflows. Comparisons that use `n3()`, such as
  [`isomorphic`][rdflib.compare.isomorphic], treat such a literal as equal to
  the canonical one.
- Such a literal no longer equals one made with `normalize=False` from the old
  spelling, such as `Literal("inf", datatype=XSD.double, normalize=False)`.
  Literals in SPARQL queries aren't normalized, so a query that spells the
  value `"inf"^^xsd:double` no longer matches, and `"INF"^^xsd:double` now does.
- A persistent store that indexes literals by their lexical form, such as the
  BerkeleyDB store, keeps the old spelling for data written by RDFLib 7.
  RDFLib 8 reads such data back as `INF` and `NaN`, but can't find or remove
  it by value. To migrate such a store, export its data with RDFLib 8 and load
  it into a new store.

## Numeric and boolean literal serialization

Turtle, N3, TriG and SPARQL TSV preserve the lexical forms of `xsd:integer`,
`xsd:decimal`, `xsd:double` and `xsd:boolean` literals when choosing shorthand.
For example, a boolean with the lexical form `1` is written as
`"1"^^xsd:boolean`. A double with the lexical form `1.5` is written with its
datatype, while `1.5E0` can be written bare.
Applications that compare exact serializer output may see these spelling changes.

## Literals always have a datatype

Every RDF 1.1 literal has a datatype ([RDF 1.1 Concepts and Abstract Syntax,
§3.3](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)), and
[`Literal.datatype`][rdflib.term.Literal.datatype] is no longer `None`:

- A literal with a language tag has the datatype `rdf:langString`.
- A literal without a datatype or a language tag has the datatype
  `xsd:string`: a simple literal is syntactic sugar for an `xsd:string`
  literal.

So `Literal("a")` and `Literal("a", datatype=XSD.string)` are now the same
literal: they are equal, have the same hash, and a graph holds one triple for
`"a"` and `"a"^^xsd:string`. In SPARQL, the triple pattern `?s ?p "a"`,
`sameTerm`, `DISTINCT` and `GROUP BY` treat them as one. RDFLib 7 kept them
apart, so data whose JSON-LD context or store typed a string `xsd:string` did
not match a simple literal in a query or in a SHACL `sh:in` list.

What changes for code:

- Code that tests `literal.datatype is None` to find a string must test
  `literal.datatype == XSD.string`, or `literal.language` for a
  language-tagged one. Code that tests `if literal.datatype:` before
  `elif literal.language:` now always takes the first branch; test the
  language first.
- Code that writes literals, such as a serializer plugin, leaves out an
  implied datatype: `rdf:langString` when the literal has a language tag, and
  `xsd:string`.
- `ill_typed` is `False` for simple and language-tagged literals, as for any
  `xsd:string` literal, where it was `None`.
- A language tag together with a datatype other than `rdf:langString` raises
  `TypeError`; `Literal("a", lang="en", datatype=RDF.langString)` is accepted.
- `Literal(literal, datatype=...)` no longer keeps the language tag of
  `literal`, and `Literal(literal, lang=...)` no longer keeps its datatype, as a
  literal has only the datatype its language tag implies. So the SPARQL cast
  `xsd:string("a"@en)` gives `"a"`.
- A simple or language-tagged literal pickles as before, so pickles and
  persistent stores that index literals by their pickle, such as the BerkeleyDB
  store, find it under the same key. A literal stored with an explicit
  `^^xsd:string` by RDFLib 7 has a different key, so RDFLib 8 can't find or
  remove it by value, and a store that holds both `"a"` and `"a"^^xsd:string`
  holds the same triple twice. To migrate such a store, export its data with
  RDFLib 8 and load it into a new store.

Output is unchanged for simple and language-tagged literals, including their
order. A literal given the datatype `xsd:string` explicitly is now written as a
simple literal, `"a"` rather than `"a"^^xsd:string`, by `n3()`, `repr()` and
the N-Triples, N-Quads, Turtle, N3, TriG, RDF/XML, TriX, JSON-LD and SPARQL
results serializers, as canonical N-Triples requires; no `xsd:` prefix is
declared for it. The SPARQL stores send it the same way, so an endpoint that
still keeps `"a"` and `"a"^^xsd:string` apart no longer matches data it holds
as `"a"^^xsd:string`.

The JSON-LD serializer writes an `xsd:string` literal without `@type`, as RDF
to Object Conversion does ([JSON-LD 1.1 Processing Algorithms and API,
§8.5.2](https://www.w3.org/TR/json-ld11-api/#rdf-to-object-conversion)). So it
no longer uses a context term with `"@type": "xsd:string"` for it, and writes
the property's IRI instead, unless the context has a term for it without a
type. JSON-LD compaction, as in pyld, chooses the same.

In SPARQL, `STRLANG` accepts an `xsd:string` literal. The W3C tests
`strlang03-rdf11`, `distinct-2` and `distinct-9`, which were updated for
RDF 1.1, pass.

## `evalPath`

`rdflib.paths.evalPath` is removed. Use `rdflib.paths.eval_path`, which takes the
same arguments.

## JSON-LD error codes

The JSON-LD error codes in `rdflib.plugins.shared.jsonld.errors`, such as
`INVALID_CONTEXT_ENTRY`, are now subclasses of `JSONLDException` instead of
shared instances of it, so each error raises a new exception. A caught
exception is therefore never the same object as the code: replace
`e is errors.INVALID_CONTEXT_ENTRY` or `e == errors.INVALID_CONTEXT_ENTRY` with
`isinstance(e, errors.INVALID_CONTEXT_ENTRY)`, or catch the code with
`except errors.INVALID_CONTEXT_ENTRY`. The message is the error code, as
before, and the `code` attribute also holds it, so
`str(errors.INVALID_CONTEXT_ENTRY)` becomes `errors.INVALID_CONTEXT_ENTRY.code`.

## Turtle serialization

`format="turtle"`, and its aliases `ttl` and `text/turtle`, now select the
serializer RDFLib 7 called `longturtle`. It writes `PREFIX` rather than
`@prefix`, and prefers new lines to compactness, so that changes to a file
show as small diffs. `longturtle` remains a name for it. The RDFLib 7 layout is
available as `origturtle`. TriG output uses the new layout; N3 output keeps the
previous one.

[`TurtleSerializer`][rdflib.plugins.serializers.turtle.TurtleSerializer] is now
that serializer, and the RDFLib 7 `TurtleSerializer` is
[`OrigTurtleSerializer`][rdflib.plugins.serializers.origturtle.OrigTurtleSerializer].
The module `rdflib.plugins.serializers.longturtle` is removed. A subclass that
relies on the RDFLib 7 layout or its methods should extend
`OrigTurtleSerializer`.

The methods and attributes of `OrigTurtleSerializer`, `N3Serializer`,
`TrigSerializer` and their base `RecursiveSerializer` now have snake_case
names. A subclass that overrides a method or attribute under its old name is
no longer used, and nothing reports it, so rename such overrides:

| RDFLib 7 | RDFLib 8 |
| --- | --- |
| `addNamespace` | `add_namespace` |
| `buildPredicateHash` | `build_predicate_hash` |
| `checkSubject` | `check_subject` |
| `doList` | `do_list` |
| `endDocument` | `end_document` |
| `indentString` | `indent_string` |
| `isDone` | `is_done` |
| `isValidList` | `is_valid_list` |
| `maxDepth` | `max_depth` |
| `objectList` | `object_list` |
| `orderSubjects` | `order_subjects` |
| `predicateList` | `predicate_list` |
| `predicateOrder` | `predicate_order` |
| `preprocessTriple` | `preprocess_triple` |
| `sortProperties` | `sort_properties` |
| `startDocument` | `start_document` |
| `subjectDone` | `subject_done` |
| `topClasses` | `top_classes` |

`getQName` keeps its name. It was already deprecated in RDFLib 7 and still
warns; use `get_pname` instead.

## SPARQL solutions that bind no variable

Iterating a SELECT [`Result`][rdflib.query.Result] now yields a row for a
solution that binds no variable, as `len()`, `bool()`, `bindings` and the
JSON and XML serializers already counted it. Such a row holds `None` for
every variable. RDFLib 7 iterated no row for it. Queries that give such a
solution include:

- the empty group pattern, so `SELECT ?x WHERE {}` gives `(None,)`;
- an aggregate without `GROUP BY` over no matches, such as
  `SELECT (MAX(?o) AS ?m) WHERE { ?s <urn:p> ?o }` on a graph without
  `<urn:p>`;
- a pattern that is only an `OPTIONAL`, such as
  `SELECT ?o WHERE { OPTIONAL { <urn:s> <urn:p> ?o } }`, when it does not
  match;
- a projected expression that raises an error, when no other variable is
  bound.

A query with no solutions still yields no rows. Examples include
`SELECT * WHERE { FILTER(false) }` and a query with an explicit
`GROUP BY ?s` over no matches.

To retain the previous iteration behaviour, skip rows where every value
is `None`.

## Query result comparisons

Comparing two `rdflib.query.Result` objects with `==` or `!=` now propagates
errors raised during comparison. For example, if reading lazy `SELECT` bindings
raises `ValueError`, `left == right` now raises that error. In RDFLib 7 it
returned `False`. If your application needs to recover from an evaluation
failure, catch the expected exception around the comparison.

When the other operand is outside the `Result` class hierarchy,
`Result.__eq__` now returns `NotImplemented`. Python can then try the other
operand's equality method. Comparisons such as `result == None` still return
`False`.
