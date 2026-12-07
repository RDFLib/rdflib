# RDFLib v8 parsing and serialization

**Keep the public methods. Let RDF parsers push resolved statements to a typed receiver. Give serializers a choice of incremental output or graph traversal.** A parser should need no knowledge of the backing store. A pretty printer may genuinely need an index.

## What fails today

In the supplied snapshot I parsed one named N-Quad into a plain `Graph`. The graph had zero triples and its store had one. A dataset containing only a named triple serialized to empty Turtle. A default statement and an explicitly named `<urn:x-rdflib:default>` statement both reached `Sink` as default. TriG serialization of an empty named graph produced only a newline. These in-memory probes used the version from `pyproject.toml` in place of missing installed package metadata. See `rdflib/plugins/parsers/nquads.py:55–79`, `rdflib/sink.py:62–90` and `rdflib/plugins/serializers/trig.py:88–106`.

## Public contract

Preserve `Graph().parse(path)`, `Dataset().parse(data=text, format="trig")`, and `Sink(handler).parse(stream, format="nt")`, each returning its receiver. Keep `serialize()` returning text, `serialize(encoding="utf-8")` bytes, and `serialize(destination=out)` self. Keep Turtle and TriG defaults respectively. The CLI combines stdin, paths, bindings and format options (`rdflib/tools/rdfpipe.py:26–61`). Add `with rdf_writer(out, format="nquads") as writer: ...` so `Sink(writer.statement)` can transcode incrementally.

A plain graph maps to the default graph in dataset syntax. Reject an actual named graph on graph input and reject dataset-to-graph output with named graphs. Users can select `ds.default_graph` or construct a union explicitly. Preserve empty graph declarations where possible. Report unrepresentable loss unless explicitly allowed, including for [N-Quads](https://www.w3.org/TR/2026/WD-rdf12-n-quads-20261120/).

## Plugin contract

* `Reader.read(source, receiver, *, options) -> None` emits synchronous `statement(triple, name)`, `declare_graph(name)`, prefix, base and version events. Names are IRIs, blank nodes or `None` for default. Reject sentinel collisions in legacy stores. Scope blank-node labels to the document across graphs and nested terms unless the caller supplies a shared map. Graph adapters deduplicate. Callback adapters preserve duplicates and order. Exceptions propagate immediately, with possible partial results. [Jena StreamRDF](https://jena.apache.org/documentation/io/streaming-io.html) demonstrates this approach.
* `Writer.write(view, binary_stream, *, options) -> None` accepts a read-only graph or dataset view. Incremental writers additionally expose a context-managed receiver that finishes only on success. Declare incremental read and write capabilities independently per plugin. Reject unsupported streaming before consuming input. Turtle currently reads the whole source and looks up list references on output (`parsers/notation3.py:540`, `serializers/turtle.py:311–335` under `rdflib/plugins`).
* One dispatcher owns streams it opens, protects borrowed streams and honors `auto_close` even on lookup failure. Honor explicit format or fail. Otherwise try recognized media type, suffix, then Turtle. Preserve media parameters, final URL, links and base override separately. Route redirects and nested JSON-LD loads through the same resolver policy (`docs/security_considerations.md`). Pass a typed per-format options object, validating keywords before opening an output path.

## Standards and migration

Treat [RDF 1.2 Concepts §§2–4](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/) and [Turtle §2](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/) as evolving drafts. Accept unannounced syntax within configured capabilities. Keep announcements separate from an explicit output target. Reject directional literals under 1.1 and recursive triple terms under both 1.1 and 1.2-basic. Never assert an embedded triple merely because it occurs as an object. Emit version hints before dependent syntax where supported. For one-pass output, accept an explicit target up front to avoid scanning the entire input.

Share term construction with separate SELECT/ASK codecs. Preserve unbound cells, repeated rows and false. [SPARQL JSON §3](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/) requires recursive triple encoding and `its:dir`, which the snapshot drops on literal round-trip. Keep CONSTRUCT/DESCRIBE on graph writers (`rdflib/query.py:248–315`).

**Strongest objection.** Two writer interfaces can drift. Implement each line writer once as a receiver and have its graph method feed that receiver. Forcing every writer to accept only iterators would push indexing into pretty printers and hide buffering. Require identical dataset semantics across both paths. Register new plugin kinds alongside existing entry points, adapting legacy plugins only for graph-backed calls. Migrate NT/NQ and RDF/XML first, retiring the temporary `_SinkStore` after parity. Keep N3 formulae and RDF Patch deletions on specialized paths. Document new loss errors in the v8 upgrade guide.

**Gates.** Require explicit errors for both graph mismatches, distinct sink labels and an empty TriG block in the four probes above. Extend `test/test_parsers/test_streaming.py` to require first output before input EOF, identical callback exceptions and correct ownership on failure. Round-trip nested directional terms through Turtle and SPARQL JSON against independent W3C fixtures, checking assertion counts and blank-node identity. Reject unsupported profiles without coercion.
