# Contributing

## Development setup

```bash
git clone git@github.com:dualentry/dualentry-cli.git
cd dualentry-cli
uv sync --dev
uv run pre-commit install
```

## Dependencies

`uv.lock` is committed, and CI runs `uv sync --dev --locked`, which fails if the lockfile
is out of date with `pyproject.toml`. So whenever you add, remove, or change a dependency:

```bash
uv lock          # regenerate uv.lock
```

Commit the updated `uv.lock` alongside your `pyproject.toml` change, or CI will fail with
`The lockfile at uv.lock needs to be updated, but --locked was provided`.

To pick up newer versions of existing dependencies, run `uv lock --upgrade` deliberately —
it is not something that happens on its own. Expect to fix new `ruff` findings when you do,
since the lint config selects `ALL` rules and each `ruff` release can add more.

## Running locally

```bash
uv run dualentry --help
uv run dualentry invoices list
```

## Linting

```bash
uv run ruff check .
uv run ruff format --check .
```

## Tests

```bash
uv run pytest
uv run pytest --cov=dualentry_cli --cov-report=term-missing
```

The unit tests import the source, so they pass when the release binary lacks a module. To test the binary, build it and run the smoke test:

```bash
uv run python scripts/build.py
uv run python scripts/smoke_test.py dist/dualentry/dualentry
```

The smoke test runs `--version`, `--show-completion`, and `--help` of each command group. CI runs it for each pull request on macOS (arm64, x86_64) and Linux (x86_64).

## Pull requests

1. Create a branch from `main`
2. Make your changes
3. Ensure linting and tests pass
4. For user-facing changes, add a bullet under `## [Unreleased]` in `CHANGELOG.md`. CI fails PRs that touch `src/` without one; apply the `skip-changelog` label when the change isn't user-facing
5. If you touched dependencies, run `uv lock` and commit `uv.lock`
6. Run your change against a real API and paste the evidence under `## Artifacts` in the PR description: the commands and their output, JSON responses, before/after for writes, or screenshots of the result in the app. Unit tests mock the API client, so they can't show the CLI and the API agree. CI fails PRs that touch `src/` without a code block or screenshot there; apply the `skip-artifacts` label when there is nothing to run. Redact secrets and use test data, since this repository is public
7. Open a PR against `main`

## Releasing

Releases are triggered by publishing a GitHub Release. CI builds binaries and updates the Homebrew tap automatically.

Run `python scripts/release.py patch` (or `minor`, `major`, or an explicit version) from `main`. It:

1. Moves the `## [Unreleased]` entries in `CHANGELOG.md` under the new version heading
2. Bumps the version, commits, tags, and pushes
3. Creates the GitHub Release with those entries above the auto-generated PR list

CI will:
- Build binaries for macOS (arm64, x86_64) and Linux (x86_64)
- Stamp the version from the tag into the binary
- Run the smoke test on each binary. A binary that does not run stops the release
- Upload binaries to the GitHub Release
- Update the Homebrew tap formula with new SHA256 hashes
- Install the release with the install script, Homebrew and uv, and run the result

The `Install` workflow also runs each day, and on pull requests that change the install script or the build. It compares each installed version with the latest release:

- The install script must give the version of the latest release in each run.
- Homebrew must give that version in a daily or manual run. In a pull request and after a release, a difference gives only a warning, because the formula changes some minutes after a release.
- uv must give that version in each run that is not a pull request. In a pull request, uv installs the source of the pull request, so the workflow does not compare its version.

If the workflow fails in a daily run or after a release, it opens an issue. A release whose build fails has no binaries, so the workflow fails and opens the issue.

Users upgrade via `brew upgrade dualentry` or re-running the install script.

## Versioning

We use [Semantic Versioning](https://semver.org/):
- **Patch** (`0.1.1`) — bug fixes
- **Minor** (`0.2.0`) — new features, backward compatible
- **Major** (`1.0.0`) — breaking changes
