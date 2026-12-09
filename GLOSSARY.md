# RDFLib vocabulary

These terms describe the [RDF 1.2 abstract data model](https://www.w3.org/TR/rdf12-concepts/) used in the v8 design proposals.

## RDF terms

**RDF term**

An **IRI**, **blank node**, **literal** or **triple term**. Terms of different kinds are distinct even when their text is identical.

**Basic RDF term**

An **IRI**, **blank node** or **literal**.

**IRI**

An internationalized resource identifier. RDF uses resolved IRIs and compares them by their sequence of Unicode code points.

**Blank node**

An **RDF term** with identity but no IRI or literal spelling. A blank node identifier in a document has local scope.

**Literal**

An **RDF term** with a lexical form, a datatype **IRI**, and, where applicable, a language tag and base direction. Distinct lexical forms can denote the same value.

**Triple term**

A triple used as an **RDF term**. Its object may itself be a triple term. Using a triple term alone leaves the embedded triple unasserted.

## Graphs and queries

**Asserted triple**

A triple that belongs to an RDF graph. Its subject is an **IRI** or **blank node**, its predicate an **IRI**, and its object any **RDF term**.

**Graph name**

An **IRI** or **blank node** paired with a graph in a dataset. The default graph has no graph name.

**Query variable**

A placeholder in a query pattern that may be bound to an **RDF term** in a solution.

**List cell**

An **IRI** or **blank node** in a linear RDF list with one `rdf:first` value and one `rdf:rest` link to the next cell or `rdf:nil`. A cell can appear in more than one list.

**List head**

The first **list cell** of a nonempty list, or `rdf:nil` for the conventional empty RDF list. A cleared RDFLib collection retains its original **IRI** or **blank node** as its head, with a sole `rdf:rest` link to `rdf:nil` and no `rdf:first`.

**Shared tail**

A sequence of **list cells** reached from different **list heads**. Changing one of these cells affects every list that reaches it.

**Graph union**

The set of triples in at least one input graph. Shared **blank nodes** keep their identity.

**RDF merge**

The **graph union** after separating **blank nodes** shared between input graphs.

**Reifying triple**

A triple with predicate `rdf:reifies` and a **triple term** as its object.

**Reifier**

The subject of a **reifying triple**. Several reifiers may refer to the same proposition and one reifier may refer to several propositions.

**Triple annotation**

Triples about a **reifier** when the triple it reifies is also asserted in the same graph.

**Triple pattern**

A query pattern with subject, predicate and object positions that can contain **query variables**. A nested pattern can match the components of a **triple term**.

**Solution mapping**

A partial mapping from **query variables** to **RDF terms**. A mapping with no bound variables is still one solution.

**Prefixed name**

A prefix label and a local part separated by a colon, expanded using the label's in-scope IRI binding.
