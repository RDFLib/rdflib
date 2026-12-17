# Parsing and serializing RDF in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026. The examples describe the public design.
    Callback names and the streaming writer API remain open.

## Scope

A TriG document declares an empty graph and describes a claim in another.
A parser that forwards only quads loses the empty name. A parser that gets
a writable graph and its backing store can reach unrelated graphs. The
[existing N-Quads parser](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/nquads.py#L75-L94)
can even change the default graph of a shared store. A converter reading
a large input may need neither a graph nor a store.

## Specification

Keep `parse` and `serialize` on [Graph](graph.md)
and [Dataset](dataset.md). Parsing appends and returns
the receiver. Preserve bytes when an encoding is requested, text when it
is omitted and existing destination forms. Keep statement-only streaming
through `Sink`. Make the receiver's scope explicit to the plugin.

```python
from rdflib import Dataset, IRI

ds = Dataset().parse(data="<urn:empty> {}", format="trig")
assert ds.has_graph(IRI("urn:empty"))
catalogue = ds.serialize(format="trig")
published = ds.default_graph.serialize(format="turtle")
```

### Resolve input once

Keep explicit data, streams and locations distinct. A string supplied
as `data=` is content. A positional location retains its existing meaning.
An explicit format takes precedence over a recognized media type, then a
suffix, then the documented default for that operation. Reject an unknown
explicit format. Keep media parameters, final retrieval IRI, base IRI,
encoding and format-specific options available separately. A parser
receives the opened source and [resource policy](resource-access.md).
Do not reopen the location to guess a format or try a different parser
after consuming data. Close library-owned resources on success and
failure. Leave caller-owned streams open.

### Deliver statements and graph declarations

Use synchronous calls for one document. Returning from a callback lets
the parser continue. A raised exception stops delivery. The receiver can
accept a statement and its graph selector, a named graph declaration
without a statement, and namespace or base information. Resolve relative
IRIs and allocate one blank-node mapping across the document, including
nested terms and graph names. Deliver exact lexical fields before datatype
conversion. Preserve language and direction. Neither a triple term nor a
graph declaration creates an extra assertion.

- A dataset receiver sends graph input to its default and retains dataset
  membership. A graph receiver accepts only triples in the receiving view.
  Reject dedicated dataset syntaxes on a graph before parsing. For mixed
  syntaxes such as JSON-LD, reject a named declaration or statement even
  if it happens to use the receiving graph's identifier.
- Ordinary streaming imports can leave a valid prefix in the selected
  destination. Document this on both public methods. An atomic consumer
  such as SPARQL `LOAD` must stage, validate and publish as one operation
  or decline in advance. A graph-only sink never receives a store handle.
- Keep N3 formulas and RDF Patch commands on explicit extension paths.
  Neither fits a stream of standard RDF assertions alone. An adapter may
  use an isolated temporary graph where this preserves the requested
  semantics. Disclose buffering and decline a streaming requirement if
  the adapter cannot meet it.

Keep [prefix resolution](namespaces.md) local to the document
and pass exact tokens to the [datatype layer](datatypes.md).
Validate resolved IRIs, Unicode scalar values, well-formed language tags
and legal tag, direction and datatype combinations at RDF construction.
Apply the same structural checks to direct and bulk writes and result
decoders. Keep structurally valid ill-typed literals.

### Write from the appropriate view

Use list shorthand only if reading it back preserves the graph. A
[Collection](collection.md) can be a valid sequence
even when shared cells, named heads or metadata require explicit
`rdf:first` and `rdf:rest` triples. Use those triples for structures
that cannot be abbreviated safely. A malformed sequence can still be
valid RDF.

For [Turtle](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/) and
[TriG](https://www.w3.org/TR/2026/WD-rdf12-trig-20261126/), round-trip
these three cases with the default prefix bound. They assert one, two
and three triples respectively. Only the last asserts `:s :p :o`.

```turtle
:r :describes <<( :s :p :o )>> .
<< :s :p :o ~ :r >> :source :doc .
:s :p :o ~ :r {| :source :doc |} .
```

Test each input separately. In TriG put the base assertion in a sibling
graph of the second example. Check the current graph before abbreviating
reification as an annotation. Looking in the union can add an assertion
to the wrong graph.


Provide a read-only graph or dataset view, including graph names even
when no quads exist. Permit a streaming writer for formats that can work
from events alone. Pretty printers can require repeated traversal. Do
not make every parser build a graph or every serializer buffer its input.
A statement-only export cannot promise to preserve empty graphs.

Check the requested shape and known [version constraints](version-support.md)
before opening a destination. Dataset output defaults to TriG. TriG must
preserve empty declarations. Selecting N-Quads explicitly requests
memberships only. Document the loss of empty names at that call. Reject
N-Quads when complete catalogue preservation is required. An unsupported
term discovered late in a stream raises an error and can leave partial
output. Never replace it with a string. Route graph-valued SPARQL results
through the graph writers and keep rows and booleans with result codecs.

## Implementation and acceptance checks

A quad iterator is smaller but cannot describe an empty graph. A shared
mutable graph gives legacy plugins familiar operations at the cost of
isolation. Requiring atomic parsing everywhere would impose staging on
unbounded streams. The proposal makes atomicity a consumer requirement.

In the [integrated exercise](../../migration/v8.md#integrated-exercise),
an unmodified PyOxigraph 0.5.13 load omitted the empty graph. The
declaration-aware path retained it. Test a late named graph in JSON-LD,
a failing sink, non-seekable input, a redirect with a changed base, two
imports with identical blank labels and a late incompatible term. Compare
peak memory and time to first statement on direct and adapted paths.
Check the [TriG draft](https://www.w3.org/TR/rdf12-trig/) and
[N-Quads draft](https://www.w3.org/TR/rdf12-n-quads/) separately.

## Related architecture decisions

- [Select RDF and SPARQL versions per operation](../../decisions/20261217-version-selection.md)
- [Scope plugin discovery and selection](../../decisions/20261217-plugin-selection.md)
- [Separate explicit resource access from indirect requests](../../decisions/20261217-resource-access.md)
