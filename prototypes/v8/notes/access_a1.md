# Make each operation carry its resource permissions

An application parsing a supplied JSON string can currently read a second file selected by that string. Even serialization constructs a JSON-LD context. URL input follows redirects and alternate links, while local input probes existence before choosing a handler (`rdflib/parser.py:586–605,815–832`, `rdflib/plugins/shared/jsonld/context.py:527–565`, `rdflib/plugins/serializers/jsonld.py:183–192`). An empty local graph can trigger a fetch, and format guessing can reopen the same source four times, swallowing refusals (`rdflib/plugins/sparql/sparql.py:260–282,344–377`). The global graph-loading flag misses federation, which can transmit local bindings (`rdflib/plugins/sparql/evaluate.py:365–455`).

## Public contract

Add keyword-only `access=` to Graph and Dataset parsing, serialization, query and update, Sink parsing, Result I/O and the corresponding standalone loaders. Default to `Access.explicit()`. Allow caller-selected local input/output paths and initial HTTP(S) reads. Treat those arguments as trusted, document this prominently, and offer `Access.offline()` for supplied data and streams only. Neither profile implicitly permits redirects, alternates, linked contexts, imports, dataset retrieval, federation or update loads. Base IRIs affect resolution only. Keep external XML entities disabled.

For example, `g.parse(data=doc, format="json-ld", access=Access.offline().contexts({iri: context_bytes}))` needs no filesystem or network. Grant online capabilities separately by purpose and exact target, e.g. `g.query(q, access=Access.offline().service(endpoint))`. Allowing a context host must never authorize sending it bindings. CLI commands inherit these defaults and expose equivalent grants.

## Plugin boundary

Create one session per invocation from immutable permissions. Pass `resources: ResourceSession` explicitly through parser, serializer, processor and store interfaces, QueryContext clones, nested parses and lazy result iterators. A plugin receives purpose-specific methods such as `context(iri)` and `service(endpoint, query)`. Only entry points can authorize initial targets. Use a trusted, replaceable transport underneath. Document reads return a context-managed binary stream, final URL, content type and Link metadata per [JSON-LD API §9.4.3](https://www.w3.org/TR/json-ld11-api/). Close owned responses on every exit and leave borrowed streams open.

Check resolved targets before stat, DNS or connection. Disable automatic redirects and ambient proxies, authorize every hop, strip credentials across origins and bind connections to vetted addresses. Reject UNC shares and symlink escapes under restricted file grants. Share deadlines, decoded-byte, request, recursion and redirect limits across descendants. Keep caches operation-local. Emit redacted denial events even when errors are silenced.

Treat configured stores as separate capabilities. Require explicit delegation of untrusted query text to a remote engine, whose outbound calls RDFLib cannot govern. Apply the same transport rules to SPARQLConnector and RDF4J/GraphDB clients, including implicit store reads (`rdflib/graph.py:1719,1780`, `rdflib/contrib/rdf4j/client.py:1238`). Reject incompatible plugins under restrictions before invocation. Arbitrary Python plugins and storage engines still require trust or OS isolation.

## Semantics and rollout

A graph name need not denote its graph. Resolve GRAPH locally and use dataset membership, including empty graphs, for FROM and USING. Fail on missing sources unless retrieval is granted ([RDF 1.2 §4](https://www.w3.org/TR/rdf12-concepts/), [SPARQL 1.2 Query §13](https://www.w3.org/TR/sparql12-query/), [Update §4](https://www.w3.org/TR/sparql12-update/)). Fetch LOAD once, stage parsing, merge datasets without INTO and reject named graphs with INTO. Raise `AccessDenied` without format retries. Denied LOAD SILENT leaves the store unchanged by design. Failed SERVICE SILENT yields one empty mapping ([Update §3.1.4](https://www.w3.org/TR/sparql12-update/), [Federated Query](https://www.w3.org/TR/sparql12-federated-query/)).

The strongest objection is breaking ordinary linked-data applications, including redirects, custom openers and existing plugins. Ship opt-in sessions and diagnostics first, then switch defaults in v8 with an explicit legacy adapter for trusted workloads. Deprecate the global flag. Process-wide opener changes cannot isolate concurrent callers.

Extend `test/test_misc/test_security.py` and `test/test_sparql/test_service.py`. Count actual opens and connections for nested imports, redirect-to-loopback, empty graphs and denied LOAD. Require zero forbidden accesses, unchanged staged destinations, one authorized fetch across format guesses, and independent results when alternating lazy queries with opposite grants. Check both a preserved outer binding and a standalone empty mapping, since `rdflib/query.py:369–381` currently filters empty rows.
