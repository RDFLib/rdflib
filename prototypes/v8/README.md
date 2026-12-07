# Can the proposed interfaces carry one catalogue through an upgrade?

[Explore the graph rules offline](report.html) or inspect the [measured run](results.json).
This disposable slice tests whether the seven proposals at `4caa900a` fit
together. The standalone browser example simulates graph choices. The
Python exercise uses a real parser, SPARQL engine and SQLite database.

## Run it

From this branch's root with uv and CPython 3.14 available, run

```sh
uv run --no-project --python 3.14 --with pyoxigraph==0.5.13 python -B prototypes/v8/run.py
```

[run.py](run.py) creates a temporary store, exercises the
[proposed calls](catalogue.py) and opens the store in another interpreter.
The exercise reuses the standalone immutable term model and tagged record
codec on this branch. It leaves no database behind.

### Walkthrough

The [input](catalogue.trig) says Alice has an English name twice, once
in the default graph and once in a survey. A reviewer in the default
graph occurs inside a nested claim in the survey. The Arabic label is
quoted with right-to-left direction and is never asserted. A real graph
uses the former default IRI and another has no statements.

| Step | Memberships | Distinct union triples | Default ASK | Union ASK |
|---|---:|---:|---|---|
| Parse | 5 | 4 | yes | yes |
| Remove the default English name | 4 | 4 | no | yes |
| Insert a review status | 5 | 5 | no | yes |
| Reopen and reimport TriG | 5 | 5 | no | yes |

The nested query joins on the reviewer and returns the directional label
and `rtl` from `LANGDIR`. An independent import allocates a new reviewer
while preserving the join. The run checks clear under union matching,
revival through a held view, removal across graphs, rollback after an
injected write failure and rejection of a sibling target, invalid input,
a union write and a dataset-to-Turtle request.

### Where the interfaces needed help

- A raw PyOxigraph 0.5.13 load lost the empty declaration. A parser that
  reports graph declarations separately preserved it. Counting quads
  alone cannot establish that the round trip is faithful.
- The statement parser retained the spelling of an integer written as
  01. Loading it into the native execution engine changed the spelling to
  1. The adapter compared exact terms and declined. A plugin supporting
  integers can still be unsuitable for a particular query.
- Three positions were easy to teach. Both tutorials needed an explicit
  warning about v7 removal scope. Both lacked settled calls for profile
  selection, permission grants and legacy-store upgrades.

### Limits

The input reader supports the included line-oriented TriG subset, with
absolute IRI graph headers, one N-Triples statement per line and a closing
brace on a separate line. PyOxigraph parses each statement and validates
the full output. The adapter enables exactly two queries and two updates.
It copies the data into a temporary engine and stages a full write-back.
The SQLite store is single-writer in this exercise. Its checks do not
establish concurrency, arbitrary SPARQL, remote policy enforcement,
throughput, or full RDF 1.2 conformance. Use the run to test contracts,
never as a production loader.

## Independent evidence

Each group of six used three fresh GPT-6.2 Astra and three fresh GPT-6.2
Sol reviewers at extra-high effort. The architecture reviewers read all
seven proposals and the source snapshot. Each design group received
one common question about its area and only the 3b32b155 source and
primary sources. Two additional fresh reviewers wrote tutorials using
only the seven proposals. These are independent design drafts with
competing recommendations. The tutorials describe proposed APIs and
have not been executed as complete programs.

| Exercise | Astra | Sol |
|---|---|---|
| Architecture | [A1](notes/review_a1.md) · [A2](notes/review_a2.md) · [A3](notes/review_a3.md) | [S1](notes/review_s1.md) · [S2](notes/review_s2.md) · [S3](notes/review_s3.md) |
| Parsing and serialization | [A1](notes/io_a1.md) · [A2](notes/io_a2.md) · [A3](notes/io_a3.md) | [S1](notes/io_s1.md) · [S2](notes/io_s2.md) · [S3](notes/io_s3.md) |
| Resource access | [A1](notes/access_a1.md) · [A2](notes/access_a2.md) · [A3](notes/access_a3.md) | [S1](notes/access_s1.md) · [S2](notes/access_s2.md) · [S3](notes/access_s3.md) |
| Plugins | [A1](notes/plugin_a1.md) · [A2](notes/plugin_a2.md) · [A3](notes/plugin_a3.md) | [S1](notes/plugin_s1.md) · [S2](notes/plugin_s2.md) · [S3](notes/plugin_s3.md) |
| Getting started | [Publish a name](notes/tutorial_a.md) | [Graph and dataset workflows](notes/tutorial_s.md) |

The reviews converge on scoped graph writes, stable remote blank-node
identity and atomic updates. The strongest disagreements concern how to
handle denied SILENT operations, whether a streaming writer alone is
enough, and how much registry machinery applications need. The proposed
ADRs record the trade-offs. Snapshot links in the briefs point to the
equivalent repository revision.
