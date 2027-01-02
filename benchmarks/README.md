# Performance comparisons

The advisory Performance workflow runs on pull requests to main that change
RDFLib, the benchmarks, dependencies or this workflow. It compares GitHub's test merge
commit with its first parent on a single `blacksmith-4vcpu-ubuntu-2604` runner using Python 3.12.
A manual run compares the selected revision with itself to estimate noise.
The workflow is independent of the required CI passed check.

## Run locally

Run from the repository root. Only use a trusted checkout, dependencies and
commits. The harness executes code from both revisions with your privileges.

```sh
uv run --locked --group benchmark python -m benchmarks.compare origin/main HEAD
```

This compares the commits as they stand, including any changes on main since
your branch diverged. To reproduce a PR run, check out its trusted test merge
commit and compare it with its first parent. Use a fresh Python 3.12
environment with the CI dependency groups.

```sh
uv run --locked --isolated --python 3.12 --no-default-groups --group benchmark \
  python -m benchmarks.compare HEAD^1 HEAD
```

The command exports only each commit's rdflib directory into temporary
directories. Both sides run the current checkout's benchmarks with the same
Python executable, installed package metadata and locked dependencies. Commit
library changes before comparing them. If a revision requires incompatible
dependencies, investigate the run failure before interpreting any timings.
A dependency-only change therefore measures noise. The summary identifies
identical RDFLib trees and suppresses GitHub warnings for these controls.

The command prints the results and saves summary.md and raw pyperf JSON files
in a fresh directory under .var/performance. Pass --output with a new directory
to choose the location. In CI, download the performance artifact within 14 days.

To exercise the current checkout, including uncommitted edits, run a single pass.

```sh
uv run --locked --group benchmark python -m benchmarks.run --in-process
```

Add `--area stores`, `--area serializers` or `--area canonicalization` to that command to run one area.
The comparison command always runs all registered areas.

To run the policy tests and the optional pyperf subprocess test together, use

```sh
uv run --locked --group benchmark pytest --earl-output-dir /tmp/rdflib-earl test/test_benchmarks
```

## Interpret the table

Each round pairs the revisions within each area. On odd rounds the order is
stores base, stores candidate, serializers base, serializers candidate,
canonicalization base, canonicalization candidate. Even
rounds reverse the two revisions within each area. Every step uses its own
Python process. All steps run sequentially on one runner. This brings matching
measurements closer in time at the cost of extra interpreter startups.

Each raw file holds one area, revision and round. For example,
`stores-base-1.json` pairs with `stores-candidate-1.json`. The summary combines
all areas. A missing area, mismatched workload set or duplicate name across
areas fails the comparison.

For each workload, pyperf calibrates the loop count, warms up and collects
five timed values. The comparison uses their median. The table shows median
times across processes and
the median of paired percentage changes. A positive change means slower code.
Thresholds apply before display rounding. The workload fingerprint covers the
relative paths and contents of the Python files under `benchmarks/` except
`compare.py`. The policy and lockfile fingerprints cover `benchmarks/compare.py`
and `uv.lock` separately. All three use the first 12 SHA-256 digits and include
uncommitted changes in the working checkout.

After six rounds, a median slowdown of at least 10% on any benchmark triggers
two more rounds for all areas. The final report includes all pairs.

* Changes within 5% are stable. Larger improvements are marked faster.
* Slowdowns over 5% are marked watch, from 10% slower, and from 20% major slowdown.
* A change outside the stable range must agree in direction in all six
  pairs, or at least seven of eight after a retry. Otherwise the result is
  inconclusive. Results are also inconclusive when
  the median absolute deviation of paired time ratios exceeds 5% of their median.

Only slower and major slowdown results generate GitHub warnings. If a median
slowdown of at least 10% remains inconclusive, the summary suggests rerunning
the comparison. GitHub displays one informational notice for these rows.
Identical-tree controls suppress notices as well as warnings.

Spread is the median absolute deviation of the ratios divided by their median,
as a percentage.

These thresholds are advisory heuristics. Multiple operations, adaptive retries
and shared runner load mean the signals are not formal significance tests.
Review the samples and rerun noisy comparisons before attributing a change
to a PR. No timing blocks a merge.

## Add a case

See the [developer guide](../docs/developers.md#add-a-workload) for a worked example.
Add cases to the relevant module in `workloads/`. For a new area,
add a module with a `register(runner)` function under `workloads/` and list its
module name in `AREAS` in `benchmarks/__init__.py`.
Use a stable, unique name and check the result in
`test/test_benchmarks/test_workloads.py`.

Use deterministic data without network access. Check the operation's result
before timing and consume lazy iterators fully. Keep setup outside the measured
operation unless setup is the subject of the benchmark. Use the same workload
on both revisions and explain any benchmark changes in the PR.

The initial suite covers Memory and SimpleMemory scans, filtered reads,
membership hits and misses, construction and insertion, shared and named
graphs, N-Triples literal forms and a Turtle control. The store inputs have
2,000 triples per graph. The two dataset graphs share 1,500 of them. Membership
cases use batches of 200 lookups with freshly constructed, value-equal terms
for hits and absent objects for misses. Each serializer writes 256 statements.
The plain case repeats the same literal. The other cases use distinct values.
The short mixed text in `nt.escaped` includes a quote, a tab, a backslash and a
newline. Two additional N-Triples cases exercise frequent escapes. After a
four-digit prefix, `nt.dense` repeats a double quote, tab, backslash and newline
256 times. `nt.controls` repeats U+0000, U+000B, U+001F and U+007F 64 times
to exercise six-character Unicode escapes.

The insertion case times graph creation and 2,000 adds. It collects cyclic
garbage outside timing after at most four loads, so it excludes collection cost.

`dataset.named` iterates the first graph directly and yields 2,000 triples.
`dataset.selected` calls `Dataset.quads((None, None, None, first))` and yields
the same 2,000 statements as quads with their graph identifier.

The four exact dataset lookup benchmarks each consume 200 calls to
`Dataset.quads((s, p, o))` with all three terms specified and the graph open.
`dataset.hit` uses freshly constructed triples shared by both graphs, returning
400 quads per batch. `dataset.miss_subject`, `dataset.miss_predicate` and
`dataset.miss_object` vary the first unmatched term and return no quads.
These cases measure quad iteration separately from graph membership tests.

The canonicalization area times one `graph.serialize(format="nt", canon=True)`
on an in-memory graph. It includes sorting and producing the output string.
On versions before the switch this measures RGDA1. On current versions it
uses RDFC-1.0. The same call works across the transition.
`canonical.ground` has 256 statements without blank nodes.
`canonical.distinct` has 256 blank nodes with distinct literal values.
`canonical.related` has 64 two-statement chains whose roots need N-degree
hashing to distinguish them. `canonical.chain` links 33 blank nodes with
the same predicate, requiring longer walks from the internal nodes.
Input construction, sorted output checks and
round-trip comparison run outside the timer.
