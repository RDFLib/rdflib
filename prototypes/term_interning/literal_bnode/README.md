# Should Literal and BNode inherit from str in RDFLib 8?

This throwaway prototype follows the [IRI experiment](../README.md) on RDFLib `3b32b155`. Open the [offline report](report.html) to switch between term kinds, workloads and measurements. The source changes run in temporary copies. Nothing here installs a new term class.

**Keep BNode as a string subclass for v8.** When a label repeats in an N-Triples or N-Quads parse, try returning the node already assigned by the parser. Keep fresh allocation for anonymous nodes and separate label maps for independent documents. A shared input label across graphs in one N-Quads document still identifies one node.

**Take a non-string Literal forward for compatibility testing.** A wrapper forces callers to choose between lexical text, Python value and RDF syntax. It also reduces memory for string-valued literals. The safety gain is the stronger argument for migration. Callers that expect strings will break, and the memory benefit depends on the data. Keep the current class if downstream migration proves too disruptive. Lexical preservation needs work with either design.

## Representation alone

Medians of three fresh GIL-enabled CPython 3.14.0 processes on Linux x86-64. Memory is the increase in private dirty pages with the result live. The last two columns time a second pass summing hashes of all entries, in CPU milliseconds.

| One million list entries | Current MiB | Wrapper MiB | Current ms | Wrapper ms |
| --- | ---: | ---: | ---: | ---: |
| French labels, 1,024 distinct | 207.7 | 145.5 | 247.5 | 224.9 |
| French labels, all distinct | 207.7 | 145.5 | 235.9 | 223.6 |
| Explicit blank node identifiers, 1,024 distinct | 130.7 | 130.7 | 35.2 | 74.1 |
| Fresh anonymous blank nodes | 130.7 | 130.7 | 33.4 | 69.0 |

The current Literal already combines text and metadata hashes in Python. BNode inherits native string hashing. Delegating to a stored string from Python adds a call per BNode hash. That cost does not predict a doubling of graph query time.

| 250,000 distinct literals | Current MiB | Wrapper MiB |
| --- | ---: | ---: |
| Plain strings | 48.4 | 36.7 |
| Arabic labels tagged ar | 67.7 | 48.5 |
| Integers | 71.3 | 71.2 |
| Unregistered datatype | 56.2 | 59.7 |

For the first two rows the wrapper's text and Python value refer to the same string. The current subclass carries its own text in addition to the value. An integer needs a separate converted value. An unknown datatype has no converted value to share with the lexical string.

## Reuse in a parser

With 100,000 N-Triples statements and 1,024 recurring blank node labels, the baseline used 122.4 MiB. The wrapper used 115.3 MiB. Returning the existing mapped BNode used 110.3 MiB, without adding an index. With all unique labels all three used 173.3 MiB. The same repeated-object test with literals used 132.7 MiB, 128.4 MiB and 110.6 MiB respectively, with a 4,096-entry literal cache as the third option.

The mixed fixture has 578,073 N-Quads statements, 96,346 blank node subjects and three named graphs. Each full group of six statements uses one subject across all three graphs, four recurring literals and two unique literals. IRI construction stays unchanged. This fixture differs from the IRI experiment.

| Mixed dataset | MiB | Parse CPU seconds |
| --- | ---: | ---: |
| Current classes | 904.7 | 12.85 |
| Literal wrapper | 886.7 | 12.91 |
| BNode wrapper | 867.8 | 13.27 |
| Both wrappers | 849.8 | 12.89 |
| Cache current literals | 820.6 | 11.16 |
| Reuse mapped blank nodes | 845.7 | 12.33 |
| Reuse both current classes | 761.5 | 10.63 |
| Reuse both wrappers | 756.9 | 10.44 |

Each cache run had 383,335 literal hits and 194,738 misses when literal caching was enabled. Reuse with the current classes captures most of the measured reduction. Treat the cache as an experiment. It keys on the parser's lexical string, language and datatype under fixed conversion settings. A real implementation must account for direction, normalisation, converter changes, ill-typed values and mutable Python results. It must bound the cost of long inputs. Repeated conversion may have side effects.

