# Decision records

A decision record explains why RDFLib chose a particular direction and
which trade-offs maintainers and users should expect. Use one record per
significant choice. Decisions about project practices can also merit a record.

## Choosing a document

- **Decision record** — Capture a choice that affects callers, crosses
  components, adds substantial maintenance work or would be expensive to
  reverse. For example, explain [why Dataset has its own interface](decisions/20261217-graph-and-dataset.md).
- **Design specification** — Define the proposed behaviour, examples,
  constraints, open questions and acceptance checks for an area of work.
  The [Dataset specification](design/v8/dataset.md) defines the effect of
  each quad pattern. Revise it as review and implementation progress.
- **Migration guide** — Show how to audit existing code and stored data.
  Keep [proposed migrations](migration/v8.md) distinct from the
  [upgrade guide for implemented changes](upgrade7to8.md).
- **Reference and guides** — Document the supported API and teach callers
  how to use it. Keep these in step with the implementation.

## Creating a decision record

Propose a record for community and maintainer review before committing
substantial implementation effort where practical. Use judgement. A
missing record alone is never grounds to reject a change. Retrospective
records are welcome.

Create `docs/decisions/{YYYYmmdd}-{title}.md` and link it from this index.
State the status and date, context, decision, alternatives and consequences.
Link to the relevant specifications for detailed behaviour. See
[Michael Nygard’s article](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions.html)
and the [decision record template](https://github.com/joelparkerhenderson/architecture-decision-record/blob/main/templates/decision-record-template-by-michael-nygard/index.md).

Mark a proposal accepted when agreed. Preserve the rationale of accepted
records. If the choice changes, write a new record and link both records,
marking the earlier one superseded. For questions, see
[Further help and contact](index.md#further-help-contact).

## Proposed decisions for RDFLib 8 {#decisions-list}

For the architectural overview and reading order, start with the
[RDFLib 8 design specifications](design/v8/index.md). These records were
extracted on 17 December 2026 from proposals originally made earlier in
December. Each remains open for review.

### Compatibility and standards

- [Establish a public API compatibility policy](decisions/20261217-public-api.md)
- [Select RDF and SPARQL versions per operation](decisions/20261217-version-selection.md)

### RDF terms and names

- [Adopt the RDF 1.2 term model](decisions/20261217-rdf-term-model.md)
- [Make concrete RDF terms immutable and final](decisions/20261217-immutable-terms.md)
- [Remove string inheritance from Literal](decisions/20261217-literal-representation.md)
- [Separate application bindings from imported prefix hints](decisions/20261217-namespace-bindings.md)

### Graphs and datasets

- [Separate Graph and Dataset](decisions/20261217-graph-and-dataset.md)
- [Compare graphs by the handles they represent](decisions/20261217-graph-identity.md)
- [Represent the default graph with a dedicated marker](decisions/20261217-default-graph.md)

### Plugins, storage and transactions

- [Scope plugin discovery and selection](decisions/20261217-plugin-selection.md)
- [Introduce a versioned Store interface](decisions/20261217-store-interface.md)
- [Make transaction participation explicit](decisions/20261217-transactions.md)
- [Guarantee atomic replacement](decisions/20261217-atomic-replacement.md)
- [Preserve RDF term identity across storage and migration](decisions/20261217-term-persistence.md)

### External access

- [Separate explicit resource access from indirect requests](decisions/20261217-resource-access.md)

## Historical decisions

- [Default branch](decisions/20220826-default_branch.md) (accepted)
