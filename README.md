# Shared GitHub Actions workflows

Use these workflows to lint and test a Python project, build a wheel and source distribution, and build a multi-platform Docker image. Lint, test, and build run in parallel. Publishing is optional and runs after CI succeeds.

| Workflow | Use it to |
| --- | --- |
| [`ci-cd.yml`](.github/workflows/ci-cd.yml) | Run Python CI and produce Python and OCI artifacts. |
| [`publish-docker.yml`](.github/workflows/publish-docker.yml) | Publish the OCI artifact to GHCR, Docker Hub, or both. |
| [PyPI and Docker publishing guide](docs/publishing.md) | Add publishing to the consuming repository, including PyPI Trusted Publishing. |

## Start with CI

1. In the consuming repository, commit a `pyproject.toml` and `uv.lock` with Ruff, pytest, and pytest-cov in the default dependency groups. For Python packaging, the project must support setting its version via `uv version`. For Docker builds, include a `Dockerfile`.
2. Save the example below as `.github/workflows/ci-cd.yml`. Replace `SHARED_WORKFLOW_SHA` with the full commit SHA of a published workflow version, or use an exact immutable release tag.
3. Open a pull request and check the lint, test, and build jobs. Download the build artifacts from that workflow run. When you’re ready to publish, use the [publishing guide](docs/publishing.md).

```yaml
---
name: Python CI

"on":
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  ci:
    uses: jnstockley/workflows/.github/workflows/ci-cd.yml@SHARED_WORKFLOW_SHA
```

The public shared repository supports public and private consuming repositories across owners. The consumer’s GitHub Actions policy must allow the shared workflow and the actions it calls. [GitHub reusable workflow access](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations#access-to-reusable-workflows)

## Configure CI

Add inputs under `jobs.ci.with`. For a package-only build, set `build-docker: false`. For an image-only build, set `build-python: false`. Both options keep Python lint and tests enabled.

| Input | Default | What it controls |
| --- | --- | --- |
| `project-directory` | `.` | Path from the caller repository root to the project. Tests and packaging run here. |
| `python-version` | Version discovery | An explicit version selects the interpreter for uv even when the project has a different `.python-version`. |
| `lint-command` | Ruff, ShellCheck, shfmt, and yamllint | The default runs from the checkout root. A replacement command starts in `project-directory`. |
| `test-command` | pytest with branch coverage | Uses pytest discovery, strict config and markers, and coverage for `src`. Writes `coverage.xml` and `junit.xml` in the project directory. |
| `build-python` | `true` | Build and upload a wheel and source distribution. |
| `build-docker` | `true` | Build and upload an OCI archive. |
| `artifact-retention-days` | `7` | Retention for both build artifacts, subject to the caller repository’s limit. |
| `dockerfile` | `Dockerfile` | Dockerfile path relative to the project directory. The build context is the project directory. |
| `docker-platforms` | `linux/amd64,linux/arm64` | Comma-separated build platforms. |
| `docker-hardened-images` | `false` | Sign in to `dhi.io` to pull base images. |

Ruff checks lint and formatting with Git ignore filtering disabled. ShellCheck and shfmt check tracked shell files, including supported extensionless scripts with a shebang. Yamllint checks tracked YAML files. Dockerfiles can use the `VERSION` build argument.

Map optional secrets explicitly under `jobs.ci.secrets`. Use `codecov-token` to upload coverage when the test command produces `coverage.xml`. For Docker Hardened Images, set `docker-hardened-images: true` and map `dhi-username` and a pull-only `dhi-token`. Fork and Dependabot PRs skip the Docker build when DHI authentication is enabled. Lint, tests, and any enabled Python build still run.

The workflow exposes `python-artifact-id`, `docker-artifact-id`, and `docker-version-tag` through `needs.ci.outputs`. Check the relevant artifact ID before publishing so disabled or skipped builds also skip deployment.

## Maintain this repository

### Set up GitHub

1. Push the initial files to `main` and make sure `main` is the default branch. Create the PR labels `major`, `minor`, and `patch` if they are missing.
2. Add a second code owner with write access to [`.github/CODEOWNERS`](.github/CODEOWNERS) if the current owner opens their own PRs. PR authors need another reviewer, and changes to the workflows, smoke fixture, or other owned paths need a code owner’s approval.
3. Open a labeled test PR and confirm **Workflow smoke checks** and **Release label** appear and pass. Import [`main-smoke-check.json`](.github/rulesets/main-smoke-check.json) under **Settings → Rulesets → New ruleset → Import a ruleset**. It requires both checks, an up-to-date branch, and one approving review. New changes can invalidate approval. [Import a GitHub ruleset](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/managing-rulesets-for-a-repository#importing-a-ruleset)
4. Install the [Mend Renovate GitHub App](https://github.com/apps/renovate) for this repository after the ruleset is active. For local checks and contribution conventions, see [`AGENTS.md`](AGENTS.md).

The read-only [smoke workflow](.github/workflows/workflow-smoke.yml) runs on PRs, including Renovate PRs. It checks workflow syntax, runs lint and tests, installs the built wheel, checks the source archive, and verifies the AMD64 and ARM64 manifests and their digest after an OCI copy. Tests exercise the Docker publisher and release script with test doubles. Authenticated publishing and integrations require separate verification.

### Renovate policy

[`renovate.json`](renovate.json) waits for a verifiable dependency release timestamp at least seven days old. Eligible minor, patch, and digest PRs can automerge after required checks and approval. Renovate proposes patches separately so a `0.x` minor update awaiting review does not hold back an eligible patch.

A dependency’s major updates, minor updates while on `0.x`, and same-tag GitHub Action digest changes require a manual merge. An upstream tag can move after its original release timestamp, so that timestamp cannot establish the age of a new action SHA. The smoke fixture also uses a seven-day cutoff for uv dependency resolution.

Renovate applies `dependencies`, `renovate`, and `renovate::<updateType>` labels where applicable, along with `github_actions` or `python` for those categories. Vulnerability alerts get `renovate::security`. Minor, patch, and digest dependency PRs receive the workflow release label `patch`. Add a release label manually to PRs without one.

### Release a workflow version

Enable **Settings → General → Releases → Enable release immutability**. The workflow files ship in the tagged commit, and GitHub locks that tag when the release is published. [GitHub immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)

For the first release, go to **Actions → Release workflows → Run workflow**, select `main`, and enter an exact version such as `v1.0.0`. Use that same option whenever you want to select the new version yourself.

Every PR to `main` needs at least one release label. These examples start from `v1.1.1`.

| Label | Use for | Next version |
| --- | --- | --- |
| `major` | Changes that break callers | `v2.0.0` |
| `minor` | Backward-compatible features | `v1.2.0` |
| `patch` | Fixes, compatible dependency updates, and internal work | `v1.1.2` |

After the first release, a push to `main` checks for changes to either reusable workflow since the latest stable release. The [release script](.github/scripts/release-workflows.py) uses the labels that were present when those PRs merged. If several changes are pending, it applies one bump using the highest label. Internal-only changes, such as the smoke fixture or documentation, produce no release.

If GitHub has yet to return the merged PR or its timeline, rerun the failed job or dispatch **Release workflows** with the tag blank. If a reusable workflow change reached `main` without a labeled PR, enter an exact newer tag to release it manually. To review release notes first, create a GitHub release draft from the intended commit on `main` and publish it when ready.
