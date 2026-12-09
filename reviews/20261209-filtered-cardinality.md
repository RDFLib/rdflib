# Who checks cardinality after filtering RDF results?

9 December 2026 · Follow-up to the [lookup prototypes](20261209-lookup-prototypes.md).

**Recommendation for v8.** Keep the bounded match check private and
document `Graph.value(..., any=False)` for an optional single match.
The clearest downstream demand for a generic `one()` came from one
package working with application records. The sampled consumers of raw
RDF terms usually needed selection, validation reports or graph edits.

## What was counted

For a direct example, a caller must (1) obtain RDF terms or pairs from
a lookup, (2) apply another condition in Python, and (3) consume a sole
surviving item while rejecting a second. Exactly-one also rejects a
miss. At-most-one permits it. We also traced similar operations on
records built from RDF queries and validation that counts matches without
selecting one. The question concerns the result contract, whatever Python
syntax the caller uses.

| Scope | Confirmed examples |
|---|---|
| RDFLib production and examples | Zero direct filtered scalar extractions identified. One JSON-LD list-cell routine checks two cardinalities together. |
| RDFLib tests | One direct example filters blank-node graph names from quads, deduplicates them, then unpacks exactly one. |
| Twelve downstream distributions | Zero direct filtered RDF term extractions identified. One package, csvcubed, calls its own strict filtered lookup helper at six sites on application records. It also checks filtered collections by hand. |
| Downstream validators and repair tools | pySHACL and Skosify both check language groups. Their callers need reports or repairs. |

**Method.** Inspected the 136 library, 24 example and 395 test Python files
at RDFLib `3b32b155`. Downstream coverage was 642 Python files across
the releases below. For the nine extracted wheels we omitted test,
example and documentation modules. For pySHACL, OWL-RL and oxrdflib
we inspected their installed package directories. We searched for
single-item unpacking, `len` and count comparisons, checks for a
second item, strict lookup flags, helper calls, error messages, filters,
comprehensions and loops. For candidates we followed the source of the
values and inspected how the caller handles excess matches. Counts are
sites in shipped source. Dynamic dispatch, caller-supplied predicates,
embedded queries and private applications limit what static inspection
can establish. There are no runtime frequency or ecosystem prevalence
estimates here.

| Audited releases | Production/package Python files |
|---|---:|
| pySHACL 0.40.2, OWL-RL 7.6.2, oxrdflib 0.5.0 | 65 + 12 + 6 |
| Skosify 2.3.0, Ontospy 2.7, BrickSchema 0.9.0, RDFLib-Neo4j 1.1 | 11 + 31 + 26 + 11 |
| csvcubed 0.5.1, spdx-tools 0.8.5, prov 3.3.1, rocrate 0.17.0, nidmresults 2.1.0 | 138 + 278 + 24 + 27 + 13 |

The seven projects from the [earlier survey](20261208-single-result-lookups.md)
were supplemented with five consumers covering statistical data, software
metadata, provenance and research data. For csvcubed the local Python
version initially selected 0.1.12. The counts above use the separately
inspected 0.5.1 wheel, which supports Python 3.9–3.11. [Published wheel](https://pypi.org/project/csvcubed/0.5.1/#files)

## Where a generic helper actually fits

**csvcubed.** Its `utils/iterables.py` defines both `first(xs, predicate)`
and `single(xs, predicate, item_name)`. All six production calls to
`single()` apply a condition. Five supply a predicate and one supplies a
filtered generator. The calls select a units column, measure column,
catalogue entry, concept-scheme table, code list or observation-value
column. They operate on Python records in the application's RDF-backed
inspection layer. The helper raises `KeyError` with application context.
A probe of the published helper confirmed selection on one matching
string and errors on zero and two. Source locations in the wheel follow.
[Release source](https://pypi.org/project/csvcubed/0.5.1/#files)

| File | Lines containing calls |
|---|---|
| `csvcubed/inspect/inspectorcolumns.py` | 161, 223 |
| `csvcubed/inspect/inspectortable.py` | 73, 86 |
| `csvcubed/inspect/sparql_handler/data_cube_repository.py` | 472 |
| `csvcubed/models/inspect/sparqlresults.py` | 395 |

Four further examples at `utils/skos/codelist.py` lines 58 and 81 and
`utils/csvdataset.py` lines 136 and 281 select from filtered column or
component records and report the observed count. For those four, replacing
the check with an exception on the second item would lose information.

**RDFLib.** The TriG test is the cleanest fit for
`one(filtered_distinct_graph_names)`. Existing singleton unpacking already
enforces the fixture's expectation. In production, the JSON-LD serializer
walks outgoing predicate-object pairs once, requires one first and one
rest, and checks every other predicate before it returns the pair. It
falls back to explicit triples for an unsuitable list cell. Two independent
filtered lookups would lose the check on other predicates. [TriG test](../test/test_trig.py#L119-L121) · [JSON-LD serializer](../rdflib/plugins/serializers/jsonld.py#L753-L775)

## What language-sensitive code does on a second match

| Consumer | Behaviour in the inspected release |
|---|---|
| Skosify | Groups `skos:prefLabel` by language. With its shortest-label policy and two English labels it chose one and moved the other to `skos:altLabel`. An in-memory probe preserved the French preferred label as well. The caller needs the competing labels. [Implementation](https://github.com/NatLibFi/Skosify/blob/v2.3.0/skosify/check.py#L152-L178) |
| pySHACL | `sh:uniqueLang` ignores untagged values, groups tagged literals by normalized language and reports repeated keys. `sh:xone` counts conforming alternatives and creates a validation result. Six in-memory probes covered unique languages, exclusive alternatives and configurable qualified counts. [Release source](https://pypi.org/project/pyshacl/0.40.2/#files) |
| Ontospy | `firstStringInList` in `core/utils.py` lines 531–551 chooses a preferred-language label when available, and accepts multiple candidates. [Release source](https://pypi.org/project/ontospy/2.7/#files) |

A useful control is spdx-tools. Its RDF parser requires one SPDX document
subject. It uses `graph.value(..., any=False)`, catches `UniquenessError`
for multiple documents and separately diagnoses an absent document. The
triple pattern already selects the desired subjects. This is direct
downstream evidence for preserving the existing exception handler through
the v8 rename. [SPDX parser](https://github.com/spdx/tools-python/blob/v0.8.5/src/spdx_tools/spdx/parser/rdf/creation_info_parser.py#L92-L101)

Other near matches included two BrickSchema calls to SQLAlchemy's
`filter(...).one()` operating on SQL rows, and an OWL-RL qualified maximum
cardinality rule that infers equality between qualifying terms. The output
contracts explain why a text search for “one” overstates demand.

**Design consequence.** Teach `next(filtered, None)` where any survivor is
acceptable, and singleton unpacking where exactly one is required and
`ValueError` is suitable. Validators and applications that need counts,
offending values or repair policies can keep their domain-specific checks.
Revisit a public helper if independent callers need the same filtered
lookup and would benefit from the same fallback and exception contract.
