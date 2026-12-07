# Separate RDF syntax from storage and transport

Keep the familiar graph methods. Change what crosses the plugin boundary. A parser should emit RDF facts synchronously. A serializer should accept the least powerful source its algorithm requires.

## Evidence and public contract

An AST count across the supplied Python tests found 289 of 521 calls named `.parse` used exactly `data` and `format`, and 169 of 320 calls named `.serialize` used only `format`. These counts include other receivers and describe repository usage only. More tellingly, `rdfpipe` combines files and stdin, RDF4J uploads encoded bytes, and the serializer matrix verifies three return shapes (`rdflib/tools/rdfpipe.py:45–59`, `rdflib/contrib/rdf4j/util.py:120–129`, `test/test_serializers/test_serializer.py:430–455`).

Retain `Graph.parse(source, *, format=…, base=…) -> Self` and `parse(data=…, …)` on graphs and datasets. A positional string names a location. Use `data=` for inline text and retain JSON-LD native objects through a dedicated adapter. Require exactly one source. Preserve `serialize()` returning text, `serialize(encoding=…)` returning bytes, and `serialize(destination=…)` returning self, with Turtle for Graph and TriG for Dataset. Keep `Sink(handler).parse(source, format=…)` for incremental delivery, including duplicate statements in emission order. Support direct conversion without building a graph.

```python
with open_writer(out, format="nquads") as writer:
    Sink(writer.statement).parse(source, format="xml")
```

One dispatcher owns streams it opens and closes them even on lookup failures. Borrowed streams remain open. Resolve explicit format first (unknown means error), then recognized media type, suffix, and existing Turtle fallback. Preserve parameters, links, final URL and explicit base separately. Apply the same configurable resolver to redirects and nested JSON-LD contexts. Untrusted plugins still require isolation (`docs/security_considerations.md`, `rdflib/parser.py:586–605`).

## Plugin boundary

Register factories by syntax and operation, with aliases, media types, validated format-specific options and incremental capability. Allocate fresh state per document. `read(document, receiver, options) -> None` receives a binary or text reader with metadata. The receiver supports `statement(triple, graph_name)`, `declare_graph(name)` and `bind(prefix, iri)`. Names are IRIs or blank nodes, with `None` exclusively marking default statements. Graph adapters reject named input. Dataset adapters preserve it and direct unnamed statements to the default graph regardless of union settings. Dataset output in graph-only syntax requires selecting a graph. Reject collisions with a store’s reserved default IRI until storage can distinguish it. This removes the need for N-Quads to construct a Dataset around someone else’s store or for Sink to subclass Memory (`rdflib/plugins/parsers/nquads.py:75–94`, `rdflib/sink.py:69–90`).

A streaming writer implements the receiver and finalizes on successful context exit. This naturally fits SAX callbacks without a queue or worker thread (`rdflib/plugins/parsers/rdfxml.py:622–656`). Callback failures propagate immediately. Syntax errors should include line, column where available, and a redacted source identifier. Earlier writes or additions may remain. The strongest objection is that two writer interfaces duplicate work. But TriG counts references across graphs before abbreviating blank nodes (`rdflib/plugins/serializers/trig.py:41–61`). Give such writers `write(view, binary_out, options) -> None` with repeatable graph enumeration, triple matching and namespaces. Drive streaming writers from this view through one shared adapter. Reject unsupported streaming before consuming input.

## Standards, migration and tests

Use one document-scoped blank-node map across graphs and nested terms. Preserve lexical forms and direction. Expand Turtle annotations into ordinary assertions and reification triples. Allow recursive triple terms only as objects in standard RDF. A triple term alone never asserts its contents. Treat version announcements as hints, distinct from caller-requested strictness. Reject unsupported terms and flag loss of empty named graphs in N-Quads. See the draft [RDF model §§3–4](https://www.w3.org/TR/rdf12-concepts/), [Turtle §§2.4, 2.10–11](https://www.w3.org/TR/rdf12-turtle/) and [N-Quads conformance](https://www.w3.org/TR/rdf12-n-quads/).

Keep SELECT and ASK codecs separate, sharing term construction and transport. [CONSTRUCT and DESCRIBE](https://www.w3.org/TR/sparql12-query/) reuse RDF writers (`rdflib/query.py:304–324`). Round-trip recursive triple bindings, `its:dir`, unbound variables and duplicate rows against [SPARQL 1.2 JSON §§3–5](https://www.w3.org/TR/sparql12-results-json/).

Keep existing entry points behind adapters. Leave N3 formulae and Patch deletions on the graph-based path because ordinary assertions cannot express them. Migrate N-Triples, N-Quads and RDF/XML first. Map `publicID` to base and retain `location=` and `file=` as compatibility spellings. Warn on legacy implicit graph projection before enforcing explicit selection. Require the example parser to work unchanged. Reuse `test/test_parsers/test_streaming.py:41–208,275–294` to require delivery before EOF, cancellation, ownership and under 8 MiB peak for 50,000 generated statements. Test TriG dataset isomorphism with an empty graph and a blank node shared as graph name and nested object. Verify a denied redirected context makes no request to its target.
