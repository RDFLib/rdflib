# Can v8 reopen a v7 BerkeleyDB graph with two lexical forms of integer 1?

Yes. RDFLib 7.1.4, 7.4.0 and 7.6.0 each wrote a new BerkeleyDB database. Each graph contained the same subject and predicate with two objects, `"01"^^xsd:integer` and `"1"^^xsd:integer`. The writers constructed both with `normalize=False`. Every reader ran in a fresh process with RDFLib's ordinary literal normalization enabled.

| Observation after reopening | Previous non-string prototype | Exact reconstruction prototype |
| --- | --- | --- |
| Exact membership checks for both spellings | Both succeed | Both succeed |
| Sorted lexical forms from `g.objects(s, p)` | `["1", "1"]` | `["01", "1"]` |
| Distinct RDF terms from that scan | 1 | 2 |
| Python integer value of each returned object | 1 | 1 |

On a separate copy for each deletion, removing the padded term, closing the graph and reopening returned only `"1"`. Removing the canonical term and reopening returned only `"01"`. Exact triple patterns returned the expected single triple for each surviving term. A lookup for `"001"` missed throughout.

## How exact reconstruction works

The [prototype patch](exact-reconstruction.patch) rebuilds a fresh immutable literal from the saved lexical form, language and datatype. It derives the Python value from the stored form and skips lexical rewriting. Ordinary construction still normalizes according to the caller's configuration. The Store's existing pickle tag for a literal (`L`) resolves to the exact reader. Both term keys produced by v8 matched the corresponding v7 writer's bytes in every database. Opening and querying required no rewrite or reindex.

For ordinary Python pickle files, newly written typed literals carry a versioned reconstruction function. Historical v7 pickle files invoke the public `Literal` constructor directly. Across five samples, three releases and protocols 0–5, ordinary `pickle.loads` preserved 72 of 90 v7 records. All 18 mismatches were the padded integer. A reader scoped to these trusted legacy literal records recovered all 90 exactly. New ordinary pickles round-tripped exactly in all 90 checks. The experiment does not introduce a public archive loader.

## Scope and reproduction

Both ends of the BerkeleyDB test ran CPython 3.14.0 using its default pickle protocol 5, berkeleydb 18.1.20 and Berkeley DB 5.3.28. Changing the pickle protocol can change the on-disk lookup keys. The ordinary pickle protocol matrix above tests record decoding separately from BerkeleyDB key lookup. RDFLib 7.1.4's graph length operation has a cursor bug with this binding. Its writer verified both exact memberships, and the v8 reader verified the graph length for every database.

Apply the first two patches as in [the non-string release checks](release-checks.md) and keep that checkout as the baseline. Copy the baseline to another directory and apply `exact-reconstruction.patch` there. Run the [probe](exact_reconstruction.py) with the same Python environment used for the release checks. Each release path points to a directory containing an installed `rdflib` package, and the binding path contains the installed `berkeleydb` package for that interpreter. The probe creates and discards its own databases.

```sh
python exact_reconstruction.py --baseline "$baseline" --candidate "$candidate" \
  --binding "$berkeleydb_install" --v7 "7.1.4=$v714_install" \
  --v7 "7.4.0=$v740_install" --v7 "7.6.0=$v760_install"
```
