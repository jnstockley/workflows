# Repository Guidelines

## Project structure

- `.github/workflows/ci-cd.yml` runs caller CI and builds Python and OCI artifacts. `publish-docker.yml` publishes the OCI artifact.
- `.github/workflows/workflow-smoke.yml` runs the PR smoke checks. Its fixture and the release and publication regression tests live in `tests/workflow-smoke/`.
- `.github/workflows/release-labels.yml` validates PR labels. `.github/workflows/release-workflows.yml` calls `.github/scripts/release-workflows.py` to tag and publish the shared workflows.
- `renovate.json` controls dependency updates. `.github/rulesets/main-smoke-check.json` defines the checks and approvals on `main`.

## Local development

From the repository root, use uv and Python 3.12 to run the fixture checks. Match the uv version pinned in `.github/workflows/ci-cd.yml` when verifying the hosted configuration.

```bash
uv sync --project tests/workflow-smoke --locked --python 3.12
uv run --project tests/workflow-smoke --no-sync ruff check .
uv run --project tests/workflow-smoke --no-sync ruff format --check .
(
    cd tests/workflow-smoke
    uv run --no-sync python -m pytest -ra --strict-config --strict-markers --cov=src --cov-branch
    uv build --no-sources
)
```

For workflow changes, run the same actionlint command as [`workflow-smoke.yml`](.github/workflows/workflow-smoke.yml). The current pin needs the narrow exception for GitHub’s `concurrency.queue` field.

```bash
actionlint -ignore 'unexpected key "queue" for "concurrency" section' .github/workflows/*.yml
yamllint --strict .github/workflows .yamllint.yml tests/workflow-smoke/check-yaml.yml
```

## Style and compatibility

Use two-space indentation in YAML, four spaces in Python, and lowercase kebab-case for workflow filenames and inputs. Pin third-party actions to full commit SHAs and keep the version comments. Treat reusable workflow inputs, secrets, and outputs as caller-facing interfaces. Update [`README.md`](README.md) and the [publishing example](docs/publishing.md) when those interfaces change.

Keep smoke tests under `tests/workflow-smoke/tests/`, with `test_*.py` filenames and `test_*` functions. Keep the PR smoke workflow read-only and use test doubles for GitHub or registry calls that would publish. The fixture reports branch coverage without a configured minimum.

## Pull requests

Use short, imperative commit subjects. Describe caller impact and checks run in the PR. The `main` ruleset requires an up-to-date branch, an approving review, and passing **Workflow smoke checks** and **Release label** checks. Changes to [owned paths](.github/CODEOWNERS) require a code owner’s approval. Apply at least one of `major`, `minor`, or `patch`. See the [release instructions](README.md#release-a-workflow-version) for examples.
