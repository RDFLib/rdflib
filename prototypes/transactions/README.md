# Which writes participate in an RDFLib transaction?

Throwaway design experiment for RDFLib 8, 15 December 2026. Open
[the interactive comparison](demo.html) locally to try committing a
callback's write, using an old graph or writing after a scope has ended.
It illustrates the rules in the Python experiment. It runs offline.

From the root of this worktree, use Python 3.11 or newer.

```sh
uv run --locked python prototypes/transactions/experiment.py
```

The experiment prints observations and stops on an unexpected result.
To repeat the live checks, start a disposable server and pass its assigned
loopback port. The script creates three unique repositories. Use only a
throwaway container. The repositories disappear with it.

```sh
container=$(docker run -d --rm -p 127.0.0.1::8080 eclipse/rdf4j-workbench:5.2.2-jetty)
port=$(docker port "$container" 8080 | cut -d: -f2)
```

Once the server has started, run the experiment and stop that container.

```sh
uv run --locked --extra rdf4j python prototypes/transactions/experiment.py --port "$port"
docker stop "$container"
```

## Results

With CPython 3.15 and RDFLib at ad1b500c, all three variants passed the
same read and write exercises on a private copy of Memory and against a
local RDF4J 5.2.2 NativeStore with two independent clients. The observer
saw zero quads during insertion, zero after abort and four after commit.
A later failing N-Triples parse emitted one statement after a pattern
removal and graph deletion. Aborting restored the exact original quad
set and populated graph names. A simulated lost reply after a real
commit left the observer able to see the write. The writer closed
without retrying.

| Observation | A · explicit Store | B · automatic session | C · bound Dataset |
|---|---|---|---|
| Original graph, Resource and sibling callback inside scope | Blocked | Joined transaction | Blocked |
| Existing Collection in Memory | Blocked | Joined transaction | Blocked |
| Delayed graph write in Memory | Blocked | Published outside transaction | Blocked |
| Active triple iterator continued after exit | Blocked | Blocked | Blocked |
| Original default graph base preserved by example | No | Yes | Yes |
| ASK for Alice in union scope still true | No | Yes | Yes |
| Aborted prefix remained in original manager's cached split | No | Yes | No |

A constructs a fresh Dataset with default settings. Copying the original
settings by hand restores its behaviour. C does this once for the caller.
B would need cache invalidation or per-transaction namespace managers.
Its cache observation comes from main's current namespace implementation.
Existing helpers can work in C when handed a graph from the scoped Dataset.

Prefer C for callers with a configured Dataset and A for plugin authors
and callers starting with a Store. Both use the same explicit binding.

## Boundaries of the evidence

This is a synchronous experiment using main's Graph and Dataset internals.
The temporary Dataset subclass provides the proposed method spellings.
It uses main's default_union to exercise all_union. The remote adapter
uses RDFLib's client directly. It reads back complete small datasets,
sends the specific native ASK and INSERT in this file, and uses RDFLib
for fallback query evaluation. It supports only the ground data and
named graph removals needed here. Namespace edits are local to the scope.
The client may fetch repository namespaces with a read.

The Memory copy is a single-writer experiment. It exercises empty graphs,
blank-node lists, task and thread guards and simulated rollback failure.
Neither adapter is a production Store. Unstarted lazy results, concurrent
writers, open failures, savepoints, persistent prefix edits, true network
failure, durable recovery and broad SPARQL support remain unverified.
The prototype guards the tested borrowed views. A production design also
needs to guard every other route to the underlying handle.
