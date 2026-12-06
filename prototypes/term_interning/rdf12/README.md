# A term hierarchy built from RDF 1.2

[Explore the positions interactively](report.html) or read the [recorded Python outcomes](cases.json). The model is a disposable design experiment. The [rename experiment](migration.py) uses separate, temporary copies of an actual RDFLib checkout. Neither changes the installed library.

## What belongs in the model?

Start with [RDF 1.2 Concepts §3.2](https://www.w3.org/TR/rdf12-concepts/#section-rdf-terms). Basic terms are IRIs, blank nodes and literals. A triple term adds a fourth kind and can contain another triple term in its object position. A query variable belongs in a [SPARQL pattern](https://www.w3.org/TR/sparql12-query/). A graph contains assertions. Neither is an RDF term.

[model.py](model.py) implements this conceptual hierarchy from scratch. It imports no RDFLib classes.

```text
RDFTerm
├── BasicRDFTerm
│   ├── IRI           also inherits str
│   ├── BNode         also inherits str
│   └── Literal
└── TripleTerm
```

Only the two concrete string-backed classes inherit from str. They retain native string hashing and distinguish term kind in equality. No Node, Identifier, IdentifiedNode or StringIdentifier is needed. The model shares immutability and an abstract `n3()` method. There is no global ordering of RDF terms built into the abstract base. SPARQL ordering is a separate design concern.

**Prefer the public unions in [terms.py](terms.py).** The diagram describes the concepts. The public API can expose exactly the four concrete alternatives. The two abstract classes can stay private implementation details or disappear. There is no reason for application authors to subclass a term category just to pass a term to a function.

```python
BasicRDFTerm = IRI | BNode | Literal
RDFTerm = BasicRDFTerm | TripleTerm
Subject = IRI | BNode
Predicate = IRI
Object = RDFTerm
GraphName = IRI | BNode
Triple = tuple[Subject, Predicate, Object]
```

A caller can use `isinstance(x, RDFTerm)` with these unions. An asserted triple remains a tuple and a triple term is an immutable value. The shared shape of Subject and GraphName does not imply the same role. A default graph selector is outside GraphName.

### Why try three interfaces?

[explore.py](explore.py) runs the same typed client against three choices. The two nominal versions expose base classes. The third exports unions over the same concrete implementations. A deliberately unrelated subclass with an `n3()` method meets the abstract base contract. It has no place in standard RDF data.

| mypy strict client | Open base, open object | Open base, four-kind object | Public unions |
| --- | --- | --- | --- |
| Render an RDFTerm | yes | yes | yes |
| Pass an arbitrary RDFTerm as object | yes | needs narrowing | yes |
| Pass a BasicRDFTerm as object | yes | needs narrowing | yes |
| Exhaustively cover the four kinds | no | no | yes |
| Reject a literal subject and blank predicate | yes | yes | yes |
| Reject a triple term as a graph name | yes | yes | yes |

The open base can be useful if the objective is to admit new kinds. Keep such extensions explicit at other boundaries. The public union still admits subclasses of the four classes at runtime. The small prototype uses `@final` for static checking, which would need a separate compatibility review for RDFLib subclasses such as skolem IRIs.

## Identity and persistence

```python
from terms import BNode, IRI, Literal, TripleTerm

title = TripleTerm(IRI("urn:page"), IRI("urn:title"),
                   Literal("مرحبا", lang="ar", direction="rtl"))
claim = TripleTerm(BNode("a"), IRI("urn:describes"), title)
print(claim.n3())
```

The nested example exercises both RDF 1.2 additions together. The [earlier integration study](../hierarchy/README.md) exercised the two draft branches separately. Changing direction changes equality all the way up the tree. Language tag case is preserved for rendering and ignored for equality and hashing. Two integer spellings can compare equal by value and still occupy distinct keys.

The six samples in [cases.json](cases.json) rejected assignment and deletion, kept their hash and spelling after reinitialisation attempts, and survived shallow copy, deep copy and every pickle protocol on CPython 3.14. Reconstruction goes through constructors with the complete original lexical form. No state mutator is needed. This demonstration does not establish persistence compatibility with existing RDFLib objects. Blank node identifiers here are already assigned. Two independent label maps illustrate distinct assignments. There is no input parser or blank node remapping implementation.

## Rename URIRef to IRI

The [migration script](migration.py) isolates this change on RDFLib `3b32b155`. It exports a baseline and two simulated releases. Both v8 import locations issue DeprecationWarning on access and return the IRI class itself. No duplicate class, factory or subclass is introduced. The v9 simulation removes the old public imports.

- The [mechanical pass](mechanical.json) counted 6,049 Python name tokens across 85 files. Many occur in generated vocabularies. It also exposed a collision between the IRI class and the SHACL term `SH.IRI`.
- The [refined pass](migration.json) imports the class privately in the SH vocabulary, updates library examples and repr output, and keeps the old symbol available to type checkers in v8. The generator needs a corresponding naming rule. All 136 library modules passed mypy. The offline run had 9,167 passes, 3 failures, 1,680 skips, 1,016 deselections, 299 expected failures and 12 unexpected passes.
- The three failures expected the former name in two repr strings and one error message. A [separate rerun](display.json) updated just those expectations in temporary test files and passed all three plus the infixowl case that supplies a namespace binding. No full run with modified expectations is claimed.
- Both simulated releases passed namespace creation, a property path, a SPARQL query and a Turtle round trip. The old and new imports shared type checks and dictionary keys in v8. Warning frequency and dynamic import tooling need review.
- Four keys written with `Store().node_pickler` were byte-identical across the rename. RDFLib registers the class under a stable short ID. Old ordinary Python pickles of an IRI and a typed integer literal loaded through the v8 alias. They failed under v9's ordinary reader and succeeded using a reader that maps the old qualified class name. A v9 library cannot transparently fix arbitrary calls to `pickle.loads` once that name is gone. Provide migration tooling before removing it. Only locally generated trusted pickles were read. No BerkeleyDB files were opened.

## Reproduce

Use the prototype branch with its development environment and a local copy of the pinned commit. From the repository root run the following commands. The full run takes about a minute and needs loopback access for mock servers.

```sh
export PYTHONPATH="$PWD"
export PATH="$PWD/.venv/bin:$PATH"
lab=prototypes/term_interning/rdf12
python -B "$lab/explore.py" > /tmp/rdf12-cases.json
python -m mypy --strict "$lab/model.py" "$lab/terms.py"
python -B "$lab/migration.py" --full > /tmp/rdf12-migration.json
python -B "$lab/migration.py" --display > /tmp/rdf12-display.json
```

Omit `--full` for the fast migration probes. Add `--mechanical` to reproduce the intermediate rename. The interactive report embeds the recorded position rules and syntax samples.

The standalone model has deliberately limited IRI, blank node, language and lexical validation. It supports only a small set of Python conversions and RDF renderings. It exercises structural values in memory, without a full RDF 1.2 parser, SPARQL 1.2 engine or live store. It is separate from the rename experiment and the previous non-string Literal port.
