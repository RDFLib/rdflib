# Agent guide

Conventions are in `docs/developers.md` (branch targets, breaking changes,
deprecation, tests, static checks) and `docs/type_hints.md`. For changes that
touch network, file or remote-endpoint access, also read
`docs/security_considerations.md`.

## Before starting a change

Search open issues, open PRs, and recently merged PRs for the behavior and API
you plan to change (`gh pr list --json files` caps at 100 files per PR, so any
PR returning 100 files may be truncated; check its files with
`gh api --paginate "repos/RDFLib/rdflib/pulls/<NUMBER>/files" --jq '.[].filename'`).
Read the closest matches. For a bug fix, reproduce the remaining problem on the
intended target branch. If a PR is related, explain what it covers and what
your change adds. Build on it if your fix depends on it.

Trace the behavior to its source and make the smallest fix that follows
existing RDFLib patterns. Explain why any supporting refactor is needed.
Keep independent fixes and cleanup separate.

## Checks

- For a user-visible bug, exercise the entry point and conditions from the
  report. Verify the test fails for the reported reason on the target branch
  and passes with the fix. When the fix distinguishes two similar cases, test
  the closest case that should keep its existing behavior. If a dependency,
  store, or service affects which code runs, test the relevant configurations.

- If the same rule applies through different code paths, test a second path
  (for example, a JSON-LD value inside a list). Choose a boundary that could
  expose the bug, such as zero versus unbound, a precision limit, or the same
  triple in two graphs. For query rewrites, check that legal user data
  resembling an internal placeholder survives unchanged.
- For standards-conformance fixes, cite the specification section or official
  test case, remove expected-failure markers that now pass, and assert the
  observable RDF or SPARQL result (round-trip parsing serializer output to
  compare RDF terms, triples, or named graphs). Inspect the serialized output
  for syntax errors or duplicate triples that a round trip could hide.
- If a change could materially affect runtime or memory use, include a
  reproducible before-and-after benchmark with representative input.
- Run the tests for the area you changed with `uv run --locked pytest <paths>`
  (or `uv run --locked --extra jelly pytest <paths>` for Jelly changes):
  - `rdflib/plugins/sparql/`: `test/test_sparql`,
    `test/test_w3c_spec/test_sparql10_w3c.py`,
    `test/test_w3c_spec/test_sparql11_w3c.py`, and
    `test/test_w3c_spec/test_sparql_rdflib.py`.
  - Parsers and serializers: `test/test_parsers`, `test/test_serializers`,
    `test/jsonld` (for JSON-LD), and the matching
    `test/test_w3c_spec/test_*_w3c.py`.
- Static checks: `task validate:static`, then `uv lock --check`.
- Test runs rewrite the tracked EARL reports in `test_reports/*-HEAD.ttl`, and
  a partial run leaves a partial report. For routine runs, pass
  `--earl-output-dir /tmp/rdflib-earl` to `pytest` (for example,
  `uv run --locked pytest --earl-output-dir /tmp/rdflib-earl <paths>`) so
  tracked reports stay untouched. When a change intentionally updates test
  outcomes, run the full affected suite without overriding `--earl-output-dir`.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
for every commit you create or propose.

## Pull requests

- Before requesting review, recheck overlapping PRs. For a bug fix, repeat
  the reproduction if the target branch changed in the same area.
  Compare the final diff with the target branch and check that the PR
  summary accounts for each change. Give the shortest command
  that verifies the central claim, its observed result, and any relevant checks
  or configurations you skipped or could not run. Run changed documentation
  examples as written.
- `CHANGELOG.md` is updated in release-prep PRs only.
- `gh pr create --body` skips the template, so fill in
  `.github/PULL_REQUEST_TEMPLATE.md` yourself.
