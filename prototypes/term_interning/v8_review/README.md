# What survives an RDFLib upgrade?

[Replay the experiments offline](report.html). These are disposable experiments for the v8 ADRs. They use temporary stores with synthetic data. Never point a pickle-based reader at an untrusted store.

## What the independent reviews proposed

Fourteen fresh reviews used the same source snapshot at [3b32b155](https://github.com/RDFLib/rdflib/tree/3b32b155e914cab24879b6a2ffc5bb58147fcf25) and public primary sources. Each reviewer was instructed to avoid the ADRs, other worktrees and other reviewers. A and S identify GPT-6.2 Astra and Sol, both at extra-high reasoning effort. Reviews are supporting arguments, not independent statistical observations. The briefs retain the reviewers' recommendations, including dissent. Links to the temporary snapshot have been redirected to the same commit.

| Question | Astra | Sol |
|---|---|---|
| Extending concrete terms | [A1](reviews/sub_a1.md) and [A3](reviews/sub_a3.md) support compatible subclasses with equality by kind and conversion. [A2](reviews/sub_a2.md) favours final classes. | [S1](reviews/sub_s1.md), [S2](reviews/sub_s2.md) and [S3](reviews/sub_s3.md) favour final classes. They differ on when to enforce the change. |
| Persistence | [A1](reviews/persist_a1.md), [A2](reviews/persist_a2.md) and [A3](reviews/persist_a3.md) favour exact construction and a versioned identity encoding. A3 discusses an optional shared encoder. | [S1](reviews/persist_s1.md), [S2](reviews/persist_s2.md) and [S3](reviews/persist_s3.md) favour backend-owned records. S3 examines component IDs for nested values. |
| Existing base classes | [Library audit](reviews/legacy_a.md) identifies checks in N3, SPARQL, paths and graph operations. | [Consumer audit](reviews/legacy_s.md) traces imports, runtime checks, subclasses and native string conversions. Both recommend retaining the classes through v8. |

The six reviewers per design question received the same brief within their group. They were asked to design from primary evidence, assess alternatives and give objections and falsifiable probes. The two compatibility audits divided internal and downstream research. The experiments below were conducted separately.

## Does a subclass denote the same thing?

[Probe](extensions.py) · [Outcomes and AST inventory by file and line](extensions.json)

Insert a specialised IRI and ask for its ordinary equivalent, then add that equivalent. The first column tests an application dictionary before RDFLib sees the term. The final columns count triples after both writes.

| Variant | Dictionary hit | Graph lookup, ASK and sameTerm | Memory | BerkeleyDB |
|---|---|---|---:|---:|
| Snapshot subclass | No | No | 2 | 1 |
| Convert before insertion | No | Yes | 1 | 1 |
| Compare by kind and convert | Yes | Yes | 1 | 1 |
| Factory returning an ordinary IRI | Yes | Yes | 1 | 1 |

In the first row, N-Triples produced one distinct line. Pickle returned an ordinary IRI unequal to the original. The third row simulated the minority proposal for IRIs in a single process. It worked for well-behaved sibling subclasses. A hash override created two dictionary entries before the guard could reject the subclass. The guard checks a sample of methods and makes no security promise. A separate runtime guard rejected all four subclass attempts on the standalone model. Prefer a closed concrete set and explicit conversions. The viable alternative needs a clear policy for overriding identity, including in mixins.

The AST inventory found 88, 131 and 34 annotations and 22, 18 and 3 runtime checks for Node, Identifier and IdentifiedNode respectively. Counts include quoted annotations and direct qualified uses. This is a syntactic inventory, with no whole-program name resolution. A module export simulation leaves internal imports intact. PySHACL 0.40.2 (positive and negative validation), Oxrdflib 0.5.0 (three conversions) and OWL-RL 7.6.2 (import) passed with real classes and with warning shims. All three failed to import when the names were hidden. The SQLAlchemy plugin 0.5.4 was inspected statically. Dependency constraints were bypassed for the probes. None of these results certifies a downstream package for v8.

## Which upgrade paths work?

[Release experiment](upgrade.py) · [Release observations](upgrade.json) · [Interpreter experiment](cross.py) · [Interpreter observations](cross.json)

Each worker opens a disposable, closed copy in a new process. Each version writes seven rows in graph A, a shared blank node in B and an empty graph. The candidates are the prior IRI rename and that rename combined with the non-string Literal patch. The exact reader changes the registered literal constructor to preserve lexical text. The other term classes and the Store layout are from the snapshot. Neither candidate is a full v8 implementation.

- Under CPython 3.14.0 with Berkeley DB 5.3.28 and binding 18.1.20, the candidate read all three releases. The rename alone left two integer spellings reading as 1. Exact reconstruction preserved 01 and 1. Both candidates wrote 002 and a new IRI with the legacy representation. After reopen, both exact readers preserved all three spellings. All v7 readers could address the nine individual keys. Version 7.4.0 and 7.6.0 scans returned 1, 1 and 2. The released 7.1.4 cursor returned a method during iteration, so that version has direct lookup evidence only.
- With RDFLib 7.6.0 unchanged, a Python 3.13.8 writer used protocol 4. A Python 3.14.0 reader used protocol 5. Graph A was listed but appeared empty. Pinning protocol 4 with the exact reader found its seven rows. After writing two more rows under protocol 5 on a disposable copy, the graph name appeared twice. Readers using protocols 4 and 5 found seven and two rows respectively. The original store stayed separate. A single pinned protocol cannot repair an already mixed store.
- A real migration must enumerate physical IDs and memberships. The high-level export here only covers homogeneous fixtures. It cannot recover the mixed copy. Scanning by reconstructed names can silently omit data, and BerkeleyDB can allocate dictionary entries on lookup. Never perform this experiment on a live database.

## What belongs in the Store contract?

[SQLite experiment](records.py) · [Reopen checks and individual timings](records.json)

A separate destination imported eight membership rows from each homogeneous fixture. Two were duplicates under the new rules. Plain text and explicit xsd:string denote one term, and language tags FR and fr compare equal. Both integer spellings survived. The test injected an exception within a transaction, checked rollback, then added two nested directional terms to a default slot and the former reserved IRI as a separate empty graph. A fresh interpreter checked five graph slots and eight memberships. In the standalone model, 169 pair comparisons agreed with encoded keys and 12 malformed or excessive inputs were rejected. The model has partial lexical validation. It inlines nested records and uses one blank-node scope. Structural limits here are fixture choices.

Median milliseconds over three rotating runs on CPython 3.14.0, 20,000 distinct basic terms split evenly between IRIs, blank nodes, French labels and canonical integers. File sizes include one SQLite primary-key table. Lookup uses pre-encoded keys on a warm connection. Registered pickle uses RDFLib objects. The other two reconstruct the standalone model. These numbers compare complete paths through the examples, with different constructors. They do not rank production storage formats.

| Variant | Encode | Decode | Insert | Lookup | File bytes |
|---|---:|---:|---:|---:|---:|
| Registered pickle | 30.58 | 33.93 | 20.33 | 104.37 | 1,212,416 |
| Pickled version and fields | 12.15 | 32.93 | 21.16 | 106.04 | 1,581,056 |
| Tagged UTF-8 JSON arrays | 29.32 | 42.22 | 23.16 | 105.39 | 1,220,608 |

The data-only example has a measurable decode cost. Keep the public contract at the field level. Benchmark child IDs, cold reads, real databases, bulk migration and repeated terms before selecting a physical encoding. Pickling even a tuple of primitive fields still requires trusted input.

## Reproduce

Run from this branch’s root with the project environment on CPython 3.14, Python 3.13.8 available to uv and the Berkeley DB development library installed. Use fresh temporary targets. The scripts check out source from local Git archives. Output JSON in this directory is recorded evidence. Use a temporary copy for reruns.

```sh
export PATH="$PWD/.venv/bin:$PATH"
d=$(mktemp -d)
lab="$d/v8_review"
cp -R prototypes/term_interning/v8_review "$lab"
for p in hierarchy rdf12; do ln -s "$PWD/prototypes/term_interning/$p" "$d/$p"; done
mkdir "$d/base"
git archive 3b32b155 rdflib | tar -x -C "$d/base"
for v in 7.1.4 7.4.0 7.6.0; do
  uv pip install --python "$PWD/.venv/bin/python" --target "$d/$v" "rdflib==$v" pyparsing==3.3.3
done
uv pip install --python "$PWD/.venv/bin/python" --target "$d/db" berkeleydb==18.1.20
uv pip install --python 3.13.8 --target "$d/db313" berkeleydb==18.1.20
uv pip install --python "$PWD/.venv/bin/python" --target "$d/integrations" --no-deps pyshacl==0.40.2 oxrdflib==0.5.0 owlrl==7.6.2 rdflib-sqlalchemy==0.5.4
uv pip install --python "$PWD/.venv/bin/python" --target "$d/extras" pyshacl==0.40.2 oxrdflib==0.5.0 pyoxigraph==0.5.13
PYTHONPATH="$d/base:$d/db:$d/integrations:$d/extras" python -B "$lab/extensions.py" "$d" > "$lab/extensions.json"
python -B "$lab/upgrade.py" "$d" > "$lab/upgrade.json"
python -B "$lab/cross.py" "$d" "$(uv python find 3.13.8)" > "$lab/cross.json"
PYTHONPATH="$PWD" python -B "$lab/records.py" > "$lab/records.json"
```

The offline viewer embeds the recorded JSON. Rerunning the scripts leaves the viewer unchanged.
