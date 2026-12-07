# A registry for choosing implementations

Keep the string shortcuts and class entry points. Give each application an optional immutable registry and make RDFLib responsible for resolving names, media types and file extensions consistently. Leave execution to the component that understands the operation.

## Evidence

The eight class groups share lookup, but little else. A parser is constructed empty, a serializer receives a graph, and a store may handle a query or update before any processor is constructed (`rdflib/plugin.py:61–72`, `rdflib/graph.py:1480,1640–1653,1716–1793`). [Oxrdflib](https://github.com/oxigraph/oxrdflib/blob/main/README.md) even bypasses Python conversion when its codecs meet its store. Its [package metadata](https://github.com/oxigraph/oxrdflib/blob/main/pyproject.toml) exposes both `Oxigraph` and `oxigraph`, plus prefixed syntax names. It currently excludes RDFLib 8, so compatibility needs downstream testing.

Today import order silently settles collisions. Graph-result parser aliases are copied once during import. A later parser registration misses that copy. Even an existing alias selected through `Result.parse(format=...)` can be lost because the graph adapter forwards only `content_type` (`rdflib/plugin.py:134–145,643–652`, `rdflib/query.py:257–271`, `rdflib/plugins/sparql/results/graph.py:8–15`). HTTP negotiation separately infers media types from slashes in names (`rdflib/parser.py:575–583`).

## Proposed API

Keep `Graph(store="Memory")`, injected store instances and `g.parse(format="ttl")`. For isolation use `r = Registry.builtins().with_plugin(Parser, "mine", MyParser, media_types=("text/x-mine",), suffixes=("mine",))`, then `Dataset(registry=r)`. Derived graphs, nested parsing, query results and HTTP negotiation inherit that registry. Standalone `Result.parse` accepts it explicitly. Default operations snapshot the process registry at entry, including for lazy results.

A descriptor carries kind, canonical name, aliases, media types, suffixes, provider and a deferred class loader. Enumerate metadata without loading providers. Keep `get(name: str, kind: type[T]) -> type[T]`, cache resolved classes, create fresh operation instances. Preserve case for opaque names. Parse media parameters separately. Prefer explicit format, then recognized media type, then suffix. Unknown explicit names fail. Resolve graph-result fallback against the same registry at call time, after checking dedicated result formats. Forward the resolved syntax.

Built-ins retain priority. Conflicting external names fail on use with both providers identified, unless explicitly selected by the application. [PyPA](https://packaging.python.org/en/latest/specifications/entry-points/) leaves that decision to consumers. Distinguish missing names from broken imports. Preserve the original exception as cause. For packaged plugins, keep class targets in the existing groups. Accept optional format metadata through a distribution data file, with each legacy entry-point name usable on its own when metadata is absent.

Retain role-specific contracts, including `Parser.parse(source, sink)` and `Serializer(graph).serialize(stream)`. Let new processors return `Result` directly and adapt legacy mappings via the selected result class. Keep store-first execution by default, with an explicit local processor override. Only fall back after a store declines before execution. A failure partway through an update must propagate. Keep ordered SPARQL evaluator callbacks separate from single-provider lookup. Scope them to the query and preserve the existing decline convention (`rdflib/plugins/sparql/evaluate.py:277–285`).

## Standards and migration

[RDF 1.2 Concepts §3](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/), [SPARQL Query §4.3](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/) and [Results JSON §3](https://www.w3.org/TR/2026/WD-sparql12-results-json-20261119/) require distinct handling of stored terms, nested patterns and recursive bindings. Share core term types across plugins. Declare triple-term and directional-literal support per operation. Treat undeclared legacy capabilities as unknown. Require affirmative support for an explicitly requested 1.2 feature, and reject unsupported values explicitly. A version label alone cannot establish lossless handling.

The strongest objection is propagation cost. One forgotten internal `Graph()` defeats isolation, and arbitrary installed Python code can bypass it. A registry governs selection only. First put the existing module functions and entry-point groups over a default registry. Preserve legacy registration through copy-on-write. Then migrate graph/result dispatch and negotiation together, followed by opt-in scoped evaluators.

## Rejection tests

Reverse package discovery order and require identical diagnostics. Register a parser after import and read it through both graph and result APIs without a content type. Run concurrent datasets with conflicting aliases through nested results and verify no cross-talk. Round-trip a triple term containing a directional literal through storage, nested SELECT and JSON, checking that the inner triple remains unasserted. Reject the design if any path silently loses direction, changes provider or executes an update twice.
