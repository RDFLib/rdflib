# The RDF term model in RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026. Whether to remove Python string inheritance
    in v8 remains open. The term identity rules can be reviewed independently.

## Context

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

## Proposed decision

Use RDF term identity for Python equality and hashing, graph membership,
persistent lookup, compatible bindings and SPARQL `sameTerm`. Keep
datatype interpretation and SPARQL value comparison separate. Follow
[RDF 1.1 Concepts](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal),
the [RDF 1.2 Concepts draft](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/)
and the selected [SPARQL language version](20261207-version-support.md).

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

## Open decision on string inheritance

**Preferred option for review.** Remove string inheritance from
`Literal` and retain it for `URIRef` and `BNode`. A literal combines
text with metadata that an ordinary string API can silently discard.
Use `str(literal)` for the lexical form, `literal.toPython()` for the
interpreted value and `term.n3()` for RDF syntax. The [hierarchy
experiment](#a-shared-type-for-rdf-terms) below tests this option.
Review the string behaviour of `Variable` separately.

| Option | Benefit | Cost |
|---|---|---|
| Remove string inheritance throughout the three existing RDF term classes | Type checkers can flag accidental text conversion. Generic JSON encoding fails visibly. | Callers must adapt string operations, annotations, custom subclasses and some codecs. |
| Keep the existing string subclasses and add a separate triple term | Preserves established Python integrations. All the identity rules above remain achievable. | String operations can discard term kind and metadata. Generic code cannot assume all RDF terms are strings once triple terms exist. |
| Change only literals | Protects language, direction and datatype while preserving common IRI workflows. | Blank nodes and IRIs still collapse to text in generic encoders. Callers have to learn different conversion rules. |

The migration is wider than replacing a few method calls. For example,
`re.search(pattern, iri)` becomes `re.search(pattern, str(iri))`.
`",".join(terms)` becomes `",".join(map(str, terms))` when plain text is
intended. To preserve RDF values in JSON, use structured records with
explicit term kinds. Automatic string conversion would recreate the loss.

### What interning changes

**Provisional recommendation.** Retain the existing `URIRef` representation
for now. Evaluate a bounded cache of complete, resolved IRIs scoped to one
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

### Literal and BNode results

**Provisional recommendation.** Retain string inheritance for `BNode` in
v8. Advance a non-string `Literal` to downstream compatibility testing.
Its main advantage is making accidental loss of metadata visible. The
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
datatype. `BNode` currently benefits from native string hashing.

Keep parser reuse independent of this decision. On 578,073 synthetic
quads across three named graphs, the existing classes used 904.7 MiB.
Reusing the parser's mapped blank nodes and caching up to 4,096 literals
per parse reduced that to 761.5 MiB. Changing both classes to wrappers
with the same reuse policy brought it to 756.9 MiB. Keep blank node labels
local to their input scope, including when a node spans named graphs.
Always allocate a fresh identifier for `BNode()`. Before caching literals,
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

### A shared type for RDF terms

Move string behaviour out of `Identifier`.
Keep `Literal` as a direct subclass of `Identifier` with
read-only slots for the lexical form and metadata. Keep `URIRef` and
`BNode` string-backed through `IdentifiedNode`. Leave `Variable`
string-backed for this experiment. Existing checks for `Identifier`
still recognise literals. Code that assumes any identifier is text must
choose a conversion.

Expose the following type alias in `rdflib.typing` when triple terms
are available. Use narrower types for graph names and triple positions.

```python
from typing import TypeAlias
from rdflib import BNode, Literal, TripleTerm, URIRef

RDFTerm: TypeAlias = URIRef | BNode | Literal | TripleTerm

def rdf_syntax(term: RDFTerm) -> str:
    return term.n3()
```

The prototype tested this boundary against the triple-term draft.
`Node` admitted graphs and query variables. `Identifier` admitted
variables and excluded triple terms. Both runtime checks and mypy
distinguished the four term kinds from graphs and variables with the
alias. A mixed hierarchy still lets a generic JSON encoder collapse
an IRI and a blank node with the same text. Use structured records for
all RDF terms when identity must survive.

The local experiment in `prototypes/term_interning/hierarchy`, commit
`c55561b1` on the prototype branch, adapted 18 library files. The
offline suite went from 9,170 passes to 9,165 passes and five failures.
Three callers expected character iteration, implicit IRI construction
or explicit-base integer parsing. Two tests restored state into an
already constructed literal. The prototype retained lexical `int()` and
`float()` conversions. Library type checking passed, with 13 errors in
tests and an example. The partial alternative wrapping all three terms
still had collection errors and 234 library type errors. Its migration
cost remains an open question.

With read-only slots, a million distinct French labels used 146.1 MiB
against 207.9 MiB for the current class. Construction took 1.66 seconds
against 1.44 seconds. Hashing took 220 ms against 229 ms. These are
medians of three fresh CPython 3.14.0 processes on the same list workload.

Two pySHACL constraints distinguished valid and invalid data. Oxrdflib
needed an adapter that passed lexical text and metadata separately to
write, reopen and look up four triples. The RDF 1.2 draft snapshots
`68621769` and `b26e28ed` were tested separately. All 41 triple-term
core tests passed. Directional
literals passed 53 of 54 tests, with the same state restoration issue.

Treat pickle compatibility as a separate decision. The existing state
mutator could change the language of a key in a dictionary and make the
original entry unreachable. Passing `normalize=False` in the reduction
preserved the spelling of new typed literals but changed their stored
keys. Reading without normalisation preserved all four sampled keys and
spellings. Verify a migration path for old data before changing defaults.
Keep live term identity stable throughout.

## Consequences and acceptance checks

Preserving lexical forms can increase graph counts and change exact joins.
Test both spellings above through parsing, graph lookup, SPARQL, output,
pickle and an actual reopened [Store](20261206-store-interface.md).
Verify that equal terms have the same persistent key even when the language
tag casing differs. Document how older pickles and persisted keys are read.

Before accepting the inheritance change, resolve the remaining tests and
type errors, and exercise directional literals inside nested triple terms.
Check representative third-party subclasses and real store upgrades.
Compare peak memory, construction and lookup on the same large graph.
Publish the source changes required of users and plugin authors.
If the migration cost outweighs the safety benefit for v8, retain the
string subclasses and ship the lexical and structural changes independently.
