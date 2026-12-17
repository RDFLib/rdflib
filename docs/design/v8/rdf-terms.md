# The RDF term model in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. The proposed term model has
    prototype evidence and release checks for the integrated implementation.

## Scope

A catalogue imports two integer literals, `"01"^^xsd:integer` and
`"1"^^xsd:integer`, for the same subject and predicate. A numeric filter
should match both. An exact lookup should distinguish the two spellings.
Today the default constructor can collapse them before the store sees them.
Even with normalisation disabled, a Turtle parser can turn numeric tokens
into Python numbers first. Loading a pickle can also change a preserved
lexical form.

A second problem arises when an application hands RDF terms to ordinary
Python code. This example runs against the existing term classes.

```python
import json
from rdflib import Literal

fr = Literal("chat", lang="fr")
en = Literal("chat", lang="en")
labels = {fr: 1, en: 2}
assert fr != en and len(labels) == 2
assert json.loads(json.dumps(labels)) == {"chat": 2}
```

Both keys are instances of `str`. The encoder emits the same member name
twice. Even for values, providing a custom `default` callback cannot
intercept these terms because the encoder already accepts them as strings.
This is a generic [Python JSON](https://docs.python.org/3/library/json.html)
example. RDF-aware encoders can preserve both language tags.

## Specification

Use RDF term identity for Python equality and hashing, graph membership,
persistent lookup, compatible bindings and SPARQL `sameTerm`. Keep
datatype interpretation and SPARQL value comparison separate. Follow
[RDF 1.1 Concepts](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal),
the [RDF 1.2 Concepts draft](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
and the selected [SPARQL language version](version-support.md).

- Make all four term kinds immutable. Equality and hashing must remain
  stable after construction, including through every nested triple term.
  Changing a component creates a new term. Keep mutable Python conversion
  results separate from the identity of the term. Pickle reconstruction
  creates a term. Applying `__setstate__()` to an initialized term must
  never overwrite its identity fields.
- Preserve the decoded lexical form of text input by default. Preserve
  signs and leading zeros in numeric tokens. Escapes in a file need not
  survive verbatim. A Python value such as an integer has no input spelling,
  so its converter supplies one. Keep explicit normalisation available.
- A literal's identity includes lexical form, datatype, case-insensitive
  language tag and base direction. An ill-typed lexical form must never turn
  into a valid fallback value. An IRI, a blank node and a literal remain
  distinct even when their text matches.
- Preserve the familiar constructors, namespace access and graph tuples.
  Introduce a keyword-only direction on language-tagged literals and an
  immutable, structural `TripleTerm`. In standard RDF 1.2 a triple term may
  occur as an object, including recursively. A term carries no assertion.
  Keep variables, paths, graph selectors and N3 formulas out of the set of
  standard RDF term kinds.

For example, the proposed interface records a claim without asserting
the embedded statement.

```python
from rdflib import Graph, Literal, Namespace, TripleTerm

ex = Namespace("https://example.org/")
label = Literal("مرحبا", lang="ar", direction="rtl")
claim = TripleTerm(ex.page, ex.title, label)
g = Graph()
g.add((ex.record, ex.describes, claim))
assert (ex.page, ex.title, label) not in g
```

### Public terms and positions

Use the categories in [RDF 1.2 Concepts §3.2](https://www.w3.org/TR/rdf12-concepts/#section-rdf-terms).
Expose the following aliases in `rdflib.typing`. Export the four concrete
classes from `rdflib` and `rdflib.term`.

```python
from typing import TypeAlias
from rdflib import IRI, BlankNode, Literal, TripleTerm

BasicRDFTerm: TypeAlias = IRI | BlankNode | Literal
RDFTerm: TypeAlias = BasicRDFTerm | TripleTerm

Subject: TypeAlias = IRI | BlankNode
Predicate: TypeAlias = IRI
Object: TypeAlias = RDFTerm
GraphName: TypeAlias = IRI | BlankNode
Triple: TypeAlias = tuple[Subject, Predicate, Object]
```

These are the standard RDF data positions. A query pattern may also
contain variables. A graph selector may denote the default graph.
Keep those additional possibilities in the APIs that need them.
A triple tuple represents three components. A `TripleTerm` makes a
triple available as a value. Neither construction adds a graph assertion.

Prefer unions to a required public base class. In the standalone
prototype, an open base admitted a fifth kind of term. Restricting just
the object position to the four kinds forced callers holding a generic
base-class value to narrow it before using it as an object. With unions,
mypy accepted a generic RDF term in that position and verified exhaustive
handling of the four kinds. Both designs supported `term.n3()`.

The design requires no public `StringIdentifier`. Keep any shared
implementation private. The public aliases describe which terms can occur
in a position independently of the compatibility classes below.

The standalone experiment in `prototypes/term_interning/rdf12` at
`77a719dd` on `edmond/prototype-term-interning` combined a directional
literal with nested triple terms. Direction changed the enclosing term's
identity. Six samples retained their spelling and dictionary lookup
behaviour after copy and pickle round trips. This model implements a
subset of lexical validation and Python conversion. It has no parser,
query engine or persistent store.

### Existing base classes

Retain `Node`, `Identifier` and `IdentifiedNode` as runtime classes in v8
at their existing import locations. Preserve the membership of existing
types, including `isinstance(literal, Identifier)`. Use `RDFTerm` for
generic RDF terms and position aliases such as `Subject`, `Object` and
`GraphName` in new signatures.

| Existing check | What it admits today | Guidance for new code |
|---|---|---|
| `Node` | Terms, variables and graphs, including quoted graphs | Use `RDFTerm` for RDF data. Specify formula, path and pattern roles separately. |
| `Identifier` | IRIs, blank nodes, literals and variables | Use `BasicRDFTerm` for the first three, or `RDFTerm` when triple terms are legal. Include variables explicitly in query patterns. |
| `IdentifiedNode` | The IRI and blank-node families, plus the base itself | Use `GraphName` or `Subject` according to the position. |

A triple term should satisfy `Node` for common operations such as `n3()`.
Keep it outside `Identifier` and `IdentifiedNode`. An extension of a legacy
base alone gives no right to occupy an RDF position. Validate concrete
kinds at runtime, including on bulk writes. Preserve separate checks for
N3 formulas and generalized RDF. The existing inheritance tree can evolve
internally. Use `str(literal)` when a caller needs the lexical text.

The library inventory found 43 direct `isinstance` checks across 13 files.
[pySHACL](https://github.com/RDFLib/pySHACL/blob/df57bd4390bd397811d7c2d3b7cf0e49cd21c189/pyshacl/shape.py#L637-L648)
uses the hierarchy to distinguish a single focus node from an iterable.
[Oxrdflib](https://github.com/oxigraph/oxrdflib/blob/c86633d678ca55c9b40de12a6599574ea82f29dc/src/oxrdflib/store.py#L135-L153)
uses it when selecting the query graph. Hiding the exports from consumers
broke imports in pySHACL, Oxrdflib and OWL-RL. Returning the original
classes with warnings passed the same limited probes. Keep the real
classes while these roles are being separated. Reconsider each name on
its own merits before any deprecation.

### Extending concrete terms

Make `IRI`, `BlankNode`, `Literal` and `TripleTerm` final in v8.
Declare each class final for type checkers and reject subclass creation
at runtime, including through the deprecated aliases.
[Python's final decorator](https://docs.python.org/3/library/typing.html#typing.final)
alone leaves runtime subclassing possible. Factories can validate and
construct terms. Wrappers can carry clients, provenance or display rules.
Datatype converters interpret a lexical form. None of that application
state participates in RDF identity.

```python
from dataclasses import dataclass
from rdflib import Graph, IRI, Literal, Namespace

@dataclass(frozen=True)
class CatalogueEntry:
    iri: IRI
    label: str

g = Graph()
ex = Namespace("https://example.org/")
entry = CatalogueEntry(IRI("urn:catalogue:42"), "Field guide")
g.add((entry.iri, ex.title, Literal(entry.label)))
```

This breaks existing subclasses, including classes derived through the
deprecated `URIRef` or `BNode` aliases. For example,
[glypy](https://github.com/mobiusklein/glypy/blob/8d129a8c950e8635165cda9b4b1af392d4e7289e/src/glypy/io/glyspace.py#L399-L426)
attaches a client to an IRI. A wrapper requires callers to select the
IRI when constructing a triple. Move the in-tree skolem helpers to IRI
operations and the RDF/XML bag counter to parser state before enforcement.
Publish wrapper and factory examples and exercise known consumer
migrations against a v8 prerelease with the subclass guard enabled.

The strongest alternative permits subclasses with inherited identity,
compares by RDF kind and converts to built-ins at every graph, query and
storage boundary. It preserves domain methods. It worked for cooperating
IRI subclasses in the prototype. It also requires a policy for method
overrides, mixins, nested components and loss of subclass state. A hash
override produced two dictionary entries before any RDFLib guard ran.

On the original snapshot, adding a subclass instance and an ordinary IRI
with the same spelling as subjects produced two triples in Memory and
one in BerkeleyDB. A SPARQL `sameTerm` check against the ordinary IRI
failed for the subclass. Conversion on insertion repaired graph behaviour
but left earlier dictionary lookups inconsistent. Both equality by kind
with conversion and a factory returning the ordinary IRI passed the
cooperating example. The factory needs fewer rules for users to learn.

The audits, six independent extension reviews and executable comparisons
are in `prototypes/term_interning/v8_review` at `04c729a3` on
`edmond/prototype-term-interning`. The subclass comparison exercised IRIs.
The separate runtime guard covered all four standalone term kinds.
These small probes do not establish ecosystem-wide compatibility.

### IRI and blank node naming

Use `IRI` and `BlankNode` as the canonical class names in v8. Together
with `Literal` and `TripleTerm`, these names follow the four kinds in
[RDF 1.2 Concepts](https://www.w3.org/TR/rdf12-concepts/#section-rdf-terms).
`BNode` is a familiar abbreviation. Spelling it out lets new users find
the class by its specification name and gives both renames one migration
window.

| Canonical name in v8 | Deprecated alias in v8 | Removal in v9 |
|---|---|---|
| `IRI` | `URIRef` | `rdflib.URIRef` and `rdflib.term.URIRef` |
| `BlankNode` | `BNode` | `rdflib.BNode` and `rdflib.term.BNode` |

Export the new names from both modules. Accessing an old name issues
`DeprecationWarning` and returns the same class. This preserves type
checks, dictionary lookups and the identity of terms produced by parsers
and namespaces. A call through an alias still creates an instance of the
canonical class. Expect the new names in representations and diagnostics.

```python
from rdflib import BNode, BlankNode, IRI, URIRef

assert BNode is BlankNode
assert URIRef is IRI
assert {BNode("a"): 1}[BlankNode("a")] == 1
assert BlankNode() != BlankNode()
```

Use the canonical names in new examples, annotations, library code and
generated vocabularies. Preserve vocabulary terms such as `SH.IRI` and
`SH.BlankNode` by giving conflicting imports private names. Keep the
SPARQL `BNODE()` function, blank node syntax and result format labels
unchanged. The rename does not alter blank node scope or identity.

The paired experiment at `209ef8bf` on `edmond/prototype-term-interning`
applied both renames to RDFLib `3b32b155`. All 136 library modules passed
type checking. The unmodified offline suite passed 9,167 tests and failed
three that expected old display strings. Updating four expected strings
in those three tests in a temporary checkout yielded 9,170 passes. The
[persistence proposal](term-persistence.md#class-name-compatibility)
covers trusted archives, warnings and registered Store keys.

Expose `RDF.reifies`, `RDFS.Proposition` and `RDF.dirLangString` in the
strict namespaces alongside the term features. Coordinate these
additions with [PR #3525](https://github.com/RDFLib/rdflib/pull/3525)
and [PR #3526](https://github.com/RDFLib/rdflib/pull/3526). Keep the
existing vocabulary IRIs and the names defined by those vocabularies.

### One conversion operation for RDF terms

Keep `to_python()` on the four concrete RDF term kinds. A caller
processing a heterogeneous result can request a Python representation
without branching on each term. Preserve `toPython()` on existing term
classes with a deprecation warning throughout v8 and remove it in v9.

| Term | Result of `to_python()` |
|---|---|
| `IRI` | The IRI string, without angle brackets |
| `BlankNode` | The identifier string, without a syntax prefix |
| `Literal` | The [interpreted value](datatypes.md) where available, otherwise the literal |
| `TripleTerm` | The immutable term itself, preserving nested RDF kinds and identity |

For a triple term, `term.to_python() is term`.
Recursively converting components to strings would conflate IRIs, blank
nodes and literal text. Conversion can lose information. Use the original
terms for comparisons, graph keys and RDF interchange. A blank node's
string is meaningful only within its identity scope. Query variables,
graphs and sequences are outside this contract.

### Literal access and conversion

An explicitly supplied `datatype=` must be an IRI term. For example,
write `Literal("42", datatype=XSD.integer)` or use
`IRI("https://example.org/datatypes/unit")` for a custom datatype.
Passing a plain Python string, literal, blank node or variable raises
`TypeError`. Omitting the argument allows the constructor to infer the
datatype. Syntax readers resolve datatype spellings to IRIs before
calling the constructor. [RDF 1.2 Concepts §3.4](https://www.w3.org/TR/rdf12-concepts/#section-Graph-Literal).

Expose the decoded lexical form as a read-only `lexical_form` and
preserve `str(literal)`. Use `to_python()` for interpretation. See
[Python names](../../migration/v8.md#python-names) for the migration.

```python
from rdflib import Literal, XSD

number = Literal("01", datatype=XSD.integer)
assert number.lexical_form == str(number) == "01"
assert number.to_python() == 1
label = Literal("مرحبا", lang="ar", direction="rtl")
assert label.language == "ar" and label.direction == "rtl"
```

Keep `language` for the language tag and `direction` for the explicit
base direction. A tag can include script and region. Base direction
does not describe every character or imply that RDFLib infers a value
from the script. When unspecified, each property returns `None`. These
short names already identify the two fields unambiguously on a literal.
Use the full [Concepts §3.4](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
terms in documentation. No additional aliases are needed for these fields.

## String inheritance in v8

Remove `str` inheritance from `Literal` in v8. Keep `IRI` and
`BlankNode` as `str` subclasses. A literal combines
text with metadata that an ordinary string API can silently discard.
Use `str(literal)` for the lexical form, `literal.to_python()` for the
interpreted value and `term.n3()` for RDF syntax. The [integration experiment](#compatibility-with-the-existing-hierarchy)
below records the compatibility results.
Review the string behaviour of `Variable` separately.

| Option | Benefit | Cost |
|---|---|---|
| Remove string inheritance throughout the three existing RDF term classes | Type checkers can flag accidental text conversion. Generic JSON encoding fails visibly. | Callers must adapt string operations, annotations, custom subclasses and some codecs. |
| Keep the existing string subclasses and add a separate triple term | Preserves established Python integrations. All the identity rules above remain achievable. | String operations can discard term kind and metadata. Generic code cannot assume all RDF terms are strings once triple terms exist. |
| Change only literals | Protects language, direction and datatype while preserving common IRI workflows. | Blank nodes and IRIs still collapse to text in generic encoders. Callers have to learn different conversion rules. |

When matching a literal’s text with a regular expression, use
`re.search(pattern, str(literal))`.
`",".join(terms)` becomes `",".join(map(str, terms))` when plain text is
intended. To preserve RDF values in JSON, use structured records with
explicit term kinds. Automatic string conversion would recreate the loss.

### What interning changes

Evaluate a bounded cache of complete, resolved IRIs scoped to one
parse. Make term identity independent of cache hits and eviction.

The [earlier hashing experiment](https://github.com/RDFLib/rdflib/issues/2866#issuecomment-2277194897)
found a cost to delegating hashing through Python. The
[string interning discussion](https://github.com/RDFLib/rdflib/discussions/1611)
and [whole-term proposal](https://github.com/RDFLib/rdflib/issues/2972)
consider different kinds of reuse. Interning the text passed to the
current constructor still creates a separate string subclass instance.
A wrapper can share the text. A cache of complete terms can skip the
constructor on a hit with either representation.

A local prototype on `edmond/prototype-term-interning`, commit
`3235e968`, compared seven factories against RDFLib `3b32b155`.
On CPython 3.14.0, the second hash pass over one million entries with
1,024 repeating IRIs took 35 ms for stock terms and 70 ms for a frozen
wrapper. That difference applies to the hash loop. Whole-graph timings
depend on the workload.

On 578,073 synthetic quads across three named graphs, reusing up to
4,096 existing-class URIRefs per parse reduced retained private dirty
memory from 878 to 702 MiB and parse CPU time from 10.96 to 8.52 seconds.
On a list of one million distinct IRIs, that cache increased construction
time from 0.62 to 0.77 seconds. These are medians of three runs on Linux.
Confirm the trade-off on representative datasets before selecting a
capacity or changing defaults. A cache bounded by entry count can still
retain long input strings.

The partial wrapper also missed a SPARQL lookup when the query parser
created an existing-class URIRef. A migration must coordinate equality
across all producers.

### Literal and blank node results

A non-string `Literal` makes accidental loss of metadata visible. The
JSON example above raises `TypeError` with the wrapper. Callers still need
an explicit encoding for RDF terms.

A follow-up prototype in `prototypes/term_interning/literal_bnode` at
commit `d53fe296`
on the same local branch and RDFLib snapshot compared slotted wrappers
with the existing classes. Figures are medians of three fresh CPython
3.14.0 processes on Linux. Memory is the increase in private dirty pages
with the result live. Hash time covers a second pass over the list.

| One million entries | Current | Wrapper | Current hash time | Wrapper hash time |
|---|---:|---:|---:|---:|
| Distinct French labels | 207.7 MiB | 145.5 MiB | 236 ms | 224 ms |
| Fresh blank nodes | 130.7 MiB | 130.7 MiB | 33 ms | 69 ms |

`Literal` already hashes its text and metadata in Python. For string
values, a wrapper can use the same string for the lexical form and the
Python value. Separate runs with 250,000 distinct literals found little
difference for integers and a memory increase for an unregistered
datatype. The existing `BNode` class benefits from native string hashing.

Keep parser reuse independent of this decision. On 578,073 synthetic
quads across three named graphs, the existing classes used 904.7 MiB.
Reusing the parser's mapped blank nodes and caching up to 4,096 literals
per parse reduced that to 761.5 MiB. Changing both classes to wrappers
with the same reuse policy brought it to 756.9 MiB. Keep blank node labels
local to their input scope, including when a node spans named graphs.
Always allocate a fresh identifier for `BlankNode()`. Before caching literals,
check conversion settings, mutable custom values, language, direction,
datatype and lexical spelling.

Of 815 selected tests, the baseline passed 784 with four skips and 27
expected failures. Reuse with the current classes matched that baseline.
Changing `Literal` alone introduced 110 failures. Explicit text conversions
in five modules reduced that count to two, involving `int(literal, 16)`
and a test helper that assumes string behaviour. The `BNode` wrapper
failed a regex test and a separate SPARQL XML probe. Neither representation
preserved the non-normalised integer spelling through pickle. Test this
independently of the inheritance choice.

### Compatibility with the existing hierarchy

An earlier integration experiment retained `Identifier` as a base class
for literals and moved string behaviour to a private subclass shared by
identified nodes and variables. It tested the cost of preserving existing
checks. The public design above is independent of that compatibility
technique.

The local experiment in `prototypes/term_interning/hierarchy`, commit
`c55561b1` on the prototype branch, adapted 18 library files. The
offline suite went from 9,170 passes to 9,165 passes and five failures.
Three callers expected character iteration, implicit IRI construction
or explicit-base integer parsing. Two tests restored state into an
already constructed literal. The prototype retained lexical `int()` and
`float()` conversions. Library type checking passed, with 13 errors in
tests and an example. The follow-up at `e49e5ac7` resolved all five
test failures and all 13 typing errors. The partial alternative wrapping
all three terms had collection errors and 234 library type errors.

With read-only slots, a million distinct French labels used 146.1 MiB
against 207.9 MiB for the current class. Construction took 1.66 seconds
against 1.44 seconds. Hashing took 220 ms against 229 ms. These are
medians of three fresh CPython 3.14.0 processes on the same list workload.

The Oxrdflib migration cost is acceptable for the non-string
`Literal` in v8. Oxrdflib 0.5.0 already passes the language and datatype
separately. Its two literal converters need to pass `str(term)` as the
lexical text, one when writing or binding a term and one when matching
a pattern. With PyOxigraph 0.5.13, this change took the mixed prototype
from four failures to all 42 Oxrdflib tests passing. The same patch
passed all 42 on RDFLib 7.6.0, so the plugin can adopt it ahead of v8.
Its released dependency range currently excludes RDFLib 8.
[Oxrdflib converters](https://github.com/oxigraph/oxrdflib/blob/v0.5.0/src/oxrdflib/_converter.py)
and [package metadata](https://github.com/oxigraph/oxrdflib/blob/v0.5.0/pyproject.toml).

The two versions could reopen each other's named-graph fixture and
find the expected literals. Oxigraph returned `"1"` for a stored
`"01"^^xsd:integer` on the string-backed baseline as well. Mapping
RDF 1.2 literal direction across the plugin boundary also needs separate
work. Keep both cases in the Store and interchange checks.

Two pySHACL constraints distinguished valid and invalid data. The RDF 1.2 draft snapshots
`68621769` and `b26e28ed` were tested separately. All 41 triple-term
core tests passed. Directional
literals passed 53 of 54 tests, with the same state restoration issue.

Treat pickle compatibility as a separate decision. The existing state
mutator could change the language of a key in a dictionary and make the
original entry unreachable. Passing `normalize=False` in the reduction
preserved the spelling of new typed literals but changed their stored
keys. Reading without normalisation preserved all four sampled keys and
spellings. Ordinary Python archive compatibility is a separate question
from migrating an RDF store.

### Exact construction at the input boundary

Use the same exact construction path for [RDF parsers](rdf-io.md),
result codecs and [persistent readers](term-persistence.md).
A normalization switch alone may still permit datatype-specific lexical
rewrites. Test whitespace in `xsd:token`, long doubles, signed numeric
tokens and unknown datatypes. A writer may quote a typed lexical form
when a compact token would change the value's spelling.

### Migrating v7 literals

Export the RDF with v7 and load it into a fresh v8 store. Set
`rdflib.NORMALIZE_LITERALS = False` in the v7 process **before reading
the source store** and in the v8 process **before parsing the dump**.
The v7 BerkeleyDB reader can otherwise turn `"01"^^xsd:integer` into
`"1"^^xsd:integer` before the serializer sees it. Normalizing during
import can collapse the same pair even when the dump contains both
spellings. The explicit setting makes the migration reproducible while
v8 moves to exact construction by default.

Use the [Store migration check](store.md#v7-dump-and-reload)
to verify that both terms survive. They have the same Python integer
value and different RDF identities. Persisting and retrieving either
literal in v8 must preserve its lexical form.

## Acceptance checks

Preserving lexical forms can increase graph counts and change exact joins.
Test both spellings above through parsing, graph lookup, SPARQL, output,
pickle and an actual reopened [Store](store.md).
Verify that equal terms have the same persistent key even when the language
tag casing differs. Test older Python archives separately from RDF dumps.

**Completed in the non-string Literal prototype.** On CPython 3.14.0,
the five corrected tests brought the comparable offline suite back to
9,170 passes. The tests cover InfixOWL label and ontology handling,
explicit-base integer parsing, and attempted state changes on initialized
plain and language-tagged literals. All 559 configured files passed mypy
after resolving the 13 typing errors. The reproduction steps are in
`prototypes/term_interning/hierarchy/release-checks.md` at `e49e5ac7`
on `edmond/prototype-term-interning`.

**Checks for the integrated v8 release**

- Confirm static and runtime rejection of subclasses of each concrete
  term, including through `URIRef` and `BNode`. Exercise the wrapper
  and factory migrations in a downstream prerelease.
- Check the existing runtime base-class relationships, string inheritance
  for `IRI` and `BlankNode`, and a non-string `Literal` with exact lexical
  text. Verify that `TripleTerm.to_python()` returns the same object,
  including when it contains another triple term.
- Exercise nested triple terms containing directional literals through
  parsers and SPARQL. Run the [store migration checks](store.md#v7-dump-and-reload).
- Compare peak memory, construction and lookup on the same large graph.
  Publish the source changes required of users and plugin authors.

## Related architecture decisions

- [Adopt the RDF 1.2 term model](../../decisions/20261217-rdf-term-model.md)
- [Make concrete RDF terms immutable and final](../../decisions/20261217-immutable-terms.md)
- [Remove string inheritance from Literal](../../decisions/20261217-literal-representation.md)
- [Preserve RDF term identity across storage and migration](../../decisions/20261217-term-persistence.md)
