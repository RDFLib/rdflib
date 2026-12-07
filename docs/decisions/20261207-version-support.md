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
and [SPARQL Query draft §4.4.1](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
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
| Write RDF | Preserve all terms. Prefer syntax usable by older readers when the data permits it. | Report an incompatibility if a term cannot be expressed in the requested format and profile. |
| Prepare or execute SPARQL | Use 1.1 as the compatibility baseline for unversioned operations during draft development. Recognise supported announcements. | Capture the requested language and semantics at preparation. Reject unsupported features or conflicting caller requirements. |
| Read or write results | Preserve the actual bindings, including nested terms and direction. | Reject output that cannot represent those bindings within the target profile. |

For example, the following spelling illustrates a possible interface.
The keyword names remain open.

```python
from rdflib import Graph

g = Graph()
g.parse(data='<urn:s> <urn:p> "hello" .', format="turtle")
g.serialize(format="turtle", rdf_version="1.1")
g.query("ASK { ?s ?p ?o }", sparql_version="1.1")
```

An RDF compatibility target must coexist with format-specific options.
For example, the [JSON-LD parser](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/jsonld.py#L132-L163)
already uses `version` to select JSON-LD processing rules.

### Unversioned operations and deliberate loss

Use 1.1 syntax as the unversioned SPARQL baseline during draft development.
Ordinary patterns over extended data may still bind complete 1.2 terms.
For an unversioned `GRAPH ?g`, propose the IRI-named graph domain of
[SPARQL 1.1](https://www.w3.org/TR/sparql11-query/#rdfDataset). Select
1.2 explicitly to include blank-node graph names. This leaves the Python
dataset catalogue unchanged. An explicit strict 1.1 request must fail
when the active dataset or executor cannot guarantee 1.1 semantics.
Check this before an update can change data.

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

[RDF/XML §§2.19 and 3](https://www.w3.org/TR/2026/WD-rdf12-xml-20261025/)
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
and encoding it in a response are separate capabilities. Publish tested
features against dated drafts. Claim a complete profile only once the
applicable paths pass conformance tests.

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

## Open questions and checks

- Review the proposed unversioned graph domain against v7 applications.
  Compare local and remote evaluation with blank-node graph names and
  directional bindings. Test strict refusal before the first mutation.
- Check plain 1.1 documents with legacy readers. Test missing, conflicting
  and unknown announcements, and explicit 1.1 output for a late triple term.
- Run the catalogue example and round-trip its binding through the
  [JSON results draft](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/)
  encoding. Check `its:dir` and a nested triple term separately. Repeat
  against a service that supports only 1.1 operations.
