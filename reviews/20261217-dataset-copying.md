# Copying and combining RDFLib datasets

17 December 2026 · Evidence for D3 and D4 of the [Dataset review](../docs/design/v8/dataset.md).

**20 December 2026.** The [v8 design specification](../docs/design/v8/dataset.md#copying-and-quad-operators)
now records the agreed approach. A copy preserves empty graph declarations.
Operators combine quads and in-place operations retain the destination's
existing names. The options below document the earlier review.

**A copy must retain more than the quads.** Consider a dataset with one
registered empty graph and a dataset with no named graphs. Both have
length zero and yield the same quads. A client can distinguish them by
asking whether the name exists. This gives us a simple test for every
proposed operation.

## Recommendations for review

1. **Independent copy.** All six reviewers would offer `ds.copy()`.
   Materialise an editable in-memory dataset with every asserted quad and
   graph declaration. Preserve existing RDF terms and sharing, including
   nested terms. Copy effective namespace preferences and hints, base and
   query scope independently. Never acquire a second connection, commit
   or change the source. Decide separately how Python's copy protocol
   should behave when the source is a large remote dataset.
2. **Addition into an existing destination.** Compare a named
   `dest.add_dataset(source)` with a dataset-aware `dest += source`.
   The former lets `+=` keep consuming statements uniformly. The latter
   preserves empty names automatically when the right operand is a
   Dataset, but then `dest += source` differs from `dest += iter(source)`.
   Keep the destination's settings and transaction ownership in either case.
3. **Exact combination.** Preserve the tested `+` and `+=` workflows and
   investigate `|` for union and `-` for difference. Compare by exact
   memberships, independent of SPARQL read scope. There is less evidence
   for intersection, symmetric difference and their augmented forms.
   A migration plan needs to account for existing callers even where the
   operation was inherited. Avoid silently changing rebinding into
   persistent writes.
4. **Independent sources.** Decide whether to offer an explicit fresh
   blank-node option on import or a separate standards-based merge.
   Freshening while retaining empty graph names would be a useful RDFLib
   extension. The draft merge algorithm alone cannot promise that.

### One example that separates the choices

Suppose A and B both declare `:empty` and `:people`. A contains only
`:alice :age 30` in `:people` and B only `:bob :age 40` there. Their
default graphs are empty.

| Operation | Quads | Named graphs |
|---|---|---|
| Exact union | Both memberships | `:people` and `:empty` |
| A minus B under SPARQL Dataset-DIFF | Alice's membership | `:people` and `:empty` |
| A minus A under the same rule | None | Both names, now empty |
| Intersection by common names and common quads | None | Both names |
| Intersection rebuilt only from surviving quads | None | No names |

The last two are library choices. Even a difference retaining all left
names cannot say whether a graph was dropped. An exact change report
needs graph creations and removals as well as quad additions and removals.

Now suppose two inputs each contain an RDFLib blank node with the same
identifier. Exact union treats them as the same term. An import from
independent publishers may need two distinct nodes. Remap each incoming
node once across graph names, triples, nested terms and batches. Repeating
a fresh import can add new data each time. For a test, construct matching
terms directly. Two parsers can already allocate distinct nodes for the
same document-local spelling.

## What a dataset copy preserves

The RDF 1.2 sources below are Candidate Recommendation Drafts. The SPARQL 1.2 sources are Working Drafts. They describe data and query or update behaviour. Python object ownership, copying namespace bindings, choosing a store and exposing mutable views remain library decisions.

- [RDF 1.2 Concepts §§4–4.1](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/#section-dataset) gives every dataset one unnamed, possibly empty default graph. Each named graph has a unique IRI or blank node as its name. Empty named graphs count in dataset comparison, although some implementations lose them. A stream of quads alone cannot distinguish an empty named graph from an absent one.
- [RDF 1.2 Concepts §§3.7 and 4.1](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/#section-dataset) uses a single blank node mapping across the dataset, including graph names and terms inside triple terms. If a copy assigns fresh nodes, it must reuse each replacement everywhere to remain isomorphic. Comparing graphs independently can miss broken links.
- [RDF 1.2 Semantics §4.1](https://www.w3.org/TR/2026/CRD-rdf12-semantics-20261210/) says graph union preserves shared blank nodes. Graph merge first separates nodes shared between input graphs. Matching labels in independent documents alone imply no sharing. [Dataset merge in §10](https://www.w3.org/TR/2026/CRD-rdf12-semantics-20261210/) separates nodes **between datasets**, preserving sharing within each input, then groups triples by default or graph name. A graph with no triples contributes no labelled triple, so this procedure alone gives no guarantee of preserving that name.
- [SPARQL 1.2 Update §§4.2.1–2](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/) defines dataset union and difference graph by graph, matching defaults and equal names. Union retains both sets of names. Difference retains the left names, even if subtraction empties a graph. The definitions use IRI names. Apply the same rule to blank-node names in RDFLib and test them explicitly.
- [SPARQL 1.2 Query §§13–13.3](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/#rdfDataset) starts matching in the default graph. `GRAPH` switches to named graphs. Multiple `FROM` clauses form a default graph by RDF merge. With `FROM NAMED` alone the default is empty. The choice of a union for matching must never affect copying the stored graphs.

## Transfers within one SPARQL graph store

| Operation | Effect on distinct source and destination |
| --- | --- |
| [COPY §3.2.3](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#copy) | Replace destination contents and retain the source. |
| [ADD §3.2.5](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#add) | Insert source triples and retain existing destination triples and the source. |
| [MOVE §3.2.4](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#move) | Replace destination contents, then drop the source. A default source becomes empty. |
| [CLEAR §3.1.5](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#clear) | Remove triples. The store may discard empty graphs. |
| [DROP §3.2.2](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#drop) | Remove the named graph itself. Dropping the default clears it. |

[Update §§3.2.3–5](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/#copy) addresses an IRI or `DEFAULT` for each endpoint. A self-transfer leaves data unchanged. Transfers create missing destinations subject to empty graph support. A missing source may cause failure, and `SILENT` reports success. Check for self-transfer and missing sources before clearing. An existing empty source replaces destination contents with nothing under COPY or MOVE.

[Update §§4.2.3–4, 4.3.4 and 4.5](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/) explains why these transfers preserve existing blank nodes. Their insert patterns copy bound variables. Fresh nodes arise from blank nodes written into templates or from loading external data. [§4.1.2](https://www.w3.org/TR/2026/WD-sparql12-update-20261125/) defines atomic update operations. A Python loop over arbitrary stores needs its own failure contract.

## Library precedents and their limits

### What changes when the input is a dataset?

The following comparison uses the published sources for Jena 6.0.0,
RDF4J 5.2.0 and N3.js 2.0.1. These are source and upstream test observations.
No candidate RDFLib implementation or cross-library benchmark was run.

#### Copying and blank-node identity

All three libraries separate parsing new documents from adding existing
terms. Two documents can both spell a node `_:x` without implying that
they describe the same thing. Once an application has constructed two
equal blank-node terms, ordinary bulk addition can combine their facts.

- Jena's [default parser policy](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/riot/system/SyntaxLabels.java#L49-L52) scopes labels to the document.
  [DatasetGraph.addAll](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraph.java#L102-L105) passes existing quads to the destination.
  [cloneStructure](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraphFactory.java#L103-L114) enumerates names but links the existing
  graphs. Editing a linked graph can change the source.
- RDF4J's Rio parser [defaults to fresh identifiers](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/rio/api/src/main/java/org/eclipse/rdf4j/rio/helpers/BasicParserSettings.java#L152-L160) and
  [prefixes supplied labels](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/rio/api/src/main/java/org/eclipse/rdf4j/rio/helpers/AbstractRDFParser.java#L393-L418). A
  [LinkedHashModel copy](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/LinkedHashModel.java#L67-L75) takes namespaces and statements from
  another Model. The collection overload takes statements alone. Insertion
  [reuses the terms and context](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/AbstractModel.java#L41-L44).
- N3.js [prefixes labels during parsing](https://github.com/rdfjs/N3.js/blob/v2.0.1/README.md#L152-L158).
  [Constructing a Store from another Store](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L159-L179) copies quads.
  The [entity index](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L126-L135) keys a blank node by its
  [term value](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3DataFactory.js#L273-L280). Passing two already constructed blank nodes
  with equal values therefore identifies them, even across separate stores.

**Implication for RDFLib.** Preserve terms in an independent copy and in
ordinary addition. Reserve a fresh mapping for an explicit independent
import. Keep one mapping per input, including graph names and nested terms.
A copy of an in-memory dataset should remain editable after closing its
source.

#### Whole dataset versus iterable

Take a source containing only `:pending {}`. It has a name and zero quads.

| API | What reaches an initially empty destination? |
|---|---|
| Jena [DatasetGraph.addAll](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraph.java#L102-L105) | No quads and no declaration. Even a source that exposes `:pending` contributes nothing through `find()`. |
| RDF4J [Model.addAll](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/AbstractModel.java#L125-L138) | No statements. [Model.contexts()](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model-api/src/main/java/org/eclipse/rdf4j/model/Model.java#L257-L263) derives names from statements. |
| N3.js [Store.addAll](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L863-L880) | No quads. A shared index enables a fast path, but the [last removal deletes the graph index](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L436-L445). |

Jena makes the distinction observable. [DatasetGraphMap](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraphMap.java#L109-L132)
hides empty graphs, while [DatasetGraphMapLink](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraphMapLink.java#L169-L187) lists
registered keys. The [interface](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraph.java#L64-L73) leaves the choice to the
implementation. RDF4J offers a precedent for richer inputs carrying extra
information. [RepositoryConnection.add](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/repository/api/src/main/java/org/eclipse/rdf4j/repository/RepositoryConnection.java#L939-L953) can import missing
namespace bindings from a namespace-aware iterable. That example concerns
namespace metadata. It gives no guarantee about empty graph declarations.

**Implication for RDFLib.** Keep `+=` consistent with `add_many` for
statement streams. Prefer an explicit `add_dataset(source)` for full
transfer. In this example, `dest += source` and `dest += iter(source)`
would both leave the destination empty. Only the whole-dataset method
would register `:pending`. It would retain the destination's configuration
and report an unsupported transfer if an observable name cannot survive.

There is a cost to this choice. If `a + b` preserves names, `a += b`
can lose an empty declaration that `a = a + b` would keep. The alternative
is to give `+=` whole-dataset semantics for Dataset operands and use
`a += b.quads()` for explicit statement transfer. Compare these two
expectations before selecting the v8 spelling.

#### Set operations and graph declarations

- Jena's [Model operations](https://github.com/apache/jena/blob/jena-6.0.0/jena-core/src/main/java/org/apache/jena/rdf/model/Model.java#L831-L867) return independent graphs.
  Its [DatasetGraph union view](https://github.com/apache/jena/blob/jena-6.0.0/jena-arq/src/main/java/org/apache/jena/sparql/core/DatasetGraph.java#L57-L62) combines named graphs into one
  graph. Neither operation specifies the names in a dataset intersection.
- RDF4J's [removeAll](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/AbstractModel.java#L67-L94) and [retainAll](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/AbstractModel.java#L140-L156) mutate a
  statement set. [Membership includes the context](https://github.com/eclipse-rdf4j/rdf4j/blob/5.2.0/core/model/src/main/java/org/eclipse/rdf4j/model/impl/AbstractModel.java#L179-L187). Copy the
  Model first to isolate edits.
- N3.js returns new stores from [union](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L1068-L1078),
  [intersection](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L980-L1004) and [difference](https://github.com/rdfjs/N3.js/blob/v2.0.1/src/N3Store.js#L932-L953).
  Its [fixtures](https://github.com/rdfjs/N3.js/blob/v2.0.1/test/N3Store-test.js#L2128-L2145) and [intersection tests](https://github.com/rdfjs/N3.js/blob/v2.0.1/test/N3Store-test.js#L2251-L2279)
  distinguish the same triple in different graphs and check both operand
  orders. There is no independent set of names in the result.

**Implication for RDFLib.** Use exact quad membership for data and a
separate rule for names. SPARQL Update provides precedents for union
and difference. If intersection is retained, keeping common names even
when their triples are disjoint preserves `a & a` for empty-only datasets.
For symmetric difference, deriving it as `(a - b) | (b - a)` retains all
names, even in `a ^ a`. That consequence deserves explicit review before
committing to the operator.

### Other reference points

- [Jena DatasetGraph](https://jena.apache.org/documentation/javadoc/arq/org.apache.jena.arq/org/apache/jena/sparql/core/DatasetGraph.html) replaces graph contents via `addGraph`, leaves empty graph existence to the implementation and offers a read-only union of named graphs. [DatasetGraphFactory](https://jena.apache.org/documentation/javadoc/arq/org.apache.jena.arq/org/apache/jena/sparql/core/DatasetGraphFactory.html) documents model copying for `create()` and graph references for `createGeneral()`. Replacement alone says little about later aliasing.
- [RDF4J Model](https://rdf4j.org/javadoc/latest/org/eclipse/rdf4j/model/Model.html) exposes a live, writable `filter` view and derives contexts from statements. [RepositoryConnection](https://rdf4j.org/javadoc/latest/org/eclipse/rdf4j/repository/RepositoryConnection.html) preserves a statement’s context on insertion unless overridden. Omitted read contexts match all, while an explicit null context matches only statements without a context.
- [PyOxigraph Dataset](https://pyoxigraph.readthedocs.io/en/stable/model.html#pyoxigraph.Dataset) accepts quads. [Store.clear_graph](https://pyoxigraph.readthedocs.io/en/stable/store.html#pyoxigraph.Store.clear_graph) retains a name and [remove_graph](https://pyoxigraph.readthedocs.io/en/stable/store.html#pyoxigraph.Store.remove_graph) removes it or clears the default. [Pattern matching](https://pyoxigraph.readthedocs.io/en/stable/store.html#pyoxigraph.Store.quads_for_pattern) distinguishes `None` for all from `DefaultGraph()`. [Query](https://pyoxigraph.readthedocs.io/en/stable/store.html#pyoxigraph.Store.query) offers an opt-in union of all graphs.
- [RDF/JS Dataset 1.0](https://rdf.js.org/dataset-spec/) defines `DatasetCore` as a quad set. `match` returns a new dataset. The experimental extended interface distinguishes mutating `addAll` from allocating `union`, and specifies blank node normalization for `equals` and `contains`. Quad operations alone cannot carry empty graph names.

## Current RDFLib behaviour

Inspected the Python library, examples and tests at local `main`
[ad1b500c](https://github.com/RDFLib/rdflib/tree/ad1b500ccd90af41fd27d2dcbc6e362c4f8a4e6f).
These observations come from the existing Memory implementation. The
design branch has an older implementation, so the commit matters.

- [Dataset reduction and addition](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L2767-L2785).
  `copy.copy(ds)` shares the Store. `copy.deepcopy(ds)` happened to give
  a different Memory store. Neither retained the supplied default graph
  base in this check. A Python object copy gives no portable assurance
  about a backing database.
- [Inherited operators](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L844-L895).
  `+`, `|` and `+=` all omitted an empty named graph in the input.
  `b |= a` rebound `b` and left another reference to its old dataset
  unchanged. An in-place implementation could write through that alias.
- [Membership and default scope](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L2251-L2256).
  The example below reproduces asymmetric intersection. With the union
  flag off, both intersections were empty. With it on, `a & b` produced
  the default membership and `b & a` produced nothing. The two datasets
  have no quad in common under either setting.

```python
from rdflib import Dataset, Namespace

ex = Namespace("https://example.org/")
t = (ex.s, ex.p, ex.o)
a = Dataset(default_union=True)
b = Dataset()
a.add((*t, ex.named))
b.add(t)
assert len(a & b) == 1
assert len(b & a) == 0
```

[Dataset.graphs()](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L2905-L2913)
can register a missing default graph on a read. Avoid that path when
copying from a read-only source.

## Evidence of use

- [RDFLib's addition test](https://github.com/RDFLib/rdflib/blob/ad1b500c/test/test_dataset/test_dataset_add.py#L156-L224)
  uses `ds += ds2 + ds3` and checks the default and named graphs.
  [RDF Patch](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/serializers/patch.py#L92-L104)
  computes both directions of Dataset subtraction. It also calls
  `contexts()`, which needs migration under D6. Its false-valued target
  check warrants an empty-target test.
- [Issue #3363](https://github.com/RDFLib/rdflib/issues/3363) reports
  slow Dataset subtraction and shows an application computing both
  differences with Python sets of quads. This supports a need for
  differences. The timings are the reporter's and the workaround
  cannot track empty declarations.
- [pySHACL 0.40.2](https://pypi.org/project/pyshacl/0.40.2/#files),
  `pyshacl/rdfutil/clone.py` lines 16–99, copies into a new or supplied
  dataset, handles the default separately and transfers bindings.
  Its `mix_datasets` also mixes extra data into multiple base graphs,
  a different requirement from matching graph names.
- [OntoEnv 0.7.0](https://pypi.org/project/ontoenv/0.7.0/#files),
  `ontoenv/rdflib_store.py` lines 106–116, copies named views and prefixes,
  deliberately skipping the default. An independent complete copy would
  still leave a use for this selection.
- [OpenCitations Meta 3.0.0](https://pypi.org/project/oc-meta/3.0.0/#files),
  `oc_meta/run/migration/rdf_from_export.py` lines 51–69 and 127–143,
  parses independent files into datasets and combines them with `+=`.
  [OpenCitations OCDM 11.0.22](https://pypi.org/project/oc-ocdm/11.0.22/#files)
  uses `Dataset.addN` for quad batches in `oc_ocdm/storer.py` lines 84–85.
- [BrickSchema 0.9.0](https://pypi.org/project/brickschema/0.9.0/#files),
  `brickschema/persistent.py` lines 345–352, builds a Dataset snapshot
  with `addN` over selected quads from a ConjunctiveGraph. This is
  statement transfer with explicit graph identifiers.

**Method and limits.** Scanned 566 RDFLib Python files and 4,457 Python
files in 95 cached public wheels, including packaged tests. Verified
the wheel hashes against cached PyPI metadata. Of the 705 parsed files
directly importing RDFLib across 73 distributions, 129 in 32 distributions
mentioned Dataset or ConjunctiveGraph. One candidate file in surf 1.1.9
could not be parsed. Searched Python syntax trees for constructors,
annotations, likely operator operands, copying helpers, quad iteration,
bulk addition and graph enumeration. Also inspected serialization and
parsing call sites and traced candidate types manually. Most apparent
operator hits were unrelated values or Graph operations. I found no
confirmed downstream use of `copy.copy` or `copy.deepcopy` on an RDFLib
Dataset, or a dependency on Dataset intersection or symmetric difference.
Aliases, wrappers, generated code, unpublished callers and projects outside
this convenience sample can all escape detection. These counts describe
the sample. They cannot establish usage frequency.

The search also covered serialization followed by parsing. It found
format conversions and application exports. I could not establish
a dependency on that pattern for a lossless whole-dataset clone.

## Independent reviewers

Three Astra 6.3 and three Sol 6.2 reviewers ran at extra-high reasoning
effort with separate fresh contexts. Each received the same task, an
export of tracked files at `ad1b500c` and instructions to avoid other
reviews, branches and proposals. They could consult independent public
sources. One Sol reviewer reported an initial read in the default working
directory, discarded it and repeated the read in the snapshot. The default
working directory was also on `ad1b500c`. The reviewers share model families
and sources, so agreement is qualitative evidence.

| Reviewer | Combining datasets | Other operations |
|---|---|---|
| Astra 1 | Named union, merge and destination-side addition | Keep exact operators with explicit rules for names |
| Astra 2 | Union operators, `+=` and a separate merge | Keep difference, intersection and symmetric difference with graph names |
| Astra 3 | Union operators and `add_dataset` with a fresh-node option | Keep other operators with graph names |
| Sol 1 | `add_dataset` with a blank-node policy | Deprecate inherited arithmetic through a migration period |
| Sol 2 | Named union, union operators and `add_dataset` | Retain other binary operations over quads, deriving names from surviving quads |
| Sol 3 | Named union and `add_dataset` | Correct or deprecate inherited operators, defer additional named methods |

All six proposed independent in-memory `copy()` preserving terms, empty
names, namespace bindings, default base and query settings. Five proposed
`add_dataset`. Three proposed a named `union`. Three Astra reviewers
supported aligning `copy.copy` with `ds.copy()`. Two Sol reviewers
explicitly cautioned against changing the cost and ownership of Python
shallow copying. No reviewer proposed using a query union as a source of
stored memberships.

## Risks to check after design review

- Test the same triple in default and named slots under each query scope,
  lexical variants of the same value, and the old default IRI as a name.
- Compare names and quads separately. Test an empty-only source, aliases
  sharing one Store, self-subtraction and independent edits to a copy.
- Separate ordinary transfers from fresh imports. Test blank nodes as
  graph names and nested terms, retries, and repeated input occurrences.
- Require a source that can supply exact graph memberships and stable
  blank-node identity. [SPARQL results](https://www.w3.org/TR/sparql12-query/#blankNodes)
  can scope blank-node labels to one response. Multiple independent
  requests may lose shared identities. Report a known inability to
  preserve empty graphs or term identity before attempting a write.
- Compare in-memory, persistent and remote costs. Check read-only
  sources, bounded batches, reopening, failure midway and caller-owned
  transactions. No measurements of candidate v8 implementations have
  been made.

## Related compatibility work

[PR #3853](https://github.com/RDFLib/rdflib/pull/3853) covers initial
namespace bindings. [PR #3742](https://github.com/RDFLib/rdflib/pull/3742)
removed an implicit prefix on graph creation. The v8 design makes shared
preferences explicit without inheritance. [PR #3060](https://github.com/RDFLib/rdflib/pull/3060)
also proposes separating Dataset from Graph.
[PR #3773](https://github.com/RDFLib/rdflib/pull/3773),
[PR #3774](https://github.com/RDFLib/rdflib/pull/3774) and
[PR #3776](https://github.com/RDFLib/rdflib/pull/3776) address the three
already deprecated Dataset members individually.

For `get_context`, the [current implementation](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L2430-L2447)
returns a graph without registering an absent name on Memory until a write.
[pySHACL 0.40.2](https://pypi.org/project/pyshacl/0.40.2/#files),
`pyshacl/extras/js/rules.py` lines 78–88, obtains this handle and adds
triples. This is one migration case. It does not establish that all
callers want to create the graph on lookup.
