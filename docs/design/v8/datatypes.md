# Datatype interpretation and Python conversion in RDFLib 8

!!! note "Proposed design specification"
    Proposed on 7 December 2026.

## Scope

Parsing two integer spellings `"02"` and `"2"` into the same subject and
predicate can collapse two RDF triples into one. A SPARQL ASK for the
original spelling can then fail. Disabling normalization alone leaves
[bare numeric tokens](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/plugins/parsers/notation3.py#L1597-L1615)
vulnerable to early Python conversion. More seriously, the current
[Literal constructor](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/term.py#L637-L737)
can turn `"maybe"^^xsd:boolean` into an ill-typed literal spelled
`"false"`. An N-Triples round trip then produces a valid false value.

## Specification

Implement the [term model](rdf-terms.md) consistently
across constructors, syntax readers, query constants, result codecs
and [persistent readers](term-persistence.md). Preserve
decoded lexical text by default, including signs, leading zeros and
whitespace. A Python value supplied without lexical text needs a
datatype-specific formatter.

### Lexical form and normalization

Use `literal.normalize()` to request a normalized spelling. When the
spelling changes, return a new literal and preserve the original term
and its hash. Return the original literal for an unknown datatype, an
invalid lexical form or a value the formatter cannot represent faithfully.

Deprecate the process-wide `rdflib.NORMALIZE_LITERALS` setting in v8
and remove it in v9. Keep it available throughout v8 for existing callers.
The [v7 dump and reload procedure](store.md#v7-dump-and-reload)
sets it to `False` before reading the source and before parsing the dump.

```python
from rdflib import Literal, XSD

a = Literal("02", datatype=XSD.integer)
b = Literal(2, datatype=XSD.integer)
assert a != b
assert a.lexical_form == "02"
assert a.to_python() == b.to_python() == 2
```

### Literal validity and Python values

Validate RDF structure independently of datatype interpretation. A
directional language string requires both a language tag and a direction.
An explicit datatype must be an IRI term. Reject malformed terms at
construction. Preserve a well-formed literal even when its lexical form
is invalid for its datatype. [RDF Concepts §3.4](https://www.w3.org/TR/2026/CRD-rdf12-concepts-20261116/).

Keep all three interfaces. Use `ill_typed` to check lexical validity,
`value` to check for an available Python value and `to_python()` to
convert a term while retaining the literal as a fallback. The
[deprecated `toPython()` alias](../../migration/v8.md#python-names)
forwards to `to_python()` throughout v8.

| Literal or interpretation | `value` | `to_python()` | `ill_typed` |
|---|---|---|---|
| `"02"^^xsd:integer` | `2` | `2` | `False` |
| `"false"^^xsd:boolean` | `False` | `False` | `False` |
| `"maybe"^^xsd:boolean` | `None` | Original literal | `True` |
| Unknown datatype | `None` | Original literal | `None` |
| Valid lexical form with no available Python representation | `None` | Original literal | `False` |

Test `literal.value is None` for an unavailable conversion. Values such
as `False`, `0` and the empty string are successful conversions. Determine
validity using the datatype's lexical rules. For example, Python accepts
`1_0` as an integer where the XSD lexical space excludes it.

### Datatype support and extensions

For each recognized datatype document lexical validation, interpretation,
formatting and supported comparisons. Retain custom `rdflib.term.bind()`
registrations. Capture conversion rules at the start of an operation so
that a later registration cannot change its interpretation midstream,
including during lazy iteration. Defer the decision about a public
datatype registry to the [plugin architecture review](plugins.md).

Conversion timing is an implementation detail. Prefer eager conversion
for inexpensive built-in datatypes. Eager and deferred implementations
must agree on validity and conversion results under the captured rules.
Mutating a returned Python object must leave subsequent interpretations,
term equality, hashes and storage keys intact.

### SPARQL evaluation

Use RDF term identity for Python equality, graph matching, exact joins
and SPARQL `sameTerm`. Apply the [selected SPARQL version](version-support.md)
to value operations. Check lexical validity before using a converted
value. A fallback literal's Python truth value can make invalid text
such as `"maybe"^^xsd:boolean` pass a filter.

For an invalid boolean or numeric literal, [SPARQL 1.1 §17.2.2](https://www.w3.org/TR/sparql11-query/#ebv)
defines the effective boolean value as false. The
[SPARQL 1.2 draft §17.2.3](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/#ebv)
requires an evaluation error. Both rules concern the expression being
evaluated. The literal itself retains its original spelling and has
`value is None` in both cases.

Apply [SPARQL 1.2 §§17.3–17.4](https://www.w3.org/TR/2026/WD-sparql12-query-20261211/)
for operator-specific comparisons. The `sameValue` definition used by
`=` can propagate an error through nested triple terms. It is not a
callable SPARQL function.

## Compatibility and acceptance checks

Counts, lookups and joins can change. Audit applications relying on
normalization. Reimport original text to recover lost spellings.

- Exercise the conversion table through construction, parsing, serialization
  and reopening a store. Include quoted and bare numbers, year zero under
  XML Schema 1.1, and `xsd:token` text with leading and repeated spaces.
  Verify that explicit normalization preserves the source term and that
  unknown and invalid literals survive normalization intact.
- With `?o` bound to each of `"true"`, `"false"` and `"maybe"` typed as
  `xsd:boolean`, check local and delegated evaluation. `FILTER(?o)` keeps
  only true. `FILTER(!?o)` keeps false and the invalid literal under strict
  1.1, and only false under 1.2. In 1.2, an error in a projected
  `IF(?o, "yes", "no")` leaves its result variable unbound.
- Rebind a custom datatype during iteration and verify consistent results
  throughout the operation. Mutate a returned Python value, convert again
  and check that the literal still retrieves the same dictionary entry
  and store record.

## Related architecture decisions

- [Adopt the RDF 1.2 term model](../../decisions/20261217-rdf-term-model.md)
- [Make concrete RDF terms immutable and final](../../decisions/20261217-immutable-terms.md)
- [Remove string inheritance from Literal](../../decisions/20261217-literal-representation.md)
