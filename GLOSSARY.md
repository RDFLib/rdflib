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
