# Graph operators in downstream Python code

Research for the RDFLib v8 design review, 12 December 2026. No API change
has been made.

## Union has two established spellings

RDFLib 7.6 [teaches addition for union](https://github.com/RDFLib/rdflib/blob/7.6.0/docs/intro_to_graphs.md#L37-L50).
Its [implementation](https://github.com/RDFLib/rdflib/blob/7.6.0/rdflib/graph.py#L838-L896)
uses the same method for `+` and `|`. Both yield an independent result
and preserve blank node identities. Adding overlapping graphs includes
each distinct triple once. Both operands retain their triples.

I identified 17 direct uses of graph addition in seven distributions,
including RDFLib subclasses. The table links to the exact PyPI releases.
File locations are relative to each installed package.

| Release | Locations of `+` in the wheel |
|---|---|
| [bioregistry 0.16.1](https://pypi.org/project/bioregistry/0.16.1/#files) | `export/rdf_export.py` 64 |
| [brickschema 0.9.0](https://pypi.org/project/brickschema/0.9.0/#files) | `merge.py` 179, `shacl.py` 272 |
| [buildingmotif 0.4.0](https://pypi.org/project/buildingmotif/0.4.0/#files) | `api/views/model.py` 61, `dataclasses/shape_collection.py` 112 and 282, `dataclasses/validation.py` 576, `utils.py` 663 |
| [h5rdmtoolbox 2.9.0](https://pypi.org/project/h5rdmtoolbox/2.9.0/#files) | `ld/__init__.py` 40, `ld/shacl.py` 160 |
| [ontospy 2.7](https://pypi.org/project/ontospy/2.7/#files) | `core/rdf_loader.py` 181, 237 and 275 |
| [pyldapi 4.2](https://pypi.org/project/pyldapi/4.2/#files) | `helpers.py` 66 |
| [pylode 3.6.1](https://pypi.org/project/pylode/3.6.1/#files) | `profiles/vocpub.py` 252 and 428, `utils.py` 267 |

BuildingMOTIF also combines graphs via `sum(..., rdflib.Graph())` on
line 281 of `dataclasses/shape_collection.py`. This indirect dependency
is additional to the 17. BrickSchema joins data and ontologies before
validating the result in place. Replacing that addition with an in-place
write to the input would change which graph is validated and modified.

## Mutation and rebinding

I tested the [7.6.0 release](https://pypi.org/project/rdflib/7.6.0/)
and [main at ad1b500c](https://github.com/RDFLib/rdflib/blob/ad1b500ccd90af41fd27d2dcbc6e362c4f8a4e6f/rdflib/graph.py#L832-L898)
with the Memory store. For each operator, the left variable points to
a named graph containing two triples A and B. The right graph contains
B and C. Read the named graph again through the Dataset after the call.

| Expression | Result triples | Triples in the original named graph | Same object as the original |
|---|---|---|---|
| `g + h` or `g \| h` | A, B, C | A, B | No |
| `g += h` | A, B, C | A, B, C | Yes |
| `g \|= h` | A, B, C | A, B | No |
| `g &= h` or `g *= h` | B | A, B | No |
| `g ^= h` | A, C | A, B | No |
| `g -= h` | A | A | Yes |

Both versions gave the same results. Tests that inspect only the final
value of `g` cannot distinguish rebinding from mutation. Check an alias
and the original graph in the Dataset as well.
[Issue #1188](https://github.com/RDFLib/rdflib/issues/1188) reports the
surprise for `|=`. A change to [mutable set semantics](https://docs.python.org/3/library/stdtypes.html#set-types-set-frozenset)
would make some previous expressions write to a store and could remove
triples through `&=` or `^=`. A caller wanting a separate result can
always use explicit assignment, for example `g = g & h`.

## Additional repository examples

The strongest evidence for mutation comes from [OntoEnv’s dataset copy path](https://github.com/gtfierro/ontoenv-rs/blob/3d3e3ef1946483c920ab2a166ff26c4dfc412c0c/python/ontoenv/rdflib_store.py#L154-L165).
It gets a named graph from a dataset, runs `target_graph += source_graph`, and returns the dataset. Rebinding the local variable to a detached union would lose the added triples from the returned dataset.

- [pyLDAPI](https://github.com/RDFLib/pyLDAPI/blob/c9be295b4ed772437d1a3c31b0de2c28140c4c20/pyldapi/helpers.py#L47-L66) accumulates Turtle responses with `g = g + Graph().parse(...)`. [OGC NA Tools](https://github.com/opengeospatial/ogc-na-tools/blob/bc49c713dd3fee3ce2bf5f1547ec21c92ffd8312/ogc/na/update_vocabs.py#L190-L224) passes `g + Graph()` to its provenance generator.
- [Gimie](https://github.com/sdsc-ordes/gimie/blob/e538e3f273af9fd8c20fefada509ff4fad93676e/gimie/graph/operations.py#L22-L31) reduces a sequence of RDFLib graphs using `g1 | g2`.
- [mtg_ontology](https://github.com/cmdoret/mtg_ontology/blob/6031b741e14bec9f7d4aefa9780d0ed710cf7cc8/utils/viz_graph.py#L89-L94) initializes an RDFLib graph, applies `|=` twice per entity and serializes the result. There is no visible alias to the original graph.
- [oxrdflib](https://github.com/oxigraph/oxrdflib/blob/c86633d678ca55c9b40de12a6599574ea82f29dc/tests/test_graph.py#L217-L252) and [rdflib-sqlalchemy](https://github.com/RDFLib/rdflib-sqlalchemy/blob/1bd2dc40eb4a33afea5d76c050158d2e0feb31b5/test/graph_case.py#L204-L241) test `g1 *= g2` by checking triples in `g1`. The oxrdflib test starts with `g1 = self.graph` but never checks the alias afterward.

A limited GitHub Python code search with `rdflib` and common left operands (`g`, `g1`, `graph`) found no verified downstream graph examples for `&=` or `^=`. This sample establishes neither usage frequency nor the absence of callers that depend on rebinding.

## Scope and limits

This was a purposive sample of Python projects in the RDF ecosystem.
I read checksum-verified wheels without installing them. I retained 73
distributions with at least one Python module importing rdflib. I parsed
2,886 of 2,888 Python files with Python 3.14's AST. Two files in surf
did not parse. I reviewed likely graph additions using operand names,
annotations and graph method calls. These are lower bounds on usage.
I also inspected all 71 `|=`, three `&=` and eight `*=` expressions in the
parsed wheel files regardless of operand name. None was a confirmed graph
operation. There were no `^=` expressions. Separate GitHub examples above
include projects and tests outside the wheel sample. Static source review
cannot establish runtime frequency or exclude dependencies in other code.

### Wheel sample

bioregistry 0.16.1, brickschema 0.9.0, buildingmotif 0.4.0, ckanext-dcat
2.4.6, cognite-neat 1.1.0, cromulent 1.0.1, csvcubed-models 0.1.10, csvcubed
0.5.1, csvw 4.2.0, curies 0.15.11, cwltool 3.3.20261106131234, funowl 0.2.3,
h5rdmtoolbox 2.9.0, hsmodels 1.1.2, kgcl-rdflib 0.5.0, kglab 1.0.1,
linkml-runtime 1.12.1, linkml 1.12.1, morph-kgc 2.10.0, neurondm 0.1.10,
oc-meta 3.0.0, oc-ocdm 11.0.22, omaslib 0.1.14, ontodoc 0.0.5, ontoenv
0.7.0, ontogram 0.1.1, ontolutils 0.27.7, ontospy 2.7, ontquery 0.2.12,
owlrl 7.6.2, oxrdflib 0.5.0, prefixmaps 0.2.6, prov 3.3.1, pydantic-rdf
0.2.0, pyldapi 4.2, pylode 3.6.1, pyontutils 0.1.40, pyrdf2vec 0.2.3,
pyrdfa3 3.6.5, pysbolgraph 0.2.0, pyshacl 0.40.2, pyshex 0.9.0, pyshexc
0.10.3.post1, rdf-doctor 1.2.0, rdf-graph-gen 1.3.0, rdf2geojson 0.10.4,
rdfizer 4.7.5.15.4.1, rdflib-endpoint 0.6.3, rdflib-hdt 3.3, rdflib-neo4j
1.1, rdflib-shim 1.0.3, rdflib-sqlalchemy 0.5.4, rdfmapper 0.2.2, rdfpandas
1.1.7, rdfproxy 0.10.1, rdftools 0.2.0, sbol-utilities 1.0a17, sbol3
1.2.0.post0, schema-salad 8.10.20261106141337, sempyro 2.2.0, shacl-rules
0.1.5, shacl2code 1.3.2, shaclgen 0.2.5.2, shexer 2.7.3.1, shexjsg 0.9.0,
skosify 2.3.0, skosprovider-rdf 1.4.0, sparqlwrapper 2.0.0, ssnolib 2.2.0.3,
surf 1.1.9, time-agnostic-library 8.1.0, tripper 0.5.6, ttlser 1.1.7
