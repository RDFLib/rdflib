# A non-string Literal in RDFLib 8

**Take the mixed design forward for review.** Keep the native string behaviour of URIRef and BNode. Let Literal hold its lexical string once and keep the metadata that determines its identity read-only. Provide one type for the four RDF term kinds. Callers who ask for RDF syntax can call `term.n3()` across all four.

Open the [interactive report](report.html) to compare the three designs. [Raw measurements](results.json) include the remaining failures, type diagnostics, probe outcomes and individual timing trials. All changes are disposable experiments against pinned snapshots. No test expectation was changed.

The [release-check follow-up](release-checks.md) resolves the five test failures and 13 typing errors recorded below. It includes the reproducible patch and the reviewed datatype and immutability rules.

## Where the common interface belongs

The [mixed patch](refined.patch) moves string behaviour from Identifier to a private subclass shared by IdentifiedNode and Variable. Literal remains a real Identifier. There is no virtual subclass registration. The existing constructors and the meaning of `isinstance(x, Identifier)` for these terms survive. Any code assuming every Identifier can be handed to a string API needs review.

| Object | Node | Identifier | Proposed RDFTerm | str in the mixed design |
| --- | --- | --- | --- | --- |
| URIRef | yes | yes | yes | yes |
| BNode | yes | yes | yes | yes |
| Literal | yes | yes | yes | no |
| TripleTerm | yes | no | yes | no |
| Variable | yes | yes | no | yes |
| Graph | yes | no | no | no |

[The contract probe](contract.py) ran on the triple-term draft. It used `RDFTerm: TypeAlias = URIRef | BNode | Literal | TripleTerm`. Both runtime checks and mypy distinguished terms from Graph and Variable. Mypy also rejected a Literal and a generic Identifier where plain text was required in the mixed version. The four deliberate errors in this probe are separate from the library type check.

Publish the alias under `rdflib.typing` if the design is accepted. Keep narrower types for graph names and triple positions. A variable can occur in a query pattern. A graph can be a Node in the existing hierarchy. Neither belongs in an RDF term argument. A type alias describes the value set without requiring a new public superclass or committing every future term to string behaviour.

Use `str(literal)` for its lexical form, `literal.toPython()` for its interpreted value, and `term.n3()` for RDF syntax. The prototype keeps `int(literal)` and `float(literal)` as lexical conversions. For example, converting the spelling `1.5` directly to int still raises. Whether to retain those conveniences is a separate choice. A generic JSON encoder now rejects literal dictionary keys. It can still merge a URIRef and BNode with identical text. Use structured term records for lossless JSON.

## How much work does the change require?

The refined mixed variant touched 18 library files, including SPARQL bindings, expressions and results, XML and JSON-LD output, and N3 parsing. It also separated triple patterns from the sort keys temporarily attached to them. Most of the implementation is shared with stock RDFLib. The [uniform alternative](uniform.patch) moves URIRef and BNode off str as well and leaves Variable string-backed. It has fewer follow-up fixes. Its failures describe integration work in that partial port. They cannot predict the quality of a completed port.

| Offline checks on RDFLib 3b32b155 | Current | Refined mixed |
| --- | ---: | ---: |
| Passed | 9,170 | 9,165 |
| Failed | 0 | 5 |
| Library mypy diagnostics | 0 | 0 |
| Whole repository mypy diagnostics | 0 | 13 |

Both runs skipped 1,680 tests, deselected 1,016, had 299 expected failures and 12 unexpected passes. The offline command covered `test` and `rdflib` with web and container tests excluded. Local mock servers were enabled. Remaining mixed failures fall into three groups.

- Two infixowl callers iterate a label as characters or pass a language-tagged label into URIRef. Decide whether they want text before converting it.
- Python's explicit-base `int(literal, 16)` requires a string or bytes. Use `int(str(literal), 16)`.
- Two tests call `__setstate__` on a constructed literal. The prototype blocks this. Mutating a live key this way changed its language and made the original entry unreachable by an equal fresh key on stock RDFLib. Old pickle support needs a construction path that cannot rewrite a live term.

