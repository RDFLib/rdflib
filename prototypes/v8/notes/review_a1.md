# Test the boundaries before freezing v8

Keep the separation of graph views, membership and RDF identity. I would hold acceptance on four cases where independently plausible implementations can lose data or return different answers.

## 1. A denied request can expand a deletion

`20261207-sparql-processor.md` §Choose an executor before side effects requires zero denied requests. That check passes if a policy denial becomes an ordinary failed `SERVICE SILENT`. In `DELETE { ?s <urn:p> ?o } WHERE { ?s <urn:p> ?o . SERVICE SILENT <https://example.org/check> { ?s <urn:approved> true } }`, **every local match survives** the join with one empty mapping. This follows [Federated Query §2.3](https://www.w3.org/TR/sparql11-federated-query/) and the base tree’s `docs/security_considerations.md` §SPARQL SERVICE SILENT.

Treat lack of execution permission as a reason to decline the operation before evaluation. Carry that policy in the native request in `20261206-store-interface.md` §SPARQL 1.2 execution. Test denied local and delegated execution for zero outbound calls **and unchanged data**. Separately test an authorised service outage for standard SILENT behaviour.

## 2. Ordinary deletion can require a catalogue

`20261206-dataset-interface.md` §Working with graphs promises that clearing retains the slot. `20261206-store-interface.md` §Capabilities and failure behaviour allows direct insertion on stores that discard empty graphs. After that insertion, `g.remove(t)` of its last triple cannot deliver the promised result. A wildcard deletion might empty just one of several graphs after others have already changed.

Require retention for public deletions that might empty a named graph unless the backend can establish safely that none will empty. Decline before mutation when it cannot. Test a wildcard spanning a singleton and a two-triple graph. Assert both names survive success or all original quads survive rejection. Keep the separately specified SPARQL graph-management exception.

## 3. Exact scans can still produce incorrect joins

`20261207-term-persistence.md` §Identity and reconstruction recognises result-document scope. The Store’s §SPARQL 1.2 execution needs to apply that constraint to local fallback. Two remote scans can return the same label for different nodes, or different labels for one shared node. The base JSON reader constructs `BNode(d["value"])` directly (`rdflib/plugins/sparql/results/jsonresults.py:146–147`). [JSON Results §3.2.2](https://www.w3.org/TR/sparql11-results-json/) gives no cross-response identity guarantee.

Require stable backend identity across scans and bound lookups, evaluate within one result scope where sufficient, or decline. Test both label permutations in a two-pattern join. Verify that an emitted blank-node quad can be removed exactly before advertising Dataset read/write support.

## 4. Separate streaming writes from atomic operations

`20261207-graph-interface.md` §Keep operations within the selected graph allows a successful batch prefix. Store §Decision promises unsupported writes fail before starting. A generator can yield a valid triple followed by a perfectly legal directional term unsupported by the store. Specify preflight for known requirements, per-item checks for streaming imports, and staging or rollback for replacement and each [atomic SPARQL Update operation under §4.1.2](https://www.w3.org/TR/sparql11-update/). In particular, `set` must check backend support before removing old values (base `rdflib/graph.py:910–911`). Test that sequence through `add_many`, replacement and a multi-graph DELETE/INSERT. Only the stream may retain a prefix. Earlier caller edits must survive.

## Reduce the release surface

`20261207-version-support.md` §Proposed decision separates language and result profiles. Specify that an unconstrained, unversioned SELECT can return a directional binding intact, while strict unsupported execution fails before an update. Run the same prepared operation locally and remotely. Use the persistence proposal’s exact constructor and the public aliases from `20261207-rdf-term-model.md` §Public terms and positions throughout, including replacing deprecated `URIRef` in Store and Dataset sketches. Gate the rename, subclass ban, string changes and caches separately. None is required to demonstrate lexical fidelity, directional bindings or reopen correctness.
