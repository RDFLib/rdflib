# RDFLib developers guide

## Introduction

This document describes the process and conventions to follow when
developing RDFLib code.

* Please be as Pythonic as possible ([PEP 8](https://www.python.org/dev/peps/pep-0008/)).
* Code should be formatted using [Ruff](https://docs.astral.sh/ruff/formatter/), using the version and config pinned in `pyproject.toml`.
* Code should also pass [Ruff](https://docs.astral.sh/ruff/) linting and import sorting
  and [mypy](http://mypy-lang.org/) type checking.
* You must supply tests for new code.
* RDFLib uses [uv](https://docs.astral.sh/uv/) for dependency management and packaging.

If you add a new cool feature, consider also adding an example in `./examples`.

## Branch targets

RDFLib keeps separate branches for the active release series and the next major
release. Most pull requests should target `main`, the current major release
branch, so they can be released in a patch or minor release.

Target `main` for backwards-compatible bug fixes, documentation updates,
dependency updates, and new features. Maintainers periodically merge `main`
forward into `next`, so backwards-compatible changes accepted on `main` are
carried into next-major development without contributors needing to target
`next` directly.

Target `next` for breaking changes and other work intended for the next major
release. Breaking changes should be discussed in an issue before implementation
so maintainers can confirm that the change belongs on `next`.

If you are unsure which branch to use, open the pull request against `main` and
ask for maintainer guidance.

## Pull Requests Guidelines

Contributions to RDFLib are made through pull requests (PRs).

For changes that add features or affect the public API of RDFLib, it is recommended to first open an issue to discuss the change before starting to work on it. That way you can get feedback on the design of the feature before spending time on it.

In general, maintainers will only merge PRs if the following conditions are met:

* The PR has been sufficiently reviewed.

  Each PR should be reviewed and approved by at least two people other than the
  author of the PR before it is merged and PRs will be processed faster if
  they are easier to review and approve of.

  Reviews are open to everyone, but the weight assigned to any particular
  review is at the discretion of maintainers.

* Changes that have a runtime impact are covered by unit tests.

  There should either be existing tests that cover the changed code and
  behaviour, or the PR should include tests. For more information about what is
  considered adequate testing see the [Tests section](#tests).

* Changes that materially affect performance include a reproducible
  [before-and-after comparison](#performance-comparisons).

* Documentation that covers something that changed has been updated.

* Type checks and unit tests that are part of our continuous integration workflow pass.

In addition to these conditions, PRs that are easier to review and approve will be processed quicker. The primary factors that determine this are the scope and size of a PR. If there are few changes and the scope is limited, then there is less that a reviewer has to understand and less that they can disagree with. It is thus important to try to split up your changes into multiple independent PRs if possible. No PR is too small.

For PRs that introduce breaking changes, it is even more critical that they are limited in size and scope, as they will likely have to be kept up to date with the `main` branch for some time before they are merged.

It is also critical that your PR is understandable both in what it does and why it does it, and how the change will impact the users of this project, for this reason, it is essential that your PR's description explains the nature of the PR, what the PR intends to do, why this is desirable, and how this will affect the users of this project.

Please note that while we would like all PRs to follow the guidelines given here, we will not reject a PR just because it does not.

## Maintenance Guidelines

This section contains guidelines for maintaining RDFLib. RDFLib maintainers should try to follow these. These guidelines also serve as an indication to RDFLib users what they can expect.

### Breaking changes

Breaking changes to RDFLib's public API should be made incrementally, with small pull requests to the `next` branch that change as few things as possible.

Breaking changes should be discussed first in an issue before work is started, as it is possible that the change is not necessary or that there is a better way to achieve the same goal, in which case the work on the PR would have been wasted. This will however not be strictly enforced, and no PR will be rejected solely on the basis that it was not discussed upfront.

RDFLib follows [semantic versioning](https://semver.org/spec/v2.0.0.html). If any breaking changes were introduced into the `next` branch since the last release, then the next release from that branch will be a major release with an incremented major version.

Releases of RDFLib will not as a rule be conditioned on specific features, so there may be new major releases that contain very few breaking changes, and there could be no minor or patch releases between two major releases.

#### Rationale

RDFLib has been around for more than a decade, and in this time both Python and RDF have evolved, and RDFLib's API also has to evolve to keep up with these changes and to make it easier for users to use. This will inevitably require breaking changes.

There are more or less two ways to introduce breaking changes to RDFLib's public API:

- Revolutionary: Create a new API from scratch and reimplement it, and when
  ready, release a new version of RDFLib with the new API.
- Evolutionary: Incrementally improve the existing API with small changes and
  release any breaking changes that were made at regular intervals.

While the revolutionary approach seems appealing, it is also risky and time-consuming.

The evolutionary approach puts a lot of strain on the users of RDFLib as they have to adapt to breaking changes more often, but the shortcomings of the RDFLib public API also put a lot of strain on the users of RDFLib. On the other hand, a major advantage of the evolutionary approach is that it is simple and achievable from a maintenance and contributor perspective.

### Deprecating functionality

To whatever extent possible, classes, functions, variables, or parameters that will be removed should be marked for deprecation in documentation, and if possible, should be changed to raise deprecation warnings if used.

There is however no hard requirement that something may only be removed after a deprecation notice has been added, or only after a release was made with a deprecation notice.

Consequently, functionality may be removed without it ever being marked as deprecated.

#### Rationale

Current resource limitations and the backlog of issues make it impractical to first release or incorporate deprecation notices before making quality of life changes.

RDFLib uses semantic versioning and provides type hints, and these are the primary mechanisms for signalling breaking changes to our users.

## Tests

Any new functionality being added to RDFLib *must* have unit tests and should have doc tests supplied.

Typically, you should add your functionality and new tests to a branch of RDFLib and run all tests locally and see them pass. There are currently close to 4,000 tests, with a some expected failures and skipped tests. We won't merge pull requests unless the test suite completes successfully.

Tests that you add should show how your new feature or bug fix is doing what you say it is doing: if you remove your enhancement, your new tests should fail!

Finally, please consider adding simple and more complex tests. It's good to see the basic functionality of your feature tests and then also any tricky bits or edge cases.

### Testing framework

RDFLib uses the [pytest](https://docs.pytest.org/en/latest/) testing framework.

### Running tests

To run RDFLib's test suite with [pytest](https://docs.pytest.org/en/latest/):

```bash
uv sync --group tests
uv run pytest
```

Local pytest runs are serial by default. To run the same test selection as
core CI, use `uv run --extra rdf4j --extra graphdb --extra jelly pytest -n auto --dist=loadgroup`.
The worker count follows the available CPUs. Use `-n 2` for two workers or
omit `-n auto --dist=loadgroup` to reproduce a failure in one process.
Grouping keeps tests that share a container on the same worker.

Tests marked `testcontainer` require Docker. To run without Docker, use
`uv run pytest -m "not testcontainer"`.

The Fuseki tests build a shared image and start servers on dynamically
assigned ports as needed. The dataset tests, SPARQL SERVICE tests and SPARQLStore example use
an in-memory dataset. The ConjunctiveGraph tests use TDB2 with a union
default graph. No local Java installation or running Fuseki server is required.

By default, tests of `SPARQLStore` against remote public endpoints are skipped.
To enable them, add the flag:

```bash
uv run pytest --public-endpoints
```

To run only the public endpoint tests:

```bash
uv run pytest test/test_store/test_store_sparqlstore_public.py --public-endpoints
```

Specific tests can be run by file name. For example:

```bash
uv run pytest test/test_graph/test_graph.py
```

For more extensive tests, including tests for the [berkleydb](https://www.oracle.com/database/technologies/related/berkeleydb.html) backend, install extra requirements before executing the tests.

```bash
uv sync --group tests --all-extras
uv run pytest
```

### Writing tests

New tests should be written for [pytest](https://docs.pytest.org/en/latest/) instead of for python's built-in `unittest` module as pytest provides advanced features such as parameterisation and more flexibility in writing expected failure tests than `unittest`.

A primer on how to write tests for pytest can be found [here](https://docs.pytest.org/en/latest/getting-started.html#create-your-first-test).

The existing tests that use `unittest` work well with pytest, but they should ideally be updated to the pytest test-style when they are touched.

Test should go into the `test/` directory, either into an existing test file with a name that is applicable to the test being written, or into a new test file with a name that is descriptive of the tests placed in it. Test files should be named `test_*.py` so that [pytest can discover them](https://docs.pytest.org/en/latest/explanation/goodpractices.html#conventions-for-python-test-discovery).

## Running static checks

Check formatting with [Ruff](https://docs.astral.sh/ruff/formatter/), which reads its
config from `pyproject.toml`:

```bash
uv run ruff format --check .
```

Apply formatting with:

```bash
uv run ruff format .
```

Check style, conventions and import order with [Ruff](https://docs.astral.sh/ruff/linter/):

```bash
uv run ruff check
```

Any issues that are found can potentially be fixed automatically using:

```bash
uv run ruff check --fix
```

Check types with [mypy](http://mypy-lang.org/):

```bash
uv run mypy --show-error-context --show-error-codes
```

## pre-commit and pre-commit ci

We have [pre-commit](https://pre-commit.com/) configured with [Ruff](https://docs.astral.sh/ruff/) for linting, import sorting and formatting code. Lint fixes run before formatting.

Some useful commands for using pre-commit:

```bash
# Install pre-commit.
pip install --user --upgrade pre-commit

# Install pre-commit hooks, this will run pre-commit
# every time you make a git commit.
pre-commit install

# Run pre-commit on changed files.
pre-commit run

# Run pre-commit on all files.
pre-commit run --all-files
```

There is also two tox environments for pre-commit:

```bash
# run pre-commit on changed files.
tox -e precommit

# run pre-commit on all files.
tox -e precommitall
```

There is no hard requirement for pull requests to be processed with pre-commit (or the underlying processors), however doing this makes for a less noisy codebase with cleaner history.

We have enabled [https://pre-commit.ci/](https://pre-commit.ci/) and this can be used to automatically fix pull requests by commenting `pre-commit.ci autofix` on a pull request.

## Using tox

RDFLib has a [tox](https://tox.wiki/en/latest/index.html) config file that makes it easier to run validation on all supported python versions.

```bash
# Install tox and uv (tox environments use uv to check locks and sync dependencies).
pip install tox uv

# List the tox environments that run by default.
tox list -d

# Run the default environments.
tox

# List all tox environments, including ones that don't run by default.
tox -a

# Run a specific environment.
tox -e py311 # default environment with py311
tox -e py311-extra # extra tests with py311

# Override the test command.
# the below command will run `pytest test/test_translate_algebra.py`
# instead of the default pytest command.
tox -e py311,py312 -- pytest test/test_translate_algebra.py
```

## `go-task` and `Taskfile.yml`

A `Taskfile.yml` is provided for [go-task](https://taskfile.dev/#/) with various commands that facilitate development.

Instructions for installing go-task can be seen in the [go-task installation guide](https://taskfile.dev/#/installation).

Some useful commands for working with the task in the taskfile is given below:

```bash
# List available tasks.
task -l

# Configure the environment for development
task configure

# Run basic validation
task validate

# Build docs
task docs

# Run live-preview on the docs
task docs:live-server

# Run the py311 tox environment
task tox -- -e py311
```

The [Taskfile usage documentation](https://taskfile.dev/#/usage) provides more information on how to work with taskfiles.

## Development container

To simplify the process of getting a working development environment to develop rdflib in we provide a [Development Container](https://devcontainers.github.io/containers.dev/) (*devcontainer*) that is configured in [Docker Compose](https://docs.docker.com/compose/). This container can be used directly to run various commands, or it can be used with [editors that support Development Containers](https://devcontainers.github.io/containers.dev/supporting).

!!! bug "Rootless docker"
    The devcontainer is intended to run with a
    [rootless docker](https://docs.docker.com/engine/security/rootless/)
    daemon so it can edit files owned by the invoking user without
    an invovled configuration process.

    Using a rootless docker daemon also has general security benefits.

To use the development container directly:

```bash
# Build the devcontainer docker image.
docker-compose build

# Configure the system for development.
docker-compose run --rm run task configure

# Run the validate task inside the devtools container.
docker-compose run --rm run task validate

# Run extensive tests inside the devtools container.
docker-compose run --rm run task EXTENSIVE=true test

# To get a shell into the devcontainer docker image.
docker-compose run --rm run bash
```

The devcontainer also works with [Podman Compose](https://github.com/containers/podman-compose).

Details on how to use the development container with [VSCode](https://code.visualstudio.com/) can found in the [Developing inside a Container](https://code.visualstudio.com/docs/remote/containers) page. With the VSCode [development container CLI](https://code.visualstudio.com/docs/remote/devcontainer-cli) installed the following command can be used to open the repository inside the development container:

```bash
# Inside the repository base directory
cd ./rdflib/

# Build the development container.
devcontainer build .

# Open the code inside the development container.
devcontainer open .
```

## Writing documentation

We use Zensical for generating HTML docs, see [docs](docs.md).

## Continuous Integration

We used GitHub Actions for CI, see: [https://github.com/RDFLib/rdflib/actions](https://github.com/RDFLib/rdflib/actions)

If you make a pull-request to RDFLib on GitHub, GitHub Actions will automatically test your code and we will only merge code passing all tests.

Please do *not* commit tests you know will fail, even if you're just pointing out a bug. If you commit such tests, flag them as expecting to fail.

### Performance comparisons

The advisory `Performance` workflow runs on pull requests to `main` that touch
RDFLib, the benchmarks or their tests, the project dependencies or the
workflow itself. It compares GitHub's test merge commit with its first parent,
the revision of `main` used for that merge. Both run on one `blacksmith-4vcpu-ubuntu-2604`
runner using Python 3.12. The runner label matches core validation. The
workflow runs independently of `CI passed`. A manual run compares the selected
revision with itself to measure noise.

For a material performance change, include representative before-and-after
results and a reproduction command in the PR. If the operation is worth
tracking on every PR, add a small, repeatable benchmark alongside the change.
Keep functional assertions in the test suite.

#### Run a comparison

Only use trusted checkouts, revisions and dependencies. From the repository
root, compare two locally available commits with the current benchmark suite.

```sh
uv run --locked --group benchmark python -m benchmarks.compare origin/main HEAD
```

Commit library changes first. The command exports each revision's `rdflib/`
directory and uses the same interpreter, locked dependencies and workloads
for both. This isolates library changes, so a dependency-only change measures
noise. To reproduce a PR comparison, use its test merge commit and compare
`HEAD^1` with `HEAD`. A branch that has fallen behind `main` can otherwise
include unrelated upstream changes in the comparison.

#### How the runner pairs revisions

The runner compares one workload area at a time. It finishes both revisions
of an area before starting the next. Each step runs in a fresh Python
process on the same machine. Read each round from left to right.

| Round | Stores | Serializers | Canonicalization |
| --- | --- | --- | --- |
| Odd | Base then candidate | Base then candidate | Base then candidate |
| Even | Candidate then base | Candidate then base | Candidate then base |

Pairing by area brings equivalent measurements closer together and isolates
each area's setup and memory use. It adds Python startup time and cannot
eliminate runner noise. Running areas concurrently on one machine could make
them compete for CPU and memory, so the workflow uses one sequential job.

Each workload gets six pairs. Within each process, pyperf calibrates the loop
count, warms up and collects five timed values. The runner compares the two
medians in each pair and reports the median percentage change across pairs.
Positive values mean the candidate took longer. A median slowdown of at least
10% anywhere triggers two more rounds for **all** areas. The current three areas
use 36 processes, or 48 with retries.

Check the spread and rerun inconclusive results before attributing a slowdown
to the change. The workflow warns about consistent slowdowns of at least 10%
and groups inconclusive slowdowns of that size in one informational notice.
Identical-code controls suppress both.

Find the table in the Actions job summary or under `.var/performance/` locally.
The `performance` artifact includes the summary and raw pyperf JSON for 14 days.
See the [benchmark README](https://github.com/RDFLib/rdflib/blob/main/benchmarks/README.md)
for the exact thresholds, input sizes and isolated reproduction command.

#### Add a workload

The suite covers in-memory stores and datasets, serialization and canonicalization
in `benchmarks/workloads/stores.py`, `serializers.py` and `canonicalization.py`.
Canonicalization measures the default canonical N-Triples output on pre-built
graphs with no blank nodes, distinct blank nodes and related blank nodes.
Add a case to the appropriate module's `register(runner)` function.
For a new area, create a module under `benchmarks/workloads/` with a
`register(runner)` function. Add the module
name without `.py` to `AREAS` in `benchmarks/__init__.py`. This tuple defines
the execution order for local runs and CI. Keep benchmark names unique across
areas so the runner can combine the results into one table.

Use a unique, stable name such as `graph.subjects`. Build deterministic inputs
without network access. Keep setup and correctness checks outside the timed
call unless setup is the operation being measured. Consume lazy iterators fully.
For example, a new module could measure reading all subjects for one predicate.

```python
from rdflib import Graph, Literal, URIRef

from benchmarks.workloads import check_rows


def register(runner):
    graph = Graph()
    predicate = URIRef("urn:p")
    subjects = [URIRef(f"urn:s{i}") for i in range(1000)]
    for subject in subjects:
        graph.add((subject, predicate, Literal("value")))

    def read_subjects():
        return list(graph.subjects(predicate))

    check_rows("graph.subjects", read_subjects(), subjects)
    runner.bench_func("graph.subjects", read_subjects)
```

Use the same callable for validation and timing. Both revisions must support
the operation. Adding an area starts another 12 or 16 processes across both
revisions. Keep inputs small enough for the full comparison to fit its
eight-minute budget. Document the input size and timed unit in `benchmarks/README.md`
and add a result assertion in `test/test_benchmarks/test_workloads.py`.
The registration test runs each callback once and rejects empty or duplicate
names. Avoid assertions about elapsed time in unit tests.

Run the tests and a single pass over the working checkout, including local edits.
The last command exercises just the stores area. These single passes skip
revision pairing and are useful for developing workloads.

```sh
uv run --locked --group benchmark pytest --earl-output-dir /tmp/rdflib-earl test/test_benchmarks
uv run --locked --group benchmark python -m benchmarks.run --in-process
uv run --locked --group benchmark python -m benchmarks.run --in-process --area stores
```

### Required CI check

The `Validate` workflow runs automatically on pull requests targeting `main`
or `next` and on merge groups, including documentation-only changes. The
`CI passed` job runs with `always()` and checks that each dependency produced
the result expected for that event.

For other target branches, run `Validate` manually from the Actions tab when
needed. Before requiring `CI passed` on another branch, add it to the
`pull_request.branches` filter.

* **Core validation** runs on pull requests targeting `main`.
  It runs the standard Ubuntu tests and mypy on the minimum supported
  Python version, plus lint, formatting, wheel smoke tests and CI helper tests.
* **Full validation** runs on merge groups, manual dispatches and pull requests
  targeting `next`. It runs the full platform and Python matrix,
  extra tasks and coverage aggregation.

Pull requests and merge groups also require the Docker build. When adding a
mandatory CI job, add it to `needs` and check its result in `CI passed`.

The README validation badge tracks the latest merge group. Pushes to `main`
trigger `Docker Images` to build and publish images without repeating validation.
Manual `Validate` runs report `Validation summary` and skip the Docker build.
Run `Docker Images` separately for a manual build. It only publishes from
`main`.

`Test Report` publishes diagnostics after validation. That workflow and
external advisory checks such as Greptile are outside the required check.

Full validation requires complete, valid coverage data. Once the required
checks pass, a separate job publishes the combined report to Coveralls.
If saving or publishing that report fails, the workflow warns and the
validation result stands. Core runs skip coverage.

For merge groups targeting `main`, the Coveralls upload reports `main` as
the branch because the Coveralls badge tracks that branch. The report keeps
the tested merge group SHA, which may differ from the final squash commit.
Other uploads keep their original refs. To refresh coverage for the exact
commit on `main`, run `Validate` manually on `main` from the Actions tab.

GitHub Actions jobs run on Blacksmith. Full validation runs each supported
Python version in a separate job on Ubuntu, Windows and macOS. Each matrix
job uploads its own test reports and coverage data.

Core and matrix jobs run the JSON-LD conformance tests, examples and
doctests with local test data. Tests against public SPARQL endpoints
require an explicit `--public-endpoints` flag and stay skipped in CI.
Only Linux validation jobs with Docker run the Testcontainers tests.

Keep the pull request trigger free of path filters so GitHub can report the
check for every change. GitHub can still defer or skip a workflow for reasons
such as fork approval, merge conflicts, or a CI-skip commit message. Resolve the
cause and trigger a fresh run if a pull request is waiting for the check.
See [GitHub's required-check troubleshooting guide][required-checks].

When a pull request enters the queue, GitHub requests a fresh `CI passed`
check on the merge group commit. This tests the proposed changes together
with the base branch and any earlier queued changes. Keep the queue mandatory
on `main`. Before disabling it, restore full PR validation and require fresh
results for open PRs so that a core run alone cannot authorise a merge.

Editing a pull request's title, description, or base branch does not start a
new `Validate` run. After changing the base branch to `main` or `next`, push a new
commit or close and reopen the pull request. Before merging,
confirm that the fresh run targets the new base branch and reports `CI passed`
in the pull request's **Checks** tab.

### Registering `CI passed` for auto-merge

1. Land the workflow on `main` and merge it forward into `next`, resolving any
   workflow conflicts and checking that the gate covers the mandatory jobs on
   each branch. Before enforcing the rule, open the **Checks** tab on a pull
   request targeting each branch. Confirm that `Validate` ran the Docker build
   and reported a successful `CI passed`. GitHub requires a successful run in
   the repository within the past seven days. [GitHub's check requirements][required-checks]
2. In the repository's **Settings → Rules → Rulesets**, open the active branch
   rulesets that apply to `main` and `next`. Under **Require status checks to
   pass before merging**, add `CI passed` with **GitHub Actions** as the expected
   source. Replace the individual CI checks covered by `CI passed`, retain any
   independently required checks and other protections, and save the rulesets.
   The pull request Docker build now appears under `Validate`, so replace any
   requirement for its previous check name during the rollout.
   [GitHub's ruleset documentation][editing-rulesets]
3. In **Settings → General → Pull Requests**, enable **Allow auto-merge** if
   needed. Maintainers can then select **Enable auto-merge** on pull requests
   waiting for the configured merge requirements. [GitHub's auto-merge settings][auto-merge]

[required-checks]: https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks
[editing-rulesets]: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/managing-rulesets-for-a-repository
[auto-merge]: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-auto-merge-for-pull-requests-in-your-repository

## Compatibility

RDFLib 8.0.0 release and later only support Python 3.11 and newer.

RDFLib 7.0.0 release and later only support Python 3.8.1 and newer.

RDFLib 6.0.0 release and later only support Python 3.7 and newer.

RDFLib 5.0.0 maintained compatibility with Python versions 2.7, 3.4, 3.5, 3.6, 3.7.

## Releasing

Create a release-preparation pull request with the following changes:

* Updated version and date in [`CITATION.cff`](https://github.com/RDFLib/rdflib/blob/main/CITATION.cff).
* Updated copyright year in the [`LICENSE`](https://github.com/RDFLib/rdflib/blob/main/LICENSE) file.
* Updated copyright year in the [`mkdocs.yml`](https://github.com/RDFLib/rdflib/blob/main/mkdocs.yml) file.
* Updated main branch version and current version in the [`README.md`](https://github.com/RDFLib/rdflib/blob/main/README.md) file.
* Updated version in the [`pyproject.toml`](https://github.com/RDFLib/rdflib/blob/main/pyproject.toml) file.
* Updated `__date__` in the [`rdflib/__init__.py`](https://github.com/RDFLib/rdflib/blob/main/rdflib/__init__.py) file.
* Updated [`CHANGELOG.md`](https://github.com/RDFLib/rdflib/blob/main/CHANGELOG.md) entry for the release with admin tools as described in [`admin/README.md`](https://github.com/RDFLib/rdflib/blob/main/admin/README.md).

Once the PR is merged, switch to the main branch, build the release and upload it to PyPI:

```bash
# Clean up any previous builds
rm -vf dist/*

# Build artefacts
uv build

# Verify package metadata
bsdtar -xvf dist/rdflib-*.whl -O '*/METADATA' | view -
bsdtar -xvf dist/rdflib-*.tar.gz -O '*/PKG-INFO' | view -

# Check that the built wheel and sdist works correctly:
## Ensure pipx is installed but not within RDFLib's environment
pipx run --no-cache --spec "$(readlink -f dist/rdflib*.whl)" rdfpipe --version
pipx run --no-cache --spec "$(readlink -f dist/rdflib*.whl)" rdfpipe https://github.com/RDFLib/rdflib/raw/main/test/data/defined_namespaces/rdfs.ttl
pipx run --no-cache --spec "$(readlink -f dist/rdflib*.tar.gz)" rdfpipe --version
pipx run --no-cache --spec "$(readlink -f dist/rdflib*.tar.gz)" rdfpipe https://github.com/RDFLib/rdflib/raw/main/test/data/defined_namespaces/rdfs.ttl

# Dry run publishing
uv publish --publish-url https://test.pypi.org/legacy/ --dry-run
uv publish --dry-run

# Publish to TestPyPI
## Set UV_PUBLISH_TOKEN to a TestPyPI API token first.
uv publish --publish-url https://test.pypi.org/legacy/

# Publish to PyPI
uv publish
```

Once this is done, create a release tag from [GitHub releases](https://github.com/RDFLib/rdflib/releases/new). For a release of version 6.3.1 the tag should be `6.3.1` (without a "v" prefix), and the release title should be "RDFLib 6.3.1". The release notes for the latest version be added to the release description. The artefacts built with `uv build` should be uploaded to the release as release artefacts.

The resulting release will be available at https://github.com/RDFLib/rdflib/releases/tag/6.3.1

### Archiving a major release in Zenodo

Every major RDFLib release must be archived in Zenodo through the
[Zenodo GitHub integration](https://help.zenodo.org/docs/github/). Before
publishing the GitHub release, confirm that the version and release date in
`CITATION.cff` are correct and that the release-preparation pull request
containing those values has been merged. Zenodo uses `CITATION.cff` to describe
software releases from GitHub. If a `.zenodo.json` file is added in the future,
be aware that [Zenodo will use it instead of
`CITATION.cff`](https://help.zenodo.org/docs/github/describe-software/).

The repository connection is normally a one-time setup, but verify it before
each major release:

1. Sign in to [Zenodo](https://zenodo.org/) using an account with access to the
   RDFLib GitHub repository.
2. Ensure that the GitHub account is connected under **Linked accounts**.
3. Open **GitHub** from the Zenodo profile menu and click **Sync now**.
4. Find `RDFLib/rdflib` and confirm that its repository toggle is enabled. See
   Zenodo's [repository enablement
   instructions](https://help.zenodo.org/docs/github/enable-repository/) if it
   is not enabled. Once enabled, new GitHub releases are automatically ingested
   and archived by Zenodo.

After publishing the GitHub release described above:

1. Open **GitHub** from the Zenodo profile menu and select `RDFLib/rdflib`.
2. Wait for the new release to finish processing. Processing may take some time.
3. Open the release's record using the DOI displayed by Zenodo.
4. Confirm that the record has the correct RDFLib version, release date,
   creators, description, license, files, and GitHub release link. Zenodo
   assigns the published record a persistent DOI.
5. On the record page, check **External resources** > **Archived in** to verify
   its archival status. Zenodo notes that external archival may complete after
   the record itself has been created.
6. Confirm that the repository's [DOI
   link](https://doi.org/10.5281/zenodo.6845245) resolves and that the new
   release appears among the record's versions.

If processing fails, select the failed release on the repository page in
Zenodo, expand it, and inspect **Errors**. Correct any reported release metadata
problems before retrying. See Zenodo's complete [GitHub release archiving and
failure-diagnosis
guide](https://help.zenodo.org/docs/github/archive-software/github-upload/).
Zenodo creates a distinct, persistently identified record for each software
version and links it to the other versions, as described in its [versioning
documentation](https://help.zenodo.org/docs/deposit/manage-versions/).

Once this is done, announce the release at the following locations:

* Twitter: Just make a tweet from your own account linking to the latest release.
* RDFLib mailing list.
* RDFLib Gitter / matrix.org chat room.

Once this is all done, create another post-release pull request with the following changes:

* Set the just released version in `docker/latest/requirements.in` and run `task docker:prepare` to update the `docker/latest/requirements.txt` file.
* Set the version in the `pyproject.toml` file to the next minor release with a `a0` suffix to indicate alpha 0.
* Ensure the released changes from `main` are merged forward into `next`.
