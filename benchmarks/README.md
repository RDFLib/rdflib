# Performance comparisons

The advisory Performance workflow runs on pull requests to main that change
RDFLib, the benchmarks, dependencies or this workflow. It compares the base
commit with GitHub's test merge commit on one Linux runner with Python 3.12.
A manual run compares the selected revision with itself to estimate noise.
The workflow is independent of the required CI passed check.

## Run locally

From the repository root, compare two trusted, locally available commits.

```sh
uv run --locked --group benchmark python -m benchmarks.compare origin/main HEAD
```

The command exports only each commit's rdflib directory into temporary
directories. Both sides run the current checkout's benchmarks with the same
Python executable, installed package metadata and locked dependencies. Commit
library changes before comparing them. If a revision requires incompatible
dependencies, investigate the run failure before interpreting any timings.

The command prints the results and saves summary.md and raw pyperf JSON files
in a fresh directory under .var/performance. Pass --output with a new directory
to choose the location. In CI, download the performance artifact within 14 days.

To exercise the current checkout, including uncommitted edits, run a single pass.

```sh
uv run --locked --group benchmark python -m benchmarks.run --in-process
```

## Interpret the table

Each pair runs two fresh Python processes, alternating which revision runs
first. Each process runs the suite once. pyperf calibrates the loop count,
warms up and collects five timed values per operation. The comparison uses
the median of those values. The table shows median times across processes and
the median of paired percentage changes. A positive change means slower code.

After six pairs, a median slowdown of at least 10% on any benchmark triggers
two more pairs for the whole suite. The final report includes all pairs.

* Changes within 5% are stable. Larger improvements are marked faster.
* Slowdowns over 5% are marked watch, from 10% slower, and from 20% major slowdown.
* A change outside the stable range must agree in direction across every pair.
  Otherwise the result is inconclusive. Results are also inconclusive when
  the median absolute deviation of paired time ratios exceeds 5% of their median.

These thresholds are initial heuristics. Review the samples and rerun noisy
comparisons before attributing a change to a PR. No timing blocks a merge.

## Add a case

Use deterministic data without network access. Check the operation's result
before timing and consume lazy iterators fully. Keep setup outside the measured
operation unless setup is the subject of the benchmark. Use the same workload
on both revisions and explain any benchmark changes in the PR.

The initial suite covers Memory and SimpleMemory scans, filtered reads,
membership hits and misses, construction and insertion, shared and named
graphs, N-Triples literal forms and a Turtle control. The store inputs have
2,000 triples, shared across two graphs for dataset tests. Membership cases
use batches of 200 lookups. Each serializer writes 256 statements.
