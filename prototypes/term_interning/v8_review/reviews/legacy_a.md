# Which of RDFLib’s three bases still earn their place?

At `3b32b155` (8.0.0a0), I would keep all three runtime classes, change how public APIs describe their inputs and outputs, and document their distinct jobs. The strongest candidate for eventual removal is `IdentifiedNode`. None of the three describes exactly the set of RDF terms. Module references are relative to `rdflib/` in this snapshot. Tests and docs use repository paths.

## Measured use

I walked the Python AST under `rdflib/`, counting each parameter, return or annotated assignment once per name mentioned, including quoted annotations. I separately counted `isinstance` calls mentioning the name in their second argument, including tuples. This excludes comments, imports and indirect use via aliases. There were 44 files with direct annotations and 13 with these checks.

| Name | Annotations (files) | Runtime checks (files) | Direct subclasses |
| --- | ---: | ---: | --- |
| Node | 88 (20) | 22 (8) | Graph, Identifier |
| Identifier | 131 (28) | 18 (4) | IdentifiedNode, Literal, Variable |
| IdentifiedNode | 34 (13) | 3 (3) | URIRef, BNode |

All three are in `term.__all__`. Only `Node` and `IdentifiedNode` also appear in the package’s top-level exports (`term.py:29–38`, `__init__.py:59–65,203`).

## What each base actually buys

**Node** is an open nominal gate with an abstract `n3()` method. Graph, including Dataset and QuotedGraph, is a non-string member. All three private triple-position aliases resolve to Node. Single and bulk insertion use assertions, which disappear under Python optimization. These checks establish neither legal RDF positions nor serializability. A structural protocol requiring just `n3()` would accept a Path. Today Graph evaluates paths as selectors and rejects them on normal insertion (`term.py:130–136`, `graph.py:323–369,431,612–637,683–689,3340–3350`, `paths.py:211–242`). Canonicalization also branches on Node before calling `n3()` (`compare.py:243–259`).

N3 depends on this breadth. The parser stores QuotedGraphs on both sides of implications and Variables in formulae. The serializer recursively processes Graph values. The formula-store test checks their actual types and retrieval, so narrowing Graph and Store to conventional RDF triples would break a tested feature. Generalized JSON-LD also deliberately emits blank-node predicates (`plugins/parsers/notation3.py:1872–1896,1968–1990`, `plugins/serializers/n3.py:41–51,80–104`, `test/test_graph/test_graph_formula.py:38–71`, `plugins/parsers/jsonld.py:471–489`).

**Identifier** implements a string-backed family. It supplies construction, exact-type lexical equality, string hashing, ordering and interpreted `eq/neq`. BNode directly calls its allocator. Literal specializes equality and hashing. A union cannot replace this implementation or serve as a subclassing base (`term.py:139–238,490,1327–1366,2402–2432`). InfixOWL uses it to distinguish single values from iterables. SPARQL algebra checks it before plain strings so variables, IRIs and literals serialize with their syntax (`extras/infixowl.py:483–491`, `plugins/sparql/algebra.py:1070–1109`).

**IdentifiedNode** groups the URIRef and BNode branches and shares pickle arguments and string conversion. Despite the class docstring, `IdentifiedNode("x")` is instantiable and `n3()` raises NotImplementedError. Graph preserves truthy instances before coercing strings to URIRef. RDF4J similarly treats these as scalar graph names before checking strings and iterables. Hextuples checks for a supplied default graph name (`term.py:241–260,434`, `graph.py:515–528`, `contrib/rdf4j/util.py:31–42`, `plugins/serializers/hext.py:184–208`). A concrete union is clearer for annotations, but rebinding the public class would lose direct subclasses and inherited behavior.

## Migration boundaries

* Store imports Graph’s triple aliases. Context objects are Graphs, while identifiers and callback graph names are distinct. Memory indexes hashable terms. The pickler registers concrete classes including Graph, QuotedGraph and Variable. BerkeleyDB indexes serialized bytes. Preserve class paths, reductions and stable keys, and test reading prior data. A base change alone need not change persisted bytes (`graph.py:2106`, `store.py:33–44,169–183,228–249,331–335`, `plugins/stores/memory.py:269–302`, `plugins/stores/berkeleydb.py:656–679`, `sink.py:78–86`).
* Separate [SPARQL pattern variables from bound RDF values](https://www.w3.org/TR/sparql11-query/#defn_SolutionMapping). FrozenBindings treats bare strings as variable names and blank nodes as lookup keys. ResultRow can yield None for missing bindings. IN checks Identifier before calling `eq`, while ordinary equality checks only Node, which does not guarantee `eq`. Adding a non-string term requires explicit comparison support (`plugins/sparql/sparql.py:174–186`, `query.py:106,144–154`, `plugins/sparql/operators.py:895–928,955–974`).
* Python’s exact-class ordering ranks BNode before Variable and gives unknown types zero. SPARQL’s independent key reverses those two and has no fallback. ORDER BY and MIN/MAX depend on it. Graph also implements its own comparisons. In the probe, both `URIRef("urn:x") > g` and `g > URIRef("urn:x")` were true. Test both paths and Literal’s special cases before extending either (`graph.py:814–828`, `term.py:188–214,1261–1278,2435–2440`, `plugins/sparql/evalutils.py:171–183`, `plugins/sparql/evaluate.py:567–591`, `plugins/sparql/aggregates.py:207–212`).

Publish position-specific aliases under `rdflib.typing` as anticipated by `docs/type_hints.md:19–29,48–54`. For [standard triples](https://www.w3.org/TR/rdf11-concepts/#section-triples), use URIRef or BNode for subjects, URIRef for predicates, and include Literal for objects. Keep separate broad storage and selection types. If adopting [RDF 1.2 triple terms](https://www.w3.org/TR/rdf12-concepts/#section-triples), give the immutable structural value a non-string Node implementation and extend the object union. Preserve N3 formula identity separately. The cost of retaining these bases is continued ambiguity, especially when annotations drift. Document each role, exercise the distinctions in type-checking fixtures, and only deprecate a base when its runtime clients have replacements.

I verified N3 round-tripping through in-memory storage, path rejection and the two ordering keys on CPython 3.14 using the clean snapshot with only the missing distribution version supplied from its pyproject. These were focused probes, not a suite run.
