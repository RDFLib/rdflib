# Store lifecycle and transactions in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 15 December 2026 for maintainer and plugin review.
    Examples describe the proposed v8 interface.

## Scope

A catalogue update adds a team member to a named graph and records the
publication status in the default graph. If validation fails, both changes
must disappear. A helper might already hold a graph for the team. Can it
use that graph inside the transaction? Can it close the shared connection?

Today [Graph forwards lifecycle calls](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/graph.py#L578-L610)
to its entire Store. Calling `close()` on a named graph can disconnect
its siblings. The [base Store](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/store.py#L503-L507)
accepts a rollback without undoing anything. An RDF4J repository
[transaction](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/contrib/rdf4j/client.py#L741-L857)
applies only to requests sent through its transaction object. Ordinary
[RDF4JStore writes](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/rdf4j.py#L122-L147)
continue to use the repository directly. That low-level client contract
remains unchanged.

## Specification

### Let the Store own the session

An open [Store](store.md) owns its backend session.
A Graph or Dataset constructed with that Store borrows it. Use a
backend's typed connection factory to acquire a usable session or
raise an exception. Opening existing storage is the default. Creation
requires explicit opt-in where supported. Never overwrite corrupt data
on open. Keep destruction a separate administrative operation.
Preserve `Graph()` and `Dataset()` for immediate in-memory use.

A Store context manages the lifetime of the session. On exit, abort any
unfinished work and release resources. Closing is idempotent and terminal.
It never commits. After close, data access through a dependent view fails.
Reconnecting creates a new session. Release partial acquisitions on error.
A plugin must document whether connecting checks a remote endpoint or
defers contact until first use.

### Pass a graph from the transaction

Use `ds.transaction()` when working with an existing Dataset. Assume
`ds` is an open, transaction-capable Dataset. The helper accepts an
ordinary Graph and needs no knowledge of transactions.

```python
from rdflib import Literal, Namespace

ex = Namespace("https://example.org/")
member = (ex.alice, ex.member, ex.team)
status = (ex.team, ex.status, Literal("ready"))


def add_member(team):
    team.add(member)


with ds.transaction() as tx:
    add_member(tx.get_or_create_graph(ex.team))
    tx.default_graph.add(status)

assert status in ds.default_graph
```

The returned Dataset uses a transaction-bound Store. It preserves the
original Dataset's query scope, base settings, effective namespace
preferences, access restrictions and wrappers. The original stays
available for reuse after a confirmed commit or rollback.

For callers starting with an open `store`, the underlying operation is
`store.transaction()`. It yields a Store view. The caller can construct
a Graph or a Dataset over that view. A newly constructed Dataset starts
with its own defaults.

```python
with store.transaction() as tx_store:
    work = Dataset(store=tx_store)
    add_member(work.get_or_create_graph(ex.team))
    work.default_graph.add(status)
```

These entry points use one backend transaction. The Dataset method
exists to carry the caller's configuration across the boundary.
Defer a Graph shortcut. A graph selects one set of triples and cannot
control a sibling's work.

### Protect existing references

While the transaction is active, reject reads and writes through the
original session before accessing the backend. The guard covers old
graphs, sibling views, Resources, Collections and callbacks using that
session. Independent sessions remain usable. For example, assume the
previous update has committed.

```python
team = ds.get_or_create_graph(ex.team)
second = (ex.bob, ex.member, ex.team)

try:
    with ds.transaction() as tx:
        tx.get_or_create_graph(ex.team).add(second)
        raise ValueError("validation failed")
except ValueError:
    pass

assert member in team
assert second not in team
```

Using `team.add(second)` inside the block would fail before writing.
If the error escapes, the scope aborts. Within the scope, acquire
Resources and Collections from the transaction's graphs as well.
A graph on the transaction view and one on the parent select distinct
[handles](graph.md#distinguish-a-handle-from-its-contents).
After exit, any graph, deferred result or cursor that still needs the
transaction fails on further data access. Materialized terms, triples
and rows remain usable.

Allow one active transaction per session. Reject nesting, use of a
transaction from another task or thread, and manual completion within
a managed block. Use separate sessions for concurrent transactions.

### Require explicit plugin support

- Advertise the capability for the configured session. Unsupported
  entry fails before the body runs. A legacy flag or a method named
  `commit` cannot establish the guarantee.
- Publish all supported RDF changes atomically across default and named
  graphs, including graph existence where supported. Reads see the
  transaction's own changes. Independent readers cannot see uncommitted
  changes. Document stronger isolation and durability separately.
- Route every operation through the bound Store, including counts,
  enumeration, bulk edits, parsers, native SPARQL and local evaluation.
  Decline any operation that would bypass the transaction. Preserve the
  guarantees of atomic operations such as
  [`Graph.set()`](store.md#atomic-value-replacement)
  even if the caller catches their errors and continues. An implementation
  may need a savepoint or staging to protect earlier edits.
- Keep automatic and imported prefix bindings local to the transaction
  when metadata cannot participate. Discard local caches on exit.
  Reject a request to persist a binding if it cannot be rolled back.
  External effects such as network requests and application callbacks
  lie outside the database guarantee.
- Commit once on normal exit. An escaping exception, including
  cancellation, aborts the transaction and propagates. An error caught
  inside the block does not itself request rollback. If rollback fails,
  preserve both errors and retire the session. Distinguish a rejected
  commit from an unknown outcome after communication failure. Retire an
  uncertain session and never replay the writes automatically.

### Compatibility

Deprecate Graph and Dataset forwarding of `open`, `close`, `destroy`,
`commit` and `rollback` in v8 for removal in v9. Preserve legacy
behaviour behind the adapter where safe, including owned plugin
cleanup and the meaning of pending batches. Warn at the caller.
Reject lifecycle control through borrowed views on the new interface
and any legacy call that would interfere with a managed transaction.

Classify [SPARQL buffering](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/sparqlstore.py#L765-L841)
as batching and [AuditableStore](https://github.com/RDFLib/rdflib/blob/ad1b500c/rdflib/plugins/stores/auditable.py#L186-L209)
as compensating undo. A read can flush a buffer and another reader can
observe an edit before undo. Neither provides the proposed isolation.
Ordinary streaming operations outside the block retain their existing
partial-write rules.

## Transaction experiment

In the design experiment, creating a fresh Dataset with default settings
changed an unqualified ASK about a named graph from true to false.
Automatic participation preserved the answer but left a cached prefix
after rollback. A fresh transaction-bound Dataset with inherited settings
preserved the answer and isolated the cache. Cache invalidation could
also fix that particular issue with automatic participation. Explicit
participation still makes the lifetime of a saved graph observable.

## Acceptance checks

1. Use two independent sessions. Verify exact graph names and quads before,
   during and after commit and abort. Mix default and named graph edits,
   failed parsing after the first write, pattern removal and native and
   fallback SPARQL. Test empty graphs where supported.
2. Exercise old and scoped views, helpers, delayed callbacks, unstarted
   and partly consumed results, nested scopes and concurrent tasks.
   Check query settings and prefix caches across success and failure.
3. Check unsupported entry, failed acquisition, double close, borrowed
   views and legacy warnings. A failed atomic operation caught inside
   the block must preserve earlier edits. Inject rollback failure and
   loss of the commit response. Verify both reported errors and the
   absence of automatic retries.

## Related architecture decisions

- [Compare graphs by the handles they represent](../../decisions/20261217-graph-identity.md)
- [Introduce a versioned Store interface](../../decisions/20261217-store-interface.md)
- [Make transaction participation explicit](../../decisions/20261217-transactions.md)
- [Guarantee atomic replacement](../../decisions/20261217-atomic-replacement.md)
