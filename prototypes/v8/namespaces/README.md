# Parsed namespace bindings in RDFLib v8

[Open the walkthrough](walkthrough.html) to compare query results after importing two Turtle documents. The controls model the proposed policy. [The Python probe](probe.py) uses RDFLib's Turtle parser, Memory store, SPARQL translator and evaluator, and Turtle and RDF/XML writers. Run it from this prototype worktree.

```sh
PYTHONPATH=. .venv/bin/python prototypes/v8/namespaces/probe.py
```

A and B declare `ex` as `https://a.example/` and `https://b.example/`, respectively. Each gives its own `ex:item` a label equal to the document letter. Both import orders produce the same two triples. The query asks for the label of `ex:item` without declaring `ex`.

| Rule | A then B | B then A |
|---|---|---|
| Existing Memory behaviour | A | B |
| First declaration wins | A | B |
| Last declaration wins | B | A |
| Use only unambiguous hints | Explicit prefix required | Explicit prefix required |

## Proposed behaviour for review

Use a document's declarations to expand its own terms. After a successful parse, make a prefix available for later queries only when all imported declarations for that prefix agree, including redeclarations in a single document. Preserve other aliases. An ambiguous prefix drops out of the effective namespace listing. Resolve it when a caller supplies a binding or an inline SPARQL declaration. A prepared query retains the IRIs selected at preparation.

An explicit application binding wins over a document hint regardless of order. Only conflicting application bindings use the ADR's `on_conflict` options. A query's own declaration takes precedence for that query alone. The probe also tries one removal rule. Removing an active prefix forgets its prior hints so an older meaning cannot silently reappear. A later import may supply a new hint.

## Scope

The probe passed on the prototype branch, RDFLib 7.6.0 and the local v8 main checkout. It stages small documents and gives each writer a disposable graph to isolate generated labels. On 7.6.0 the pretty XML writer otherwise produced an unbound XML prefix, so the probe supplies the RDF namespace in that writer's snapshot. It also substitutes a query-local prefix map during preparation to allow aliases. This single-threaded experiment uses no preloaded namespace set. Persistent hints, shared Store views and streaming costs need separate review.
