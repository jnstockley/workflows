# Publish Docker images and Python packages

Set up [CI](../README.md#start-with-ci) in the **consuming repository** first. The shared CI workflow builds the wheel, source distribution, and OCI archive. The publishing jobs run only after CI succeeds and download those artifacts from the same workflow run.

## Set up the destinations

- **GitHub Container Registry (GHCR)** uses the caller’s `GITHUB_TOKEN`. Give the Docker publishing job `contents: read` and `packages: write`. The image name is `ghcr.io/<owner>/<repository>` in lowercase. If the package already exists, grant the caller repository write access in the package settings. Set package visibility separately if you want public pulls.
- **Docker Hub** uses a namespace and image name plus a publish-capable token. See [Docker Hub options](#docker-hub-options) below.
- **PyPI** uses Trusted Publishing from a job defined directly in the caller’s workflow. On PyPI, register the caller’s GitHub owner, repository, workflow filename (`ci-cd.yml` in the example), and environment (`pypi`). Use a pending publisher for a project that has yet to be created. The caller grants `id-token: write` to this job. [Configure a PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/) · [Reusable workflow limitation](https://docs.pypi.org/trusted-publishers/troubleshooting/#reusable-workflows-on-github)

Configure the `docker` and `pypi` environments in the caller repository and restrict which branches or tags can deploy. Set `artifact-retention-days` on the CI job to cover any deployment wait or approval. [GitHub deployment environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)

## Example caller workflow

Save this as `.github/workflows/ci-cd.yml` in the consuming repository. Replace both instances of `SHARED_WORKFLOW_SHA` with the same full commit SHA from this repository, or the same exact immutable release tag. This example publishes to GHCR and PyPI on pushes to `main` and when a GitHub release is published in the consuming repository.

- For CI and Docker only, remove the `pypi-publish` job. Set `build-python: false` on the CI job if you also want to skip Python packaging.
- For CI and PyPI only, remove the `docker-publish` job and set `build-docker: false` on the CI job.
- For release-only publishing, remove the push clause from each publishing job’s `if` condition. Keeping the push trigger still runs CI on `main`.
- For another development branch, update the push trigger and publishing conditions, and set `publish-branch` on the Docker publishing job.

```yaml
---
name: Lint, Test, Build, and Deploy

"on":
  pull_request:
  push:
    branches: [main]
  release:
    types: [published]

permissions:
  contents: read

jobs:
  ci:
    # yamllint disable-line rule:line-length
    uses: jnstockley/workflows/.github/workflows/ci-cd.yml@SHARED_WORKFLOW_SHA

  docker-publish:
    needs: ci
    if: >-
      needs.ci.outputs.docker-artifact-id != '' &&
      ((github.event_name == 'release' && github.event.action == 'published') ||
       (github.event_name == 'push' && github.ref == 'refs/heads/main'))
    # yamllint disable-line rule:line-length
    uses: jnstockley/workflows/.github/workflows/publish-docker.yml@SHARED_WORKFLOW_SHA
    permissions:
      contents: read
      packages: write
    with:
      artifact-id: ${{ needs.ci.outputs.docker-artifact-id }}
      version-tag: ${{ needs.ci.outputs.docker-version-tag }}
      publish-ghcr: true

  pypi-publish:
    needs: ci
    if: >-
      needs.ci.outputs.python-artifact-id != '' &&
      ((github.event_name == 'release' && github.event.action == 'published') ||
       (github.event_name == 'push' && github.ref == 'refs/heads/main'))
    runs-on: ubuntu-latest
    environment: pypi
    concurrency:
      group: pypi-publish-${{ github.event.release.tag_name || github.run_id }}
    permissions:
      id-token: write
    steps:
      - name: Download built distributions
        # v8.0.2
        uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
        with:
          artifact-ids: ${{ needs.ci.outputs.python-artifact-id }}
          path: dist/
          digest-mismatch: error
      - name: Check which distributions PyPI already has
        id: files
        run: |
          python3 - <<'PY'
          import hashlib
          import json
          import os
          from email.parser import BytesParser
          from pathlib import Path
          from urllib.error import HTTPError
          from urllib.parse import quote
          from urllib.request import urlopen
          from zipfile import ZipFile

          dist = Path("dist")
          wheel, = dist.glob("*.whl")
          sdist, = dist.glob("*.tar.gz")
          with ZipFile(wheel) as archive:
              metadata, = (name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
              package = BytesParser().parsebytes(archive.read(metadata))
          name = quote(package["Name"], safe="")
          version = quote(package["Version"], safe="")
          try:
              with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as response:
                  published = {file["filename"]: file["digests"]["sha256"] for file in json.load(response)["urls"]}
          except HTTPError as error:
              if error.code != 404:
                  raise
              published = {}

          pending = []
          for file in (wheel, sdist):
              if file.name not in published:
                  pending.append(file)
                  continue
              with file.open("rb") as distribution:
                  digest = hashlib.file_digest(distribution, "sha256").hexdigest()
              if published[file.name] != digest:
                  raise SystemExit(f"PyPI already has {file.name} with a different SHA-256.")
              file.unlink()
          with open(os.environ["GITHUB_OUTPUT"], "a") as output:
              print(f"publish={'true' if pending else 'false'}", file=output)
          PY
      - name: Publish to PyPI
        if: steps.files.outputs.publish == 'true'
        # release/v1
        # yamllint disable-line rule:line-length
        uses: pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086
```

## Docker Hub options

Add these inputs to the `docker-publish` job’s existing `with` block and map the Docker Hub secrets. Keep the artifact ID and version-tag inputs from the example.

```yaml
    with:
      artifact-id: ${{ needs.ci.outputs.docker-artifact-id }}
      version-tag: ${{ needs.ci.outputs.docker-version-tag }}
      docker-hub-image: your-docker-namespace/your-image
      update-docker-hub-description: true
    secrets:
      docker-hub-username: ${{ secrets.DOCKER_HUB_USERNAME }}
      docker-hub-token: ${{ secrets.DOCKER_HUB_TOKEN }}
```

The description update is optional and uses the caller repository’s description and README. For Docker Hub only, omit `publish-ghcr` and `packages: write`. To publish to both registries, keep `publish-ghcr: true` and its permissions alongside the Docker Hub inputs.

## Versions and retries

- **Development versions** use the checkout commit’s UTC timestamp and the workflow run ID. Docker updates `dev` only while the build’s commit is still the configured publishing branch’s head.
- **Release versions** come from the caller’s GitHub release tag. When publishing both formats, use a tag compatible with both Docker and Python packaging, such as `v1.2.3` or `v1.2.3rc1`. The package drops the leading `v` and Docker keeps the original tag. The most recently published stable release can update `latest`, and the most recently published prerelease can update `testing`. If the caller automates release creation and relies on the `release` trigger, use a GitHub App installation token or a personal access token for that release event. [GitHub workflow-triggering tokens](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow)
- **Partial publication** is best retried with **Re-run failed jobs** so the original artifacts remain available. The PyPI example checks the SHA-256 of already-published files, then uploads any remaining files. Docker skips an existing release tag when its digest matches. Both paths fail on conflicting content. Use a new release version for corrected content. [PyPI upload troubleshooting](https://docs.pypi.org/publishing/troubleshooting/)
- **Expired artifacts** require a fresh CI build. A rebuild can produce different bytes, so keep the original artifacts until publication is complete. Where supported, enable registry-side immutability for Docker release version tags while allowing `dev`, `latest`, and `testing` to move. [Docker Hub immutable tags](https://docs.docker.com/docker-hub/repos/manage/hub-images/immutable-tags/)
