# RDFLib 8 plugins

## Decision

Keep named, typed class lookup. Give applications an immutable registry they can supply to a graph or dataset. Separate selecting a provider from calling it. A parser writes into an existing graph, a serializer reads one, a store may outlive many graphs, and a query evaluator can decline one algebra node. A universal plugin lifecycle would hide these differences.

## Evidence

The baseline indexes eight entry-point groups by name and kind. It scans distributions during import, loads most classes lazily and silently overwrites collisions (`rdflib/plugin.py` lines 61–145, 171–196). Aliases matter. Tests require identical classes for three N-Quads names and round-trip a named graph (`test/test_misc/test_plugins.py` lines 136–158). [Oxrdflib’s packaging](https://github.com/oxigraph/oxrdflib/blob/main/pyproject.toml) registers store names differing only in case and separate parser and serializer aliases. Its [API](https://github.com/oxigraph/oxrdflib/blob/main/README.md) supports injecting an open store and bypassing Python when its codecs and store cooperate. Requiring every plugin to exchange Python triples individually would lose that optimization.

## Public and author APIs

Keep `Graph(store="Memory")`, direct store instances and `g.parse(format="ttl", ...)`. For isolation, use `r = Registry.builtins().with_plugin(Parser, "mine", MyParser)`, then `Dataset(registry=r)`. Derived graphs, nested parses, HTTP negotiation, query results and lazy evaluation inherit the same snapshot. Independent `Result.parse` accepts `registry=`. Ordinary callers get built-ins plus installed providers. Allow explicit discovery restricted by distribution. A registry controls selection. It cannot sandbox installed code or prevent indirect network access (see `docs/security_considerations.md`).

Keep `rdf.plugins.*` groups targeting classes and `r.get(name, kind) -> type[T]` for `kind: type[T]`. List provider, names and kind without importing implementations. Resolve once per snapshot, validate the class, cache it and construct fresh operation objects. Explicit replacements require `replace=True`. Built-ins retain priority. Conflicting third-party claims fail only on that lookup, naming both distributions and allowing explicit selection. Distinguish missing names from import, contract and execution errors. Only an unknown inferred format permits suffix fallback.

Maintain role-specific signatures, including `Parser().parse(source, graph, **options)` and `Serializer(graph).serialize(stream, **options)`. Let new query processors return `Result` directly. Adapt legacy processor mappings through the selected result class. Preserve store-first query/update and `use_store_provided=False` (`rdflib/graph.py` lines 1711–1793). Keep IRI functions and ordered evaluator callbacks separate within the snapshot. Order hooks by configured priority then name. Use an explicit decline sentinel before iteration, adapting legacy immediate `NotImplementedError`. Never retry a partially consumed generator or failed write (`rdflib/plugins/sparql/evaluate.py` lines 277–285).

## Standards pressure

Let authors supply optional `FormatInfo` with media types, suffixes and features to `with_plugin` or in distribution metadata. Prefer the explicit format, then HTTP type, then suffix, then the operation’s default. Preserve parameters alongside the normalized media type. Today URL handling strips them (`rdflib/parser.py` lines 572–602). [Turtle 1.2 §2.4](https://www.w3.org/TR/rdf12-turtle/) allows changing version hints within a document. Keep version processing inside codecs. Declare support for triple terms and directional literals separately per operation. Require affirmative support for explicitly requested features. Legacy writers with unknown support need a preflight check for new terms or an explicit opt-in, a real cost for remote and streaming data. [RDF 1.2 §1.5](https://www.w3.org/TR/rdf12-concepts/) distinguishes a triple term from an assertion. [SPARQL 1.2 §4.3](https://www.w3.org/TR/sparql12-query/) matches nested patterns. [JSON results §3.2.2](https://www.w3.org/TR/sparql12-results-json/) recursively encodes triples and preserves direction. All three contracts must share term identity.

## Objection, migration and rejection tests

Snapshot propagation is invasive. A global dictionary plus collision checks would be cheaper. The deciding case is concurrent applications assigning different meanings to the same name. First wrap existing registration, discovery and enumeration. Keep module helpers against a replaceable default, warn on implicit replacement and document that existing graphs retain their snapshot. Port the installed-package fixtures before changing evaluator loading. Oxrdflib currently pins RDFLib below 8, so coordinate a compatible release before claiming interoperability.

Reject the design if two concurrent datasets leak handlers through nested graphs or deferred rows, reversed distribution order changes resolution, listing imports a broken provider, or a store update runs twice. Round-trip an unasserted nested triple containing a directional literal through Turtle, storage, SELECT and JSON. Check direction, blank-node sharing and absence of the inner assertion. An unsupported codec must fail explicitly without silently discarding information.
