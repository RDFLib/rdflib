# Upgrading from version 7 to 8

!!! warning "In Development"
    This page is in development and will only be completed with the release of RDFLib v8.

## Python version

RDFLib 8 requires Python 3.11 or later. Python 3.10 reached end of life on
1 October 2026. Users who need Python 3.10 must remain on RDFLib 7.x.

The optional `lxml` dependency now requires version 4.9.1 or later for
Python 3.11 compatibility.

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

## JSON-LD prefixes

The JSON-LD parser and serializer use a term as the prefix of a compact IRI
only if JSON-LD 1.1 makes it a prefix ([JSON-LD 1.1 Processing Algorithms and
API, §4.2.2](https://www.w3.org/TR/json-ld11-api/#create-term-definition),
steps 14.2.5 and 25): a simple term definition whose IRI ends with a
gen-delim character such as `/` or `#` or is a blank node identifier, or an
expanded term definition with `"@prefix": true`. RDFLib 7 used any term whose
IRI ends with a gen-delim, and inside a context any term at all.

- With `{"ex": {"@id": "http://example.org/"}}` in a context, `ex:foo` is now
  the absolute IRI `ex:foo`, as for other JSON-LD processors, not
  `http://example.org/foo`, and the serializer writes full IRIs rather than
  `ex:` compact IRIs. Add `"@prefix": true` to such a term definition, or
  write it as a string, to keep it a prefix.
- With `{"ex": "http://example.org/ex"}`, RDFLib 7 already read the key
  `ex:foo` as an absolute IRI and the serializer already wrote full IRIs.
  Only a value in the context, such as `"t": "ex:foo"`, changes: `t` now
  means `ex:foo`, not `http://example.org/exfoo`.
- With `version=1.0`, the parser expands a compact IRI with any term, as
  JSON-LD 1.0 does.

## Invalid JSON-LD term definitions

The JSON-LD parser and serializer, and `Context`, raise `JSONLDException`
for these term definitions in a context, which JSON-LD 1.1 does not allow
([JSON-LD 1.1 Processing Algorithms and API,
§4.2.2](https://www.w3.org/TR/json-ld11-api/#create-term-definition)).
RDFLib 7 accepted them.

- "invalid type mapping" (step 12): an `@type` that is not a string, or is not
  `@id`, `@json`, `@none` or `@vocab` and does not expand to an IRI. Examples
  are `"@type": "x"` without `@vocab`, a blank node identifier such as
  `"_:b"`, and another keyword such as `"@type"`. RDFLib 7 read the values of
  such a term as strings or with a broken datatype. `"@type": null` is still
  accepted.
- "invalid term definition" (step 25.1): `@prefix` on a term whose name
  contains `:` or `/`, such as `"ex:a"`. RDFLib 7 used such a term as a
  prefix. Also `"@prefix": true` on a term whose IRI is a keyword, such as
  `"@id": "@type"` (step 25.3).
- "invalid @prefix value" (step 25.2): an `@prefix` that is not `true` or
  `false`, such as `"true"`. RDFLib 7 ignored the value.
- "invalid container mapping" (step 19): an `@container` that is not one of
  the keywords or combinations step 19.1 lists, such as `["@list", "@set"]`,
  `["@id", "@type"]` or `["@id", "@id"]`. With `version=1.0`, only `@index`,
  `@language`, `@list` and `@set` are allowed, and not as an array (step
  19.2). RDFLib 7 read the values of a term with `["@list", "@set"]` as a
  list. `"@container": null` and, in JSON-LD 1.1, `"@container": []` are
  still accepted as no container.
- "invalid reverse property" (step 13.5): an `@reverse` term whose
  `@container` is not `@set` or `@index`, such as `@list`. RDFLib 7 made the
  list node the subject of the reverse property.
- "invalid type mapping" (step 19.4.2): an `@type` other than `@id` or
  `@vocab` on a term whose `@container` includes `@type`. `"@type": null` is
  still accepted.

A term whose name starts with `@` but does not have the form of a keyword
(`@` and letters only), such as `@foo1` or `@foo-bar`, is now a term like any
other, so these checks apply to it. RDFLib 7 ignored such a term.

To load such a context, fix the term definition: give `@type` as an IRI or a
compact IRI, or as `@id` or `@vocab` on a term with an `@type` container;
give `@prefix` as `true` or `false`, or remove it from the term; and give the
term a container that step 19.1 allows, or on an `@reverse` term `@set`,
`@index` or none.

`Context.to_dict()` now writes a single container as a string, such as
`"@container": "@list"`, where RDFLib 7 wrote `["@list"]`. It does so in
JSON-LD 1.1 too, so that a context RDFLib writes can also be read with
`version=1.0`, where step 19.2 allows no array. Code that reads the output of
`to_dict()` should accept both forms, as JSON-LD does.
