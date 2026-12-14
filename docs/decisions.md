# Decision Records

To ensure that significant changes to RDFLib are made with sufficient consultation, consideration and planning they should be preceded by a decision record that captures the particulars of the decision that lead to the change.

Decision records present the users and maintainers of RDFLib with an opportunity to review decisions before effort is expended to implement the decision in code, and it also makes it possible to review decisions without having to reconstruct them from the code changes that implement them.

Whether a change is significant is hard to measure objectively, but some characteristics that may indicate that a change is significant include:

* It will require changes to code that use RDFLib.
* It cannot be reversed without requiring changes to code that use RDFLib.
* It is onerous to reverse later.
* It increases the maintenance burden of RDFLib.
* It is very large.

Some of these characteristics are not binary but measured in degrees, so some discretion is required when determining if an architectural decision record is appropriate.

Decision records may also be used for changes that do not have any of the listed characteristics if a decision record would be otherwise helpful, for example to capture a decision to change the maintenance process of RDFLib.

Changes not preceded by decision records won't be rejected solely on this basis even if they are deemed significant, and decision records may also be created retrospectively for changes.

Decision records as described here are similar to the concept of [Architectural Decision Records](https://adr.github.io/), though it is slightly broader as it could include decisions which are not classified as architectural.

## Creating a decision record

Decision records should be added to the RDFLib repository in the `./docs/decisions/` directory with a name `{YYYYmmdd}-{title}.md`.

The content of the decision record should succinctly describe the context of the decision, the decision itself, and the status of the decision.

Decision records should preferably follow [Michael Nygard decision record template](https://github.com/joelparkerhenderson/architecture-decision-record/blob/main/templates/decision-record-template-by-michael-nygard/index.md) that he described in a [2011 article](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions.html) on documenting architecture decisions.

For questions about decision records please reach out to the RDFLib maintainers and community using the options given in [further_help_and_contact].

## RDFLib 8 reading order {#decisions-list}

**Short architectural overview**

[Public interface](decisions/20261207-public-api.md) → [RDF term model](decisions/20261207-rdf-term-model.md) → [Graph](decisions/20261207-graph-interface.md) → [Dataset](decisions/20261206-dataset-interface.md) → [Store](decisions/20261206-store-interface.md)

Read Dataset before Store to see which graph memberships callers can observe and change before considering how a backend implements those operations.

### 1. Scope of v8

- [The public interface of RDFLib](decisions/20261207-public-api.md) (proposed)
- [RDF and SPARQL version support in RDFLib 8](decisions/20261207-version-support.md) (proposed)

### 2. RDF terms and names

- [The RDF term model in RDFLib 8](decisions/20261207-rdf-term-model.md) (proposed)
- [Datatype interpretation and Python conversion in RDFLib 8](decisions/20261207-datatypes.md) (proposed)
- [Namespace bindings and prefixed names in RDFLib 8](decisions/20261207-namespaces.md) (proposed)

### 3. Working with RDF

- [The Graph interface in RDFLib 8](decisions/20261207-graph-interface.md) (proposed)
- [The Dataset interface in RDFLib 8](decisions/20261206-dataset-interface.md) (proposed)
- [The Collection interface in RDFLib 8](decisions/20261208-collection-interface.md) (proposed)
- [The Resource interface in RDFLib 8](decisions/20261208-resource-interface.md) (proposed)

### 4. Implementing storage

- [Plugin discovery and selection in RDFLib 8](decisions/20261207-plugin-architecture.md) (proposed)
- [A dataset-aware Store interface for RDFLib 8](decisions/20261206-store-interface.md) (proposed)
- [Store lifecycle and transactions in RDFLib 8](decisions/20261215-store-lifecycle-and-transactions.md) (proposed)
- [RDF term persistence and reconstruction in RDFLib 8](decisions/20261207-term-persistence.md) (proposed)

### 5. I/O and queries

- [Resource access in RDFLib 8](decisions/20261207-resource-access.md) (proposed)
- [Parsing and serializing RDF in RDFLib 8](decisions/20261207-rdf-io.md) (proposed)
- [The SPARQL processor in RDFLib 8](decisions/20261207-sparql-processor.md) (proposed)
- [SPARQL results in RDFLib 8](decisions/20261207-sparql-results.md) (proposed)

### 6. Upgrading

- [Compatibility and migration for RDFLib 8](decisions/20261207-v8-migration.md) (proposed)

## Historical decisions

- [Default branch](decisions/20220826-default_branch.md)
