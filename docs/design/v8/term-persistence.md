# RDF term persistence and reconstruction in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. The contract and migration policy are
    open for review. The experiments do not select a binary format.

## Scope

A graph written with RDFLib 7.6.0 on Python 3.13.8 contained seven
triples. Opening a copy with the **same RDFLib release** on Python
3.14.0 listed the graph but returned zero triples from it. Writing two
more triples on a disposable copy created a second entry with the same
graph name. One reader saw seven triples and the other saw two.

[BerkeleyDB](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/stores/berkeleydb.py#L662-L680)
maps serialized keys to integer IDs and back. Even an unsuccessful lookup
can allocate an ID. The [registered pickler](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/store.py#L95-L130)
uses Python's default [pickle protocol](https://docs.python.org/3/library/pickle.html#pickle.DEFAULT_PROTOCOL),
which changed from 4 to 5 in Python 3.14. The old bytes could still be
decoded. Newly encoded lookup keys differed. Pinning protocol 4 recovered
the seven original rows in this fixture.

Two further problems survive a protocol pin. An exact lookup can find
`"01"^^xsd:integer` while a scan reconstructs `"1"^^xsd:integer`.
Conversely, `"chat"@FR` and `"chat"@fr` compare equal but produce distinct
keys. An upgrade must preserve both the data and the ability to find it.

The dependency on the selected Python protocol is a property of this
store implementation. See the [compatibility guidance](../../persistence.md#pickle-compatibility-across-python-versions)
for existing stores. This proposal concerns future formats and migration.
It does not change a released backend.

## Specification

Specify exact construction in the [term model](rdf-terms.md)
and observable behaviour in the [Store contract](store.md).
Give each backend ownership of its physical encoding and version history.
An interface adapter alone cannot migrate an on-disk representation.

### Identity and reconstruction

Within one store and identity scope, two terms must resolve to the same
logical key **if and only if** they are RDF term-equal. Compare full identity
on hash collisions. Store-local IDs may change across a verified migration.
Python object identity, process hashes, class names and interpreted Python
values have no place in the durable identity of a term.

| Kind | Information required on reopen |
|---|---|
| IRI | The exact resolved IRI string. |
| Blank node | A stable, scoped identity shared across graph names, assertions and nested terms. Allocate fresh identities for independent imports. |
| Literal | Exact lexical form, effective datatype IRI, optional language tag and optional base direction. Compare language tags with ASCII case folding. A payload may retain the original casing. |
| Triple term | The three components recursively, with their roles preserved. Storing the term creates no assertion. |

Expose an exact lexical construction path to parsers, result readers and
plugins. For example, `Literal.from_lexical("01", datatype=XSD.integer)`
would always preserve the two characters. The spelling of this API remains
open. Validate the structure, including language and direction, independently
of datatype interpretation. Restore ill-typed lexical forms unchanged.
Avoid consulting user conversion callbacks or current normalization settings
during reconstruction. Derived values can be computed later.

These rules follow [RDF 1.2 term equality](https://www.w3.org/TR/rdf12-concepts/#section-rdf-terms).
A reopened store, delegated query and local evaluation must agree on
[SPARQL 1.2 sameTerm](https://www.w3.org/TR/sparql12-query/#func-sameTerm),
joins, distinct bindings and exact deletion. A numeric comparison can still
match both integer spellings. Preserve unbound results separately from
terms. A result document has its own blank node scope.

### Storage and Python transport

For new RDFLib-managed persistent formats, use versioned data records.
Detect the storage version before lookup or mutation. Keep it independent
of the selected RDF and SPARQL language versions. Reject unknown versions
and corrupt records explicitly. Validate lengths, nesting, component roles
and references, including cycles, before publishing a reconstructed value.

For BerkeleyDB, retain the integer dictionary design as a candidate.
Use tagged identity keys and allow distinct reconstruction payloads.
Separate lookup from allocation. Compare inline triple terms with child
IDs before choosing the layout. Preserve a graph catalogue including empty
graphs. Keep the default slot distinct from every legal name. Formula
membership and query variables need their own representations where
supported. No third-party store must adopt a common byte layout.

### Class name compatibility

Keep ordinary Python copy and pickle support for immutable terms. Use a
stable, versioned reconstruction function with primitive fields and no
post-construction mutation. Test ordinary Python archives separately from
registered Store records.

During the [v8 alias window](rdf-terms.md#iri-and-blank-node-naming),
provide a trusted archive reader that handles both old class references
without consulting deprecated exports. Keep that reader available after
the public names disappear in v9.

| Global recorded by older Python pickles | Resolve to |
|---|---|
| `rdflib.term.URIRef` | `rdflib.term.IRI` |
| `rdflib.term.BNode` | `rdflib.term.BlankNode` |

An archive can reference these names indirectly through a typed literal,
a graph name, a quad or a dictionary key. Preserve shared references.
For a trusted archive, migrate a copy in v8 and test that the ordinary v9
reader can reconstruct it. Keep the original if a v7 reader still needs
access. Calling a deprecated alias in v8 writes the new class name.
Neither a public alias nor a private reader makes arbitrary calls to
`pickle.loads` forward-compatible.

[Python pickle can execute code](https://docs.python.org/3/library/pickle.html).
Mapping two globals is no security boundary. Never infer consent to
unpickle from a filename, header or failed decode.

### Upgrading a legacy store

The v7 migration path is an RDF dump and reload into a fresh v8 store.

1. Quiesce writes and retain a consistent copy of the source. Use the v7
   backend and Python environment that can read the complete store.
2. In the v7 exporter, set `rdflib.NORMALIZE_LITERALS = False` before
   opening the source. Export one graph as N-Triples or use a dataset
   export that preserves graph memberships and shared blank nodes.
   Record empty named graphs separately if the export omits them.
3. In the v8 importer, set `rdflib.NORMALIZE_LITERALS = False` before
   parsing. Load into a fresh store and restore any separately recorded
   graph names. Reopen the destination and reconcile graph names, graph
   memberships and exact lexical forms with the source before cutover.
   The [Store acceptance check](store.md#v7-dump-and-reload)
   exercises two distinct spellings of the same integer.

A source with mixed pickle protocols can hide rows from its own v7
reader. If a complete dump cannot be verified, keep the source and
use backend-specific recovery to reconcile the physical IDs before
migration. On a trusted copy, inventory dictionaries, graph IDs and
memberships. Report duplicates per graph and stop on unexplained loss.
Detect the format before lookup or mutation. If detection is ambiguous,
require explicit selection of the legacy format. Keep untrusted pickle
stores closed and never fall back to pickle on a decoding error. A default key that already merged graphs requires original
data or an operator decision about provenance. Stores with N3 formula
data also need an export that preserves formula membership.

## Evidence and alternatives

The disposable experiments are in `prototypes/term_interning/v8_review`
at `04c729a3` on `edmond/prototype-term-interning`. They use released
RDFLib 7.1.4, 7.4.0 and 7.6.0, Berkeley DB 5.3.28 and selected changes
to `3b32b155`. Both the IRI rename and a variant with non-string literals
preserved the test spellings through an exact reader. On rollback, v7.4.0
and v7.6.0 found all nine keys but returned `1`, `1`, `2` in place of
`01`, `1`, `002`. The v7.1.4 cursor failed on iteration. Only direct
lookup succeeded with that reader.

The paired rename experiment in `prototypes/term_interning/rdf12/paired.py`
at `209ef8bf` on the same branch used three released v7 writers, six
fixtures and protocols 0 through 5 on CPython 3.14.0. All 108 ordinary
pickles loaded through the v8 aliases when warnings were ignored. With
deprecation warnings promoted to exceptions, 90 failed. The ordinary
v9 simulation also failed on those 90 after alias removal. Only the
language-tagged literal was independent of both globals. Explicit name
mapping restored all 108 cases even with warnings treated as errors.
All 108 re-saved cases then loaded directly in the v9 simulation.

At a fixed protocol of 5, all six registered samples retained their
bytes. The Store kept the short IDs `U` and `B`. Each BerkeleyDB fixture
used a blank node as a graph name and shared it with an IRI-named graph.
Both candidates read the fixtures. The original v7 readers found the
two initial triples and one added by v8 through exact lookup. These
results isolate the class renames. They do not address a change of
pickle protocol or establish compatibility for arbitrary plugins.

A separate SQLite copy of each homogeneous fixture reconciled eight
memberships to six. Plain and explicit `xsd:string` literals accounted for
one duplicate, language-tag casing for the other. A fresh process verified
the shared blank node, empty graph and both integer spellings. Added
directional triple terms and a named graph using the old default IRI
remained distinct from each other and the default slot. An injected
transaction failure rolled back. This experiment did not implement a
physical importer for a mixed BerkeleyDB store.

Pinning pickle costs little but retains trust and reconstruction problems.
A shared binary format would reduce duplication at the cost of constraining
native stores. The data-only example took 42 ms to decode 20,000 basic
terms against 34 ms for the registered pickler. SQLite lookup of
pre-encoded keys took about 105 ms in both cases. These medians cover
three warm runs with different constructors. Before selecting a format,
test cold reads, nested terms, real migrations, interrupted cutover,
malformed records and multiple supported Python versions. A backend-specific
recovery tool for mixed stores must reconcile physical IDs or report
which data it cannot recover.

## Related architecture decisions

- [Make concrete RDF terms immutable and final](../../decisions/20261217-immutable-terms.md)
- [Represent the default graph with a dedicated marker](../../decisions/20261217-default-graph.md)
- [Introduce a versioned Store interface](../../decisions/20261217-store-interface.md)
- [Preserve RDF term identity across storage and migration](../../decisions/20261217-term-persistence.md)
