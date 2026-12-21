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

Trace the behavior to its cause and make the smallest complete change that
follows existing RDFLib patterns. Explain why any supporting refactoring is
needed. Keep unrelated changes separate.

## Checks

- For a user-visible bug, exercise the entry point and conditions from the
  report. Verify the test fails for the reported reason on the target branch
  and passes with the fix. Test relevant boundaries. When the fix
  distinguishes similar cases, test the closest case that should keep its
  existing behavior.
- Test relevant code paths and data representations where behavior could
  differ. If a dependency, store, or service affects which code runs, test
  the relevant configurations.
- For standards-conformance fixes, cite the specification section or official
  test case, remove expected-failure markers that now pass, and assert the
  observable RDF or SPARQL result (round-trip parsing serializer output to
  compare RDF terms, triples, or named graphs).
- When a round trip could hide a serialization defect, check the affected
  output directly.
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

- Before requesting review, recheck related work. For bug fixes, confirm the
  bug still occurs if the target branch has changed in the affected area.
  Compare the final diff with the target branch and check that the PR
  summary accounts for each change. Give the shortest command
  that verifies the central claim, its observed result, and any relevant checks
  or configurations you skipped or could not run. Run changed documentation
  examples as written.
- `CHANGELOG.md` is updated in release-prep PRs only.
- `gh pr create --body` skips the template, so fill in
  `.github/PULL_REQUEST_TEMPLATE.md` yourself.
