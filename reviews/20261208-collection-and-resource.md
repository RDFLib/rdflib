# Collection and Resource design review

8 December 2026 · Evidence for the [Collection](../docs/decisions/20261208-collection-interface.md)
and [Resource](../docs/decisions/20261208-resource-interface.md) proposals.

## Method

For each class, three fresh Astra and three fresh Sol reviewers used
extra-high reasoning. Each received the class name, the RDFLib v8 goal,
RDF 1.2 and SPARQL 1.2, the main checkout at `3b32b155` and instructions
to research from primary sources and consider migration and tests.
Each started without this conversation and was told to avoid decision
records, other proposals and other reviewers. Collection came first.
Resource used a second set of reviewers. The two columns in a row below
describe different reviewers. These are independent proposals, not
measurements of user preferences.

| Model and run | Collection | Resource |
|---|---|---|
| Astra 1 | Live sequence, factory, explicit validation and cell access | Wrap references, graph object identity |
| Astra 2 | Validated snapshot, separate streaming walk | Wrap references, store and graph selector identity |
| Astra 3 | Live sequence, factory, strict traversal | Wrap references, store and graph selector identity |
| Sol 1 | Live sequence, graph builder returning a head | Raw terms, graph object identity |
| Sol 2 | Live sequence, factory, stop at nil | Raw terms, graph object identity |
| Sol 3 | Live iterable, materialize for indexing | Raw terms with explicit navigation, graph object identity |

## Decisions that need judgement

- **Which reference changes?** Every reviewer separated collection reads
  from construction. The design review settled on editing shared cells
  in place. Rebuilding a list and relinking one property would silently
  split a shared list. Reserve that operation for an explicit copy.
  The open question is how callers select references when crossing
  the boundary between a nonempty list and `rdf:nil`.
- **How strict should traversal be?** Three designs checked for first
  or rest arcs on `rdf:nil`. Three stopped at nil. The proposal adopts
  [SHACL's strict convention](https://www.w3.org/TR/shacl/#syntax-rule-SHACL-list)
  for consistency, including `Graph.items()`. Check the impact on
  partial-data consumers. Ordinary graph inspection remains available.
- **Why use Resource?** The three Astra proposals retained automatic
  navigation. All three Sol proposals preferred raw terms. The former
  keeps the documented mapper workflow. The latter simplifies reuse
  in triples and queries. The review retained automatic
  navigation and kept Graph as the route to raw terms.
- **What does equality mean?** Four reviewers used exact Python graph
  identity to avoid collisions between stores. The v8 [graph handle
  proposal](../docs/decisions/20261207-graph-interface.md#distinguish-a-handle-from-its-contents)
  already fixes those collisions, so the synthesis uses it to preserve
  equality across repeated handles for one graph.
- **What if a property has two values?** The Astra designs retained
  `any=True`. Sol preferred raising on a second match by default.
  The review left the default open for Graph and Resource together.
  Distinguish a second match from a second distinct term when comparing
  the alternatives. A [follow-up investigation](20261208-single-result-lookups.md)
  covers history, downstream callers, behavioural probes and six fresh
  reviews of single-result lookup.

## Baseline observations

These checks used the current Memory store. They establish the problems
and migration costs. The proposed interfaces have yet to be implemented.

| Probe | Observed behaviour |
|---|---|
| Append through one of two references to the same head | Traversal through the other reference included the new item. |
| Follow two authors to the same country | Two matches yielded one distinct term. Both Graph and Resource raised `UniquenessError` with `any=False`. |
| Delete the final cell of one of two lists sharing a labelled tail | The [deletion](../rdflib/collection.py#L189-L213) erased its label and shortened the other list. |
| Assign at `len(c)` on a singleton | The [indexer](../rdflib/collection.py#L143-L149) wrote `rdf:first` on `rdf:nil`. |
| Extend with an iterable that yields once then raises | The [extension](../rdflib/collection.py#L258-L274) left the chain without a terminator. |
| Build a new list and change one exact referring triple | All original cells, metadata, sibling values and other owners survived. |
| Replace a property with `None` | [Resource.set](../rdflib/resource.py#L418-L423) raised after losing the old value. |
| Call `ds.resource(s).set(p, new)` when only a named graph contains the value | The named value disappeared and the new value was written to the default. |
| Use two graphs with the same name in different stores | [Resource equality](../rdflib/resource.py#L375-L403) treated identical subject identifiers as equal. With different graph names each handle could compare greater than the other. |
| Follow an inverse name path through `subjects` | The endpoint was a literal. Direct-subject typing would be too narrow. |
| Navigate a reference from a mapper subclass | Navigation preserved the subclass and the next lookup returned a literal. |

The focused baseline suite covered both class modules, their unit tests,
issues 160 and 604, SHACL paths and InfixOWL. It reported 120 passes
and three expected failures. Add the probes above as regression tests
during implementation.
