# RDFLib 8 review against RDF 1.2 and SPARQL 1.2

7 December 2026 · Design review of the [eleven v8 proposals](../docs/decisions.md)
at `4427a87e`. The observations below come from in-memory probes or source
inspection of that checkout. The proposals have yet to be implemented.
The dated W3C drafts may change before release.

**Recommendation.** Keep the proposed term names and the separation between
Graph, Dataset and Store. Resolve version selection before publishing new
plugin names. Write one additional decision record about SPARQL results.
The remaining questions fit existing records or conformance tests.

## 1. Resolve the version contract before publishing format names

The [implementation tracker](https://github.com/RDFLib/rdflib/issues/3524)
reserves existing format names for RDF 1.1 and proposes `turtle12`, `trig12`,
`nt12` and `nquads12`. The [version proposal](../docs/decisions/20261207-version-support.md)
selects a profile per operation and accepts supported input by default.
Those policies give different answers to what `parse(format="turtle")` accepts.

Prefer one documented spelling such as `format="turtle", rdf_version="1.2"`.
The [plugin registry](../docs/decisions/20261207-plugin-architecture.md)
can still dispatch to separate implementations. If versioned names ship,
map them to explicit profiles and reject conflicting arguments. Publish
the default read and write behaviour for each syntax, including `1.2-basic`.
A caller's profile limits available features. Each syntax still determines
what constitutes a valid document.

For example, [Turtle §2.4](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/)
treats version announcements as hints. [RDF/XML §§2.19 and 3](https://www.w3.org/TR/2026/WD-rdf12-xml-20261025/)
requires an appropriate in-scope version for 1.2 features. A reduced
version of RDF/XML Example 22 with `rdf:version="1.2"` and
`rdf:parseType="Triple"` yielded an **XML literal** through the
[current fallback](../rdflib/plugins/parsers/rdfxml.py#L464-L486).
Require the correct triple term or an explicit unsupported-feature error
before delivering that statement. Test missing and locally overridden
versions separately. Rejecting nonconforming input is a proposed RDFLib
policy where the draft leaves recovery open.

## 2. Give SPARQL results a public contract

The [processor](../docs/decisions/20261207-sparql-processor.md) already
preserves empty solutions in principle. The [persistence proposal](../docs/decisions/20261207-term-persistence.md)
already gives result documents separate blank node scopes. A results ADR
would specify how callers, local execution, Store plugins and remote
decoders observe those guarantees.

| Probe on the current implementation | Observed | Proposed contract |
| --- | --- | --- |
| `SELECT ?x WHERE {}` | Length 1, bindings `[{}]`, iteration `[]` | One row with an unbound cell. |
| `SELECT * WHERE {}` | Length 1, iteration `[]` | One row with zero columns. |
| Parse the same SPARQL JSON twice with blank node label `r` | The two nodes compare equal. | Share identity within a response and allocate it afresh for each independent response. |

The [row type and iterator](../rdflib/query.py#L106-L151) and
[empty-binding checks](../rdflib/query.py#L356-L380) illustrate why this
affects the API. Model a **solution mapping** as
`Mapping[Variable, RDFTerm]`. Omit unbound variables. A projected row has
the requested columns, each typed `RDFTerm | None`. Preserve duplicate
solutions and distinguish `[{}]` from `[]` throughout iteration and encoding.
Specify what length, repeated iteration and closing a lazy result do.
Keep ASK booleans and CONSTRUCT/DESCRIBE graphs distinct from SELECT rows.

Use the same recursive decoding rules in the [JSON reader](../rdflib/plugins/sparql/results/jsonresults.py#L118-L149)
and [SERVICE](../rdflib/plugins/sparql/evaluate.py#L497-L523). Test a
blank node shared across rows and inside a nested triple term alongside a
directional literal. Preserve the JSON fields `xml:lang` and `its:dir`
and the wire labels `uri` and `bnode`. Compare the decoded values across
JSON, XML and TSV. Keep CSV explicitly lossy.
See [Query §§2 and 18](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
and [JSON Results §3.2](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/).

## 3. Distinguish a triple term, a reifier and an assertion

Add **reifier**, **reifying triple** and **triple annotation** to the
[glossary](../GLOSSARY.md). In [RDF Schema §5](https://www.w3.org/TR/2026/WD-rdf12-schema-20261123/),
a reifier is a resource related to a proposition through `rdf:reifies`.
The relationship is many-to-many. Use ordinary graph operations such as
`g.subjects(RDF.reifies, term)` and `g.objects(reifier, RDF.reifies)`.
A singular `term.reifier` or `term.asserted` would lose information.
Preserve legacy `rdf:Statement` descriptions as separate data.

Use these [Turtle §§2.10–2.11](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/)
examples as shared reader, writer and graph tests, with the default prefix bound.

| Input | Asserted triples | Is `:s :p :o` asserted? |
| --- | ---: | --- |
| `:r :describes <<( :s :p :o )>> .` | 1 | No |
| `<< :s :p :o ~ :r >> :source :doc .` | 2 | No |
| `:s :p :o ~ :r {\| :source :doc \|} .` | 3 | Yes |

Round-trip the second case in [TriG](https://www.w3.org/TR/2026/WD-rdf12-trig-20261126/)
with the base triple asserted only in a sibling graph. An [RDF writer](../docs/decisions/20261207-rdf-io.md)
that checks the dataset union could silently assert a claim in the wrong graph.

Keep [Graph.all_nodes()](../rdflib/graph.py#L1879-L1882) limited to the
subjects and objects of asserted triples. In the first example those are
`:r` and the triple term. A blank node nested inside the term still makes
the graph non-ground. Share recursive traversal across skolemization,
blank node remapping and isomorphism. This distinction follows
[Concepts §§3.1–3.2](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).

## 4. Use the standard vocabulary where it clarifies the Python API

The [term proposal](../docs/decisions/20261207-rdf-term-model.md) already
names all four kinds in [RDF Concepts §3](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).
Keep `IRI`, `BlankNode`, `Literal` and `TripleTerm`. Keep `Variable` in
query patterns and `GraphName` for the IRI or blank node naming a graph.
The default graph has no name. A blanket rename of `Graph.identifier` to
`Graph.name` would obscure the [default graph marker](../docs/decisions/20261206-dataset-interface.md).

- Consider a read-only `Literal.lexical_form` alongside `str(literal)`
  and `toPython()`. For `"01"^^xsd:integer` the first two expose `"01"`
  and the last returns `1`. Use **language tag** and **base direction**
  in documentation. Keep `lang=` and `direction=` for now.
- Use **prefixed name** when describing Turtle and SPARQL. A mechanical
  rename of [qname() or curie()](../rdflib/namespace/__init__.py#L534-L559)
  would be misleading. With an empty prefix, one returns `item` and the
  other `:item`. Test grammar and namespace side effects before exposing
  a syntax-specific formatter. See [Turtle §2](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/).
- Coordinate vocabulary exports with [PR #3525](https://github.com/RDFLib/rdflib/pull/3525)
  and [PR #3526](https://github.com/RDFLib/rdflib/pull/3526). The checkout's
  strict namespaces raised `AttributeError` for `RDF.reifies`,
  `RDFS.Proposition` and `RDF.dirLangString`. These additions are already
  proposed upstream. Keep SPARQL's `BNODE()` spelling.

### Decide where RDF structure is validated

I could add a relative IRI to a graph and serialize
`<relative> <urn:p> "ok" .` as N-Triples. Decide whether to reject it in
`IRI()` or at the point where a value enters standard RDF. Prefer resolving
references with a base in the syntax reader and constructing a resolved
IRI. Apply the same checks in bulk writes and result decoders. Preserve
code-point identity.

Validate Unicode scalar values, well-formed language tags and legal
datatype/tag/direction combinations. For example, `rdf:dirLangString`
requires both tag and direction. Preserve a structurally valid but
ill-typed literal such as `"bad"^^xsd:integer`. Distinguish an unknown
datatype from a known datatype with an invalid lexical form.
See [Concepts §§2–3](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
and the [current constructors](../rdflib/term.py).

Keep Python equality and hashing tied to RDF term identity. Under the
proposed lexical policy, `"01"^^xsd:integer` and `"1"^^xsd:integer` are
different terms but compare equal numerically in SPARQL. The draft's
`sameValue` defines part of the `=` operator and can propagate errors
through nested terms. It cannot be called directly in a query. Document
which datatypes the processor recognizes and how extension converters
affect comparison. See [Query §§17.3–17.4](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/).

## 5. Test the boundary between query, update and protocol

**A graph binding can be readable yet ineligible as a write target.**
[Query §18.6.2](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
iterates IRI and blank node names for `GRAPH ?g`. In the dated
[Update §4.2.3](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/)
draft, a graph template contributes a named graph only when the target
resolves to an IRI.

```sparql
INSERT { GRAPH ?g { ?s <urn:q> ?o } }
WHERE  { GRAPH ?g { ?s <urn:p> ?o } }
```

For a blank-node-named graph containing the matching triple, the
[current Memory-backed evaluator](../rdflib/plugins/sparql/update.py#L205-L226)
inserted the new triple there. Under the cited 1.2 drafts, omit that
template block, retain valid siblings and never redirect to the default
graph. Keep Python's broader `GraphName` type. Recheck this asymmetry
before freezing the profile and test native Store execution too.

**Graph selection has several sources.** A local union preference yields
to explicit query clauses. An explicit HTTP protocol dataset overrides
conflicting `FROM` clauses. Combining protocol `using-*` parameters with
any operation containing `WITH`, `USING` or `USING NAMED` requires a 4xx
response. Preserve the source of the selection through the
[Store request](../docs/decisions/20261206-store-interface.md) and
[HTTP connector](../rdflib/plugins/stores/sparqlconnector.py#L84-L168).
Test repeated graph parameters and retain response media type parameters.
See [Protocol §§2.2.4 and 2.3.3](https://www.w3.org/TR/2026/WD-sparql12-protocol-20261120/).

## 6. Extend the processor's release tests

The [Query draft's change list](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
also affects operations that contain no 1.2 terms. Run these cases against
both the local evaluator and delegated implementations claiming that profile.

- **Preparation.** Keep variable-bearing nested patterns distinct from
  `TripleTerm` values. Translate blank node labels in WHERE into fresh
  hidden variables excluded from `SELECT *`. Allocate INSERT template blank
  nodes per solution. Expand reifier shorthand before checking DELETE for
  forbidden blank nodes. See [Update example 8](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/).
- **Grammar.** Test escaped delimiters, surrogate rejection, duplicate
  variables in VALUES and star projection under implicit grouping. The
  [current parser](../rdflib/plugins/sparql/parser.py#L1533-L1571) expands
  escapes before parsing. The query `SELECT * WHERE { VALUES (?x ?x) { (1 2) } }`
  returned `2` for `?x` here. The 1.2 grammar rejects it.
- **Evaluation.** Test correlated EXISTS, ordering across term kinds,
  error propagation and the XML Schema 1.1 year-zero boundary. Exercise
  `TRIPLE`, `isTRIPLE`, `SUBJECT`, `PREDICATE`, `OBJECT`, `LANGDIR`,
  `hasLANG`, `hasLANGDIR` and `STRLANGDIR`. Track these capabilities
  separately from parsing and serializing RDF 1.2.
