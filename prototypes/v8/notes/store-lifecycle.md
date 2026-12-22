# Who owns a Store, and which writes roll back?

RDFLib v8 design research, 14 December 2026. This note records evidence
and a proposed experiment. It makes no API decision. The code baseline
is [main at ad1b500c](https://github.com/RDFLib/rdflib/tree/ad1b500c).
The ADR comparison uses v8/adrs at 34076011.

## The decision that changes user code

Suppose a helper already has a graph called `team`. Its caller begins a
transaction on the same open Store. The helper calls `team.add(triple)`,
then the caller raises an exception. Three different behaviours are possible.

| Rule | What the helper observes | What the caller can rely on |
|---|---|---|
| Current RDF4J repository transaction | An ordinary graph write goes to the repository. Only commands sent through the transaction object participate. | Aborting the repository transaction cannot undo that separate write. |
| Explicit transaction view with a guard | The old graph raises before sending a write. Passing the helper a graph from the transaction succeeds. | The caller can see which graph was passed. The old graph works again after a definite outcome. |
| Automatic participation | The existing graph uses the active transaction on its session. | The helper works unchanged. Every other helper using this session may also join. |

The first row concerns the existing **client** API. The last two concern a
proposed **Store** API. Nothing in the proposal requires changing the
low-level client's behaviour. In both proposals, independent sessions can
work on the same repository. A transaction on one session has no authority
over writes issued by another.

## Evidence from RDFLib and plugins

[Graph lifecycle methods](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L578-L610)
forward open, close, destroy, commit and rollback to the whole Store.
Dataset currently inherits this behaviour. A spy on Memory recorded a
Store close from `ds.default_graph.close()`. With the standard bindings,
`ds.graph(name)` also triggered 29 calls to `bind` on a fresh Dataset.
These are potential metadata writes, depending on the plugin.
[Base Store](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/store.py#L503-L507)
provides inert commit and rollback methods.

| Implementation | Probe or source observation | Consequence |
|---|---|---|
| [Memory](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/memory.py) | A triple added through a named Graph remained after rollback. | Immediate edits. |
| [BerkeleyDB](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/berkeleydb.py#L86-L165) | With transaction support disabled in the plugin, the triple survived rollback, close and reopening the same directory. | Persistence alone gives no multi-call rollback. |
| [AuditableStore](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/auditable.py#L186-L209) | A Graph over the underlying Memory saw the insertion before commit. Rollback removed it again. | Compensating edits provide undo. Other readers can observe provisional changes. |
| [SPARQLUpdateStore](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/sparqlstore.py#L765-L841) | With autocommit off and default dirty-read settings, the number of outgoing updates after add, length and rollback was 0, 1, 1. The update transport and underlying read were stubbed. | Rollback discards pending requests. A read can already have flushed them. |
| [RDF4JStore](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/rdf4j.py#L119-L219) | Graph add used the statements endpoint. Graph commit and rollback issued no requests. Closing the graph closed the shared client. | The [client transaction](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/contrib/rdf4j/client.py#L741-L857) is a separate explicit object. |
| [GraphDB client](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/contrib/graphdb/client.py#L1110-L1124) | Its Repository subclasses RDF4J's Repository. An explicit successful transaction sent COMMIT. | This checkout has a GraphDB client and an RDF4J Store plugin. Counting GraphDB as a second transactional Store would overstate coverage. |
| [oxrdflib 0.5.0](https://pypi.org/project/oxrdflib/0.5.0/#files) | The triple survived rollback and reopening the on-disk store. See `oxrdflib/store.py` lines 37, 61–66 and 189–195. | Individual native operations can have stronger guarantees than a series of Graph calls. |
| [rdflib-sqlalchemy 0.5.4](https://pypi.org/project/rdflib-sqlalchemy/0.5.4/#files) | A second Store using the same SQLite file and store identifier saw the triple before Graph rollback. The triple survived rollback and reopening. See `store.py` lines 95 and 321–357. | The plugin declares `transaction_aware = True` and opens an engine transaction per write method. A later Graph rollback cannot reverse that completed transaction. |

The local probes used temporary storage, main on CPython 3.12 with
SQLAlchemy 1.4.54 and PyOxigraph 0.5.14, and CPython 3.14 with
berkeleydb 18.1.20 for BerkeleyDB. The persistence check used the same
named graph identifier before and after reopening. No remote service
was contacted for the HTTP tests. A mock verifies routing only. Server
isolation, persistence and failure recovery still need live tests.

In the mixed RDF4J example the HTTP trace was as follows.

1. POST to the repository's transactions collection acquired a transaction.
2. PUT to that transaction with action UPDATE carried the explicit update.
3. POST to the repository's statements endpoint carried the graph write.
4. DELETE on the transaction followed the escaping exception.

The separate routes are intentional. The original
[client PR](https://github.com/RDFLib/rdflib/pull/3306) and
[Store PR](https://github.com/RDFLib/rdflib/pull/3316) cover different
layers. A future adapter would have to route reads, writes, pattern
deletion and query execution through the same backend transaction.
The client's transaction delete takes RDF data, while Store remove
accepts a pattern. The client also suppresses rollback exceptions on
exceptional exit. Its context manager alone cannot convey cleanup failures.

## How much code relies on Graph lifecycle methods?

I reused the [73-distribution wheel sample](graph-operators.md#wheel-sample).
Python 3.14 parsed 2,886 of 2,888 Python files. Two SuRF files did not
parse. I scanned call expressions with attribute names open, close,
destroy, commit, rollback and transaction, then checked receivers and
surrounding code, including inherited calls. Of 658 candidate calls,
I identified 16 direct Graph-family sites in seven distributions.

| Distribution | Calls | Location in release |
|---|---|---|
| [BrickSchema 0.9.0](https://pypi.org/project/brickschema/0.9.0/#files) | 2 open | `persistent.py` 50 and 111, via super and self on graph subclasses |
| [Cognite NEAT 1.1.0](https://pypi.org/project/cognite-neat/1.1.0/#files) | 4 commit, 1 close | `_v0/core/_utils/rdf_.py` 252, 257, 281, 307, including batching, and `_v0/session/_base.py` 298 |
| [neurondm 0.1.10](https://pypi.org/project/neurondm/0.1.10/#files) | 1 commit | `build.py` 1077, through `graph.g` |
| [Ontospy 2.7](https://pypi.org/project/ontospy/2.7/#files) | 1 open | `tests/quick.py` 67, SPARQL example |
| [pyldapi 4.2](https://pypi.org/project/pyldapi/4.2/#files) | 1 destroy | `renderer.py` 433, after serialization |
| [SuRF 1.1.9](https://pypi.org/project/surf/1.1.9/#files) | 3 commit, 2 close | `plugin/rdflib/writer.py` 81, 92, 101, 151 and `reader.py` 92. Both close sites pass the pending-commit option. |
| [Tripper 0.5.6](https://pypi.org/project/tripper/0.5.6/#files) | 1 close | `backends/rdflib.py` 129 |

The totals are eight commits, four closes, three opens, one destroy and
zero identified Graph rollbacks. This is a lower bound on source usage
in a purposive sample that includes examples, tests and older code.
It excludes calls on the Store itself, dynamic calls and unrelated
database connections. It cannot measure execution frequency.
RDFLib's own [rdfpipe](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/tools/rdfpipe.py#L31-L62)
opens a plugin and calls Store rollback after processing. Check whether
the tool should use temporary storage or an explicit abortable transaction.

## Precedents

| Library | Which operations participate? | Implication for RDFLib |
|---|---|---|
| [Apache Jena](https://jena.apache.org/documentation/txn/transactions_api.html) | One active transaction per Dataset per thread. | Existing views are convenient. Thread affinity would need separate treatment for Python tasks. |
| [Eclipse RDF4J](https://rdf4j.org/documentation/programming/repository/#transactions) | A RepositoryConnection can have one active transaction. Closing it rolls back unfinished work. | A session is a natural boundary. A single repository can have several connections. |
| [PyOxigraph](https://pyoxigraph.readthedocs.io/en/stable/store.html) | Individual extend, load and update calls are atomic. The installed 0.5.14 Python Store exposes no general transaction method. [Rust Oxigraph](https://docs.rs/oxigraph/latest/oxigraph/store/struct.Store.html#method.start_transaction) exposes a transaction handle. | Advertise the guarantees available through the binding actually used. |
| [SQLAlchemy Core](https://docs.sqlalchemy.org/en/20/core/connections.html#sqlalchemy.engine.Engine.begin) | Engine.begin yields a Connection. Work sent through it shares one transaction. | Passing a bound Store makes participation explicit in the same way. An Engine can also serve unrelated connections. |
| [Python sqlite3](https://docs.python.org/3/library/sqlite3.html#how-to-use-the-connection-context-manager) | Context exit handles an active transaction when applicable. It leaves the connection open. | Users need to know whether a context closes resources or finishes a transaction. |
| [Django](https://docs.djangoproject.com/en/6.0/topics/db/transactions/#controlling-transactions-explicitly) | atomic selects a database connection by alias. Inner scopes normally use savepoints. | Implicit participation can be ergonomic. Savepoints require additional backend support. |

[SPARQL Update §2.2](https://www.w3.org/TR/sparql11-update/#updateServices)
recommends atomic handling of a request. The
[SPARQL Protocol](https://www.w3.org/TR/sparql11-protocol/) supplies
no portable transaction spanning multiple HTTP requests. A generic
update buffer cannot promise rollback after publishing a batch.

## Six blind reviews

Three Astra and three Sol reviewers at extra-high reasoning received the
same prompt in fresh contexts. They were asked to design Store lifecycle
and transactions from first principles using main and primary sources.
The brief excluded ADRs, other worktrees, earlier notes, discussion and
other reviews. None was given the candidate designs.

| Reviewer | Participation | Distinctive recommendation |
|---|---|---|
| Astra 1 | Explicit Store view | Preserve ownership for legacy graphs that create their own plugin. Audit rdfpipe. |
| Astra 2 | Existing graphs join the active session | Reject competing tasks. Allow a deliberate rollback-only outcome. |
| Astra 3 | Explicit Store view | Guard parent writes. Delay committed-change notifications. |
| Sol 1 | Explicit Store view | Cover graph existence and include legacy status-code translation. |
| Sol 2 | Explicit Store view | Consider read-only blocks. Test pattern deletion and cleanup errors. |
| Sol 3 | Explicit Store view | Keep independently opened sessions usable. Avoid replay after a lost acknowledgement. |

All six put resource ownership on the open Store, left ordinary in-memory
construction simple and separated closing from finishing a transaction.
All wanted unsupported transactions to fail before user code runs.
The five explicit-view proposals all guard at least parent writes.
There was no consensus requirement for Graph or Dataset shortcuts.

## What to prototype next

The Store ADR already permits optional transaction support and requires
all views and local evaluation to preserve the bound Store. The Graph ADR
leaves ownership open. The design question is what an existing graph
may do while that Store has an active transaction.

1. Run the same helper on an old graph and a newly acquired graph in
   both designs. Include a sibling graph, callback and independent
   observer. Measure required changes to existing helpers and whether any
   write escapes or joins unexpectedly. Start with one transaction per
   handle and reject nesting. In the explicit variant guard parent reads
   as well as writes so validation cannot silently see stale data.
2. Compare constructing a Dataset over a transaction-bound Store with a
   convenience scope on an existing Dataset. Preserve namespace preferences,
   graph selection, wrappers and query configuration. Defer a Graph
   shortcut until a real single-graph example demonstrates the need.
3. Use a fault-injecting test Store, then a live RDF4J repository with two
   connections. Verify read-your-writes and no dirty reads. Mix default
   and named writes, streaming parse failure, pattern removal, counts,
   graph enumeration and both native and fallback SPARQL. Compare exact
   quads and graph names after success and failure. Keep automatic prefix
   bindings local when persisted metadata cannot participate.
4. Verify that a failed atomic replacement preserves earlier caller edits
   or refuses the operation before mutation. Exercise a lost commit reply,
   failed rollback, early callback failure, expired graph views and live
   result iterators. Preserve materialized values. Never replay an
   uncertain commit. Closing a borrowed graph must leave siblings usable.
5. Exercise migration separately. Preserve legacy semantics where safe
   behind v8 warnings for v9 removal. Avoid silently changing an old
   commit used for batching into a new transaction. Keep undo and flushing
   distinct. Require opt-in and contract tests from each transaction plugin.

The first decision should depend on how clearly an application can tell
which writes will roll back, especially when it passes a graph into an
existing helper. An implementation that can silently publish a write
through the same Store during a purported atomic block fails that test.
