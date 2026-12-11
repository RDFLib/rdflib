# RDF and SPARQL version support in RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026. The 1.2 references below are dated
    drafts. Recheck them before release.

## Context

A catalogue has used this query for years.

```sparql
SELECT ?label WHERE { ?item <urn:label> ?label }
```

A publisher adds a directional label. A SPARQL 1.2 processor can run the
same query and return a value such as `"مرحبا"@ar--rtl`. The query text
still fits SPARQL 1.1 syntax. A result writer that drops the direction
changes the RDF term. The [Protocol draft §2.1](https://www.w3.org/TR/2026/WD-sparql12-protocol-20261120/)
allows the response version to differ from the request version.

The [RDF Concepts draft §2.1](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
and [SPARQL Query draft §4.4.1](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/)
use the same labels for different decisions.

| Label | RDF data | SPARQL operation |
|---|---|---|
| `1.1` | RDF 1.1 | SPARQL 1.1 query or update |
| `1.2-basic` | RDF 1.2 without triple terms, including support for direction | SPARQL 1.2 excluding triple terms and nested triple patterns |
| `1.2` | RDF 1.2 | SPARQL 1.2 query or update |

A document or operation may carry a version announcement. A directive
announcing 1.1 can itself prevent a legacy 1.1 parser from reading the
document. Avoid adding one to ordinary 1.1 output.

## Proposed decision

Use one [RDF term model](20261207-rdf-term-model.md) capable of
representing 1.2 data. Keep [Graph](20261207-graph-interface.md) and
[Dataset](20261206-dataset-interface.md) independent of any single
interchange version. Choose compatibility per operation.

| Operation | Behaviour without a caller constraint | Explicit constraint |
|---|---|---|
| Read RDF | Accept supported input subject to the syntax’s announcement rules. | Validate the requested RDF profile and reject incompatible input. |
| Write RDF | Use 1.1-readable output when the format and data permit it. Use supported 1.2 output when a term requires it. | Report an incompatibility if a term cannot be expressed in the requested format and profile. |
| Prepare or execute SPARQL | Use 1.1 syntax by default during draft development. Unversioned local graph patterns can match IRI and blank-node graph names. Honour supported announcements. | Capture the requested language and semantics at preparation. Reject unsupported features or conflicting caller requirements. |
| Read or write results | Preserve the actual bindings, including nested terms and direction. | Reject output that cannot represent those bindings within the target profile. |

Use `rdf_version` for RDF parsing and serialization and `sparql_version`
for preparing and executing SPARQL queries and updates. Callers can select
`"1.1"`, `"1.2-basic"` or `"1.2"` where the operation supports that profile.
Keep the format name stable across profiles.

```python
from rdflib import Graph

g = Graph()
g.parse(data='<urn:s> <urn:p> "hello" .', format="turtle")
g.serialize(format="turtle", rdf_version="1.2-basic")
g.query("ASK { ?s ?p ?o }", sparql_version="1.1")
```

An RDF compatibility target must coexist with format-specific options.
For example, the [JSON-LD parser](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/jsonld.py#L132-L163)
already uses `version` to select JSON-LD processing rules.

### Unversioned operations and deliberate loss

During draft development, an operation with no version selection uses
SPARQL 1.1 syntax. Select a supported 1.2 profile explicitly to use its
new syntax. An ordinary pattern can still bind a complete RDF 1.2 term.

For example, place a matching triple in each of two named graphs, one
named by an IRI and one by a blank node. This unversioned local query
returns both names.

```sparql
SELECT ?g WHERE { GRAPH ?g { ?s ?p ?o } }
```

RDFLib 7.1.4, 7.4.0 and 7.6.0 each returned both names with the Memory
store. Preserve that behaviour in v8. It also matches the graph-name
domain in the [SPARQL 1.2 Query draft](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/#rdfDataset).

A caller selects strict 1.1 semantics with `sparql_version="1.1"`.
In that mode only IRIs can bind `?g` as a graph name. This constrains
the query's active dataset. The Python Dataset can still enumerate both
names. If the active dataset or executor cannot guarantee the requested
semantics, raise an error. For an update, check before the first mutation.
Capture the selected syntax and semantics when preparing an operation.
Reject a conflicting version requested at execution.
[SPARQL 1.1 query dataset](https://www.w3.org/TR/sparql11-query/#rdfDataset).

Distinguish faithful result transport from presentation. An explicit
[CSV export](https://www.w3.org/TR/sparql12-results-csv-tsv/) requests
a lossy table. Never choose CSV for a faithful result exchange or a
fallback requiring RDF identity. Keep the [RDF writer](20261207-rdf-io.md)
choice independent of result transport.

### Announcements and capability checks

Use one public format name with a separate profile, for example
`format="turtle", rdf_version="1.2"`. The [implementation tracker](https://github.com/RDFLib/rdflib/issues/3524)
proposes separate versioned plugins. Allow the registry to dispatch to
different implementations. If versioned names such as `turtle12` ship,
treat them as explicit profile selections and reject contradictory
arguments. Publish the accepted input and default output for each format.

Follow each format's rules for inline and transport announcements. The
[Turtle draft §2.4](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/)
treats announcements as hints and allows directives to change during a
document. An explicit caller constraint is stricter. Identify the format,
requested profile and unsupported feature in diagnostics.

[RDF/XML §§2.19 and 3](https://www.w3.org/TR/2026/WD-rdf12-xml-20261210/)
requires an appropriate in-scope version for 1.2 features. Reject missing
or incompatible announcements for these features. Test local overrides.
For `rdf:parseType="Triple"`, deliver a triple term or report the error
before that statement reaches the sink. The legacy XML literal fallback
would silently change the data.

Send consistent SPARQL announcements. Recheck conflicting-input behaviour
before release. The Query draft consults the media type in the absence of
a directive, while the Protocol draft gives a conflicting request parameter
precedence. Test protocol handling separately from parsing a local string.

The [processor](20261207-sparql-processor.md) checks the requested
operation against available [Store](20261206-store-interface.md)
capabilities. Storing a triple term, matching its components in SPARQL
and encoding it in a response are separate capabilities. For each release,
publish tested support by operation and format against dated drafts.
Claim a complete profile only once the applicable paths pass conformance
tests.

## Alternatives and consequences

A process-wide switch couples unrelated applications. A version fixed
on each graph forces callers to copy data to export for different peers.
Automatic conversion can lose direction, alter identity or introduce
assertions. Require callers to choose an explicit transformation when
a faithful export is impossible.

A streaming writer may encounter a 1.2 term after writing a long prefix.
A writer can stage output, preflight a repeatable source or announce a
suitable supported version up front. Document whether an error can leave
partial output. Never silently discard the incompatible value.

## Acceptance checks

- With the two-graph fixture above, assert that the unversioned local
  query returns both names. For explicit 1.1, require the IRI alone
  when the executor can provide strict semantics. Exercise an incapable
  executor and verify rejection before any update writes. Check that a
  prepared query retains its selection and rejects a conflicting override.
- Run the graph-name and directional-binding cases through delegated
  execution. Record the endpoint's capabilities and verify each claimed
  profile against the corresponding local results.
- For RDF output, check that `1.2-basic` preserves a directional literal
  and rejects a triple term. With automatic selection, check that each
  survives serialization and parsing in a supporting format.
- Check plain 1.1 documents with legacy readers. Test missing, conflicting
  and unknown announcements, and explicit 1.1 output for a late triple term.
- Run the catalogue example and round-trip its binding through the
  [JSON results draft](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/)
  encoding. Check `its:dir` and a nested triple term separately. Repeat
  against a service that supports only 1.1 operations.