### Interning and weak references

Interning the input before constructing a stock French label reduced the repeated list to 146.6 MiB but increased the unique list to 234.4 MiB. Interning the wrapper's text gave 84.8 and 172.6 MiB. The repeated list with a cache of whole stock literals used 8.5 MiB. A weak pool freed all entries after dropping the list but cost 430.1 MiB for a million live unique literals and 413.9 MiB for unique blank nodes. Avoid a global pool by default.

## Compatibility

[Selected tests](suite.py) ran on unedited copies of RDFLib's tests. The baseline passed 784, skipped 4 and had 27 expected failures. The table counts additional failures among those 815 tests.

| Variant | Failures | What changed |
| --- | ---: | --- |
| Literal wrapper | 110 | Only the class implementation changed. |
| Literal wrapper with internal adaptations | 2 | Explicit text conversions in term handling, SPARQL operators and XML results, RDF/XML and Hextuples. |
| BNode wrapper | 1 | Existing ordering methods were retained. A regex still expects a string. |
| Both wrappers with adaptations | 3 | The same three failures remained. |
| Existing classes with blank node reuse, alone or with literal caching | 0 | Both matched the baseline. |

The two remaining literal failures involve `int(literal, 16)` and a helper that expects numeric conversion and string concatenation. They demonstrate caller assumptions. The count cannot estimate downstream migration effort. The [adaptations](port.py) demonstrate feasibility and require a separate correctness review.

[Additional probes](semantics.jsonl) covered language equality, numeric value versus lexical identity, fresh nodes, independent documents, cross-graph labels, skolem identifiers, pickle, generic JSON, three graph formats and SPARQL XML. The adapted BNode-only variant still failed SPARQL XML output because its writer expects a string. The combined port converts both terms there. Generic JSON readback collapsed identical text keys tagged with different languages on stock RDFLib. A literal wrapper raised TypeError, which makes the loss visible. Both representations failed to preserve a non-normalised integer spelling across pickle. That needs its own fix.

## Reproduce

Use the prototype branch with its development environment installed and a Linux host with several GiB free. From the repository root run the following commands. The JSON Lines files contain individual trials. The summary script refreshes the report in place.

```sh
export PYTHONPATH="$PWD"
export PATH="$PWD/.venv/bin:$PATH"
cd prototypes/term_interning/literal_bnode
python -B compare_terms.py > terms.jsonl
python -B literal_shapes.py > shapes.jsonl
python -B mixed_quads.py > mixed.jsonl
python -B suite.py > suite.jsonl
python -B semantics.py > semantics.jsonl
python -B summary.py
```

- [Variants](variants.py) transform the real RDFLib classes into slotted Node objects with explicit text. Virtual ABC registration keeps Identifier checks working. The prototypes leave private slots writable. They do not implement production immutability or the proposed RDF 1.2 additions.
- The [main matrix](compare_terms.py) includes repeated and unique lists and graphs. Explicit blank node IDs in lists simulate already assigned IDs. Anonymous creation bypasses all pools. For graphs the bounded blank node mode uses the parser's label map. The weak pool indexes assigned IDs. In the other bounded modes a 4,096-entry LRU holds whole terms. The 20,000 positive graph probes use freshly constructed equal terms outside the timed lookup loop.
- The [datatype comparison](literal_shapes.py) isolates distinct values. The [mixed run](mixed_quads.py) checks every expected graph membership with independently constructed literals, checks the label mapping and verifies an empty default graph. Parse timing excludes validation. The label map and literal cache are released before the mixed memory sample. The main matrix samples with its factory live before validating contents.
- Three trials per case use hash seeds 71–73. Up to four processes run concurrently. CPU times include allocation and collection inside the operation. Private dirty pages include allocator effects and can retain earlier allocations. These are neither peak memory measurements nor portable object sizes. Small timing differences may be noise. No third-party store, downstream validator, free-threaded runtime, full suite or production workload was tested.
