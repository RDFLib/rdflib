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
- One test uses a literal as the `datatype=` of another literal. The prototype now requires a string input (including an IRI) or `None` at runtime. It checks the rejection of a literal even when its spelling could be used to construct an IRI.

Ruff formatting of the mixed patch also exposed an existing suppressed text conversion in DOT rendering. Pass the node spelling to HTML escaping explicitly.

## Decisions for review

1. **Datatype arguments.** The prototype rejects `Literal("10", datatype=Literal("urn:unit"))` with `TypeError`. Existing callers can pass the IRI or its spelling explicitly. A v8 compatibility path would need to support the old literal argument deliberately and specify deprecation behaviour. The probe enforces the annotated text boundary. Other string subclasses such as blank nodes are a separate question.
2. **State restoration.** The prototype protects live term identity and hash stability. The tested RDFLib 7 pickles reconstruct via the constructor. A historical archive that actually applies state after construction would require a separate compatibility decision and a real fixture. The two former failures exercised direct calls to the hook.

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
