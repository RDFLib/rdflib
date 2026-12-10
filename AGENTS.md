# Agent guide

Conventions are in `docs/developers.md` (branch targets, breaking changes,
deprecation, tests, static checks) and `docs/type_hints.md`. For changes that
touch network, file or remote-endpoint access, also read
`docs/security_considerations.md`.

## Before starting a change

Search open issues, open PRs, and recently merged PRs for the behavior and API
you plan to change. Read the closest matches. For a bug fix, reproduce the
remaining problem on the intended target branch. If a PR is related, explain
what it covers and what your change adds. Build on it if your fix depends on it.

This command finds open PRs by file path:

```bash
gh pr list --repo RDFLib/rdflib --state open --limit 300 --json number,title,files \
  --jq '.[] | select(any(.files[]; .path | test("PATH_REGEX"))) | "#\(.number) \(.title)"'
```

## Checks

- For a user-visible bug, exercise the entry point and conditions from the
  report. Verify the test fails for the reported reason on the target branch
  and passes with the fix. When the fix distinguishes two similar cases, test
  the closest case that should keep its existing behavior. If a dependency,
  store, or service affects which code runs, test the relevant configurations.
- For a standards-conformance fix, cite the specification section or official
  test case. If an existing conformance test now passes, remove its
  expected-failure marker. Assert the observable RDF or SPARQL result. When
  testing that a serializer preserves data, parse its output and compare the
  relevant RDF terms, triples, or named graphs.
- Run the tests for the area you changed with `uv run pytest <paths>`:
  - `rdflib/plugins/sparql/`: `test/test_sparql`, plus
    `test/test_w3c_spec/test_sparql10_w3c.py`, `test_sparql11_w3c.py` and
    `test_sparql_rdflib.py`.
  - Parsers and serializers: `test/test_parsers`, `test/test_serializers` and
    the matching `test/test_w3c_spec/test_*_w3c.py`.
- Static checks: `task validate:static` (Ruff linting and formatting, and mypy), then
  `uv lock --check`.
- Test runs rewrite the tracked EARL reports in `test_reports/*-HEAD.ttl`, and
  a partial run leaves a partial report. Restore them with
  `git checkout -- test_reports/` before committing, unless your change is
  meant to alter test outcomes.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
for every commit you create or propose.

## Pull requests

- Before requesting review, compare the final diff with the target branch and
  check that the PR summary accounts for each change. Give the shortest command
  that verifies the central claim, its observed result, and any relevant checks
  or configurations you skipped or could not run. Run changed documentation
  examples as written.
- `CHANGELOG.md` is updated in release-prep PRs only.
- `gh pr create --body` skips the template, so fill in
  `.github/PULL_REQUEST_TEMPLATE.md` yourself.
