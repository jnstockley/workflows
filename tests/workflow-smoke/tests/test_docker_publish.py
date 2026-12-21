import os
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest


@pytest.fixture
def publish(tmp_path, monkeypatch):
    workflow = (
        Path(__file__).resolve().parents[3] / ".github/workflows/publish-docker.yml"
    ).read_text()
    step = workflow.split("      - name: Publish Docker tags\n", 1)[1]
    script = dedent(step.split("        run: |\n", 1)[1].split("\n      - ", 1)[0])
    commands = {
        "gh": """
            if [[ "$GITHUB_EVENT_NAME" == push ]]; then
              printf '%s\n' "$BRANCH_HEAD"
            else
              printf '[[{"id":%s,"draft":false,"prerelease":%s,"published_at":"2026-01-01"}]]\n' \
                "$CURRENT_RELEASE" "$PRERELEASE"
            fi
        """,
        "skopeo": """
            case "$1" in
              inspect)
                case "${!#}" in
                  oci-archive:*) printf '%s' source ;;
                  *)
                    case "$REGISTRY_RESULT" in
                      same) printf '%s' source ;;
                      different) printf '%s' changed ;;
                      missing) echo 'manifest unknown' >&2; exit 1 ;;
                      denied) echo 'authentication required' >&2; exit 1 ;;
                    esac
                    ;;
                esac
                ;;
              manifest-digest) cat "$2" ;;
              copy)
                [[ "$2 $3" == '--all --preserve-digests' ]] || exit 1
                printf '%s\n' "${!#}" >> "$RUNNER_TEMP/copies"
                ;;
              *) exit 2 ;;
            esac
        """,
    }
    for name, body in commands.items():
        executable = tmp_path / name
        executable.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + dedent(body))
        executable.chmod(0o755)

    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    for name, value in {
        "GITHUB_EVENT_NAME": "release",
        "GITHUB_REPOSITORY": "Owner/Image",
        "GITHUB_SHA": "head",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "RUNNER_TEMP": str(tmp_path),
        "OCI_ARCHIVE": str(tmp_path / "test-image.tar"),
        "PUBLISH_GHCR": "true",
        "DOCKER_HUB_IMAGE": "owner/image",
        "VERSION_TAG": "v1.2.3",
        "PUBLISH_BRANCH": "main",
        "RELEASE_ID": "7",
        "CURRENT_RELEASE": "7",
        "PRERELEASE": "false",
        "REGISTRY_RESULT": "missing",
        "BRANCH_HEAD": "head",
    }.items():
        monkeypatch.setenv(name, value)

    def run(**overrides):
        for name, value in overrides.items():
            monkeypatch.setenv(name, value)
        result = subprocess.run(
            ["bash", "-e", "-o", "pipefail", "-c", script],
            capture_output=True,
            text=True,
            check=False,
        )
        copies = tmp_path / "copies"
        return result, copies.read_text().splitlines() if copies.exists() else []

    return run


def targets(*tags):
    return [
        f"docker://{registry}/owner/image:{tag}"
        for tag in tags
        for registry in ("ghcr.io", "docker.io")
    ]


@pytest.mark.parametrize(
    ("overrides", "tags"),
    [
        ({}, ("v1.2.3", "latest")),
        ({"REGISTRY_RESULT": "same"}, ("latest",)),
        ({"CURRENT_RELEASE": "8"}, ("v1.2.3",)),
        ({"PRERELEASE": "true"}, ("v1.2.3", "testing")),
        ({"GITHUB_EVENT_NAME": "push"}, ("v1.2.3", "dev")),
        ({"GITHUB_EVENT_NAME": "push", "BRANCH_HEAD": "new"}, ("v1.2.3",)),
    ],
)
def test_publisher_selects_version_and_channel(publish, overrides, tags):
    result, copies = publish(**overrides)
    assert result.returncode == 0, result.stderr
    assert copies == targets(*tags)


@pytest.mark.parametrize(
    ("state", "message"),
    [("different", "different digest"), ("denied", "authentication required")],
)
def test_publisher_refuses_conflict_or_registry_error(publish, state, message):
    result, copies = publish(REGISTRY_RESULT=state)
    assert result.returncode != 0
    assert message in result.stdout + result.stderr
    assert copies == []
