# Non-string Literal release checks

Apply [the follow-up patch](release-checks.patch) after [the mixed hierarchy patch](refined.patch) on RDFLib `3b32b155`. The [original results](results.json) record the starting point. These edits affect only the prototype.

## What the five failures tested

| Original case | Behaviour in the follow-up |
| --- | --- |
| InfixOWL individual label | A bare `Individual` stores the assigned literal in a Python attribute. Check its value, deletion and the absence of a graph label. The previous test counted the three characters of `"boo"`. The existing `AnnotatableTerms` tests cover RDF labels. |
| Opening an existing ontology | Supply the same IRI to the graph and `Ontology`. Check the exact graph after opening. The previous fixture supplied a language-tagged label to the IRI constructor and expected both an IRI subject and a literal subject. |
| Hexadecimal integer parsing | `int(str(literal), 16)` parses the lexical spelling. Check the decoded bytes as before and expect Python's explicit-base overload to reject the non-string literal. |
| Applying state to a plain literal | Reject a call to `__setstate__` on an initialized literal. Verify dictionary lookup by an equal key still works. |
| Applying state to a language-tagged literal | Apply the same check with language as part of the key. The two existing RDFLib 7 byte fixtures still cover real reconstruction, implied datatypes and protocol-2 byte compatibility. |

## Where the 13 typing errors came from

- Five numeric conversions across the SPARQLStore example, slice tests and BerkeleyDB tests used a generic `Identifier`. Check for a `Literal` where the query or test data supplies a numeric literal. The prototype already implements lexical `int(literal)`.
- Six errors in the N3 and TriX manifest readers came from treating a manifest action as a generic identifier. The producer supplies its spelling as `str | None`. Declare that type, require a present action in these suites and narrow expected result-document IRIs to `URIRef`.
- One CURIE test deliberately passes a literal to a text-only API. Retain the runtime rejection and mark that single call as an intentional static error.
- One test used a literal as the datatype of another literal. The constructor now accepts an IRI term for an explicit datatype. The static signature and runtime check agree. A regression test supplies a raw string, a literal, a blank node and a variable and checks that each raises `TypeError`.

Ruff formatting of the mixed patch also exposed an existing suppressed text conversion in DOT rendering. Pass the node spelling to HTML escaping explicitly.

## Reviewed decisions

1. **Datatype arguments.** Use `Literal("10", datatype=XSD.integer)` or construct a custom datatype IRI explicitly. The prototype uses the pinned snapshot's `URIRef` class for the v8 `IRI` type. Syntax readers resolve or decode the datatype at the input boundary before calling the constructor. A regression in the RDF/XML round-trip check also confirmed that each property element needs its own datatype state.
2. **State restoration.** RDF terms are immutable. Applying state to an initialized literal raises before changing it. The tested RDFLib 7 pickle fixtures reconstruct through the constructor. Any additional historical compatibility belongs in reconstruction of a fresh term.

Character iteration, implicit literal-to-IRI conversion and explicit-base integer parsing follow from the proposed separation of text and RDF terms. This follow-up preserves the first prototype's one-argument numeric conversions.

## Verification

The comparable offline suite on CPython 3.14.0 passed 9,170 tests, with 1,680 skipped, 1,016 deselected, 299 expected failures and 12 unexpected passes, matching the original baseline totals. All 559 configured files passed mypy. Ruff lint and format checks passed. The six BerkeleyDB tests also passed in a separate run with binding 18.1.20 and Berkeley DB 5.3.28.

From the prototype worktree with the project development environment installed:

```sh
project=$(pwd)
experiment="$project/prototypes/term_interning/hierarchy"
scratch=$(mktemp -d)
git archive 3b32b155 | tar -x -C "$scratch"
cd "$scratch"
git apply "$experiment/refined.patch"
git apply "$experiment/release-checks.patch"
export PYTHONPATH="$scratch" PYTHONHASHSEED=71
"$project/.venv/bin/python" -B -m mypy
"$project/.venv/bin/python" -B -m pytest -q -m 'not webtest and not testcontainer' test rdflib
```
