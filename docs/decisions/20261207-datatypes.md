# Datatype interpretation and Python conversion in RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026.

## Context

Parsing two integer spellings `"02"` and `"2"` into the same subject and
predicate can collapse two RDF triples into one. A SPARQL ASK for the
original spelling can then fail. Disabling normalization alone leaves
[bare numeric tokens](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/notation3.py#L1597-L1615)
vulnerable to early Python conversion. More seriously, the current
[Literal constructor](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/term.py#L637-L737)
can turn `"maybe"^^xsd:boolean` into an ill-typed literal spelled
`"false"`. An N-Triples round trip then produces a valid false value.

## Proposed decision

Implement the [term model](20261207-rdf-term-model.md) consistently
across constructors, syntax readers, query constants, result codecs
and [persistent readers](20261207-term-persistence.md). Preserve
decoded lexical text by default, including signs, leading zeros and
whitespace. A Python value supplied without lexical text needs a
datatype-specific formatter. Normalize only on explicit request, producing
a new term from a valid value. Keep original terms and keys unchanged.

```python
from rdflib import Literal, XSD

a = Literal("02", datatype=XSD.integer)
b = Literal(2, datatype=XSD.integer)
assert a != b
assert a.lexical_form == "02"
assert a.to_python() == b.to_python() == 2
```

Validate RDF structure independently of datatype interpretation. For
example, a directional language string requires both a language tag
and a direction. A malformed RDF term fails construction. The caller supplies an IRI term for an explicit datatype. A lexical
form outside that datatype's lexical space survives intact. Follow
[RDF Concepts §3.4](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).

| Datatype interpretation | `ill_typed` | Proposed `to_python()` |
|---|---|---|
| Recognized and valid | `False` | Return the converted value where available |
| Recognized and invalid | `True` | Return the original literal |
| Unknown | `None` | Return the original literal |

Keep the original literal when a valid value exceeds Python's available
representation. Missing Python support alone cannot establish invalidity.
Expose the same conversion through the [deprecated `toPython()` alias](20261207-v8-migration.md#python-names).
A failed conversion must never supply a usable fallback value to SPARQL.

### Datatype support and extensions

For each recognized datatype document lexical validation, interpretation,
formatting and supported comparisons. Python constructor acceptance alone
is insufficient. For example, Python accepts `1_0` as an integer where the
XSD lexical space excludes it. Retain custom `rdflib.term.bind()`
registrations. Capture the conversion rules used by an operation so that
later registrations cannot change its interpretation midstream. Keep
converters and mutable Python return values out of equality, hashing and
storage keys. Defer a new public registry until extension requirements
justify it.

Use RDF term identity for Python equality, graph matching, exact joins
and SPARQL `sameTerm`. Apply [SPARQL §§17.3–17.4](https://www.w3.org/TR/2026/WD-sparql12-query-20261201/)
for operator-specific comparisons. The `sameValue` definition used by
`=` can propagate an error through nested triple terms. It is not a
callable SPARQL function.

## Consequences and checks

Counts, lookups and joins can change. Audit applications relying on
normalization. Reimport original text to recover lost spellings. Exercise
quoted and bare numbers, invalid booleans, unknown types, whitespace,
year zero under XML Schema 1.1, mutable converter results and custom
datatypes through local and delegated execution. Verify the examples
after serialization and reopening a store.