The whole repository diagnostics were in tests and an example. They include code treating an Identifier as an integer string and a Literal as a datatype or a CURIE. On the uniform experiment mypy reported 234 library errors. Collection raised eight errors across four test files, including assumptions about IRI string methods and type checks. We stopped that comparison at collection. There is no comparable uniform pass rate.

## Integration checks

- [Probes](probe.py) verified equality, language case, ordering, namespace paths and a SPARQL query. With normalisation disabled, `"01"^^xsd:integer` and `"1"^^xsd:integer` both satisfied numeric equality with 1. Only the latter satisfied `sameTerm`. The mixed version round-tripped N-Triples, Turtle, RDF/XML, JSON-LD and a named graph in TriG. The uniform port failed the RDF/XML and JSON-LD probes.
- pySHACL 0.40.2 correctly distinguished a valid and an invalid graph for each of minCount and pattern on all three versions. These are four small validations per design.
- Oxrdflib 0.5.0 with pyoxigraph 0.5.13 reopened a four-triple named graph on stock RDFLib. The installed converter passed term objects directly to native string arguments. The mixed version rejected a Literal and the uniform version rejected a BNode. A process-local adapter passed explicit text and separate language or datatype on write and lookup. All three then matched the expected graph and found each triple after reopening. The adapter is a feasibility probe. It does not cover custom datatypes, direction, blank node remapping or all plugin entry points.
- [Directional strings](direction.patch) at `b26e28ed` passed 54 tests on their own branch and 53 after the hierarchy change. The one failure also called the legacy state mutator. [Triple terms](triple.patch) at `68621769` passed all 41 core tests before and after the change. These are separate draft snapshots. They do not test the two drafts together or establish RDF or SPARQL 1.2 conformance.

## Persistence and cost

[The pickle probe](persistence.py) compared plain, language-tagged, canonical and zero-padded integer inputs. Changing inheritance alone left the four NodePickler keys unchanged. Existing reductions still lost the leading zero on readback. Including an explicit false normalisation argument for typed literals preserved spelling in new pickles but changed both integer keys. Reading with normalisation disabled preserved all four spellings and keys. That process-wide switch is an experimental control. A production reader must handle historical keys without mutating global settings, and cannot recover spelling lost before persistence.

For one million distinct French labels, the read-only mixed version used 146.1 MiB against 207.9 MiB on stock RDFLib, about 30% less. Building the list took 1.659 seconds against 1.440 seconds, about 15% more CPU time. A second hash pass took 220 ms against 229 ms. These are medians of three serial, fresh CPython 3.14.0 processes with hash seeds 71–73 on Linux. Memory is the increase in private dirty pages after collection with the list live. These figures do not measure peak memory or whole-graph latency.

[The previous measurements](../literal_bnode/README.md) cover more literal shapes and parser reuse. This follow-up protects the slots against ordinary reassignment and deletion. A converted Python value may itself be mutable. The prototype does not guarantee deep immutability.

## Reproduce

Run from the prototype worktree root on Linux with CPython 3.14, the project development environment and Git. The runner exports the pinned Git trees into temporary directories. The two draft commits must be available locally for `--drafts`. Omit that flag to exercise just the main snapshot.

```sh
deps=$(mktemp -d)
uv pip install --python .venv/bin/python --target "$deps" pyshacl==0.40.2 oxrdflib==0.5.0 pyoxigraph==0.5.13
.venv/bin/python -B prototypes/term_interning/hierarchy/run.py --extras "$deps" --full --drafts --cost > /tmp/rdflib-hierarchy-results.json
```

The worker loads the exported RDFLib ahead of transitive dependencies and checks its source path. The downstream dependencies are isolated from the main suites. Omit `--full` and `--cost` for just the small probes. The runner records failing tests as evidence. Inspect the JSON before interpreting a run. All numbers are local, with no proof of compatibility across Python versions, third-party subclasses or arbitrary stores.
