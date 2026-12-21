"""Publish a version chosen manually or by merged pull request labels."""

import json
import os
import re
import subprocess
import sys

WORKFLOWS = (
    ".github/workflows/ci-cd.yml",
    ".github/workflows/publish-docker.yml",
)
VERSION_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
RELEASE_LABELS = ("major", "minor", "patch")


def command(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()


def github_list(endpoint: str) -> list[dict]:
    pages = json.loads(command("gh", "api", "--paginate", "--slurp", endpoint))
    return [item for page in pages for item in page]


def parse_version(tag: str) -> tuple[int, int, int] | None:
    match = VERSION_TAG.fullmatch(tag)
    if match:
        major, minor, patch = match.groups()
        return int(major), int(minor), int(patch)
    return None


def labels_at_merge(number: int) -> set[str]:
    labels: set[str] = set()
    for entry in github_list(f"repos/{{owner}}/{{repo}}/issues/{number}/timeline"):
        event = entry["event"]
        if event == "merged":
            return labels.intersection(RELEASE_LABELS)
        if event == "labeled":
            labels.add(entry["label"]["name"])
        if event == "unlabeled":
            labels.discard(entry["label"]["name"])
    sys.exit(
        f"GitHub has not returned a merge event for PR #{number}. Retry the release."
    )


def release_bump(previous_ref: str, current_ref: str) -> str | None:
    commits = command(
        "git",
        "log",
        "--first-parent",
        "--format=%H",
        f"{previous_ref}..{current_ref}",
        "--",
        *WORKFLOWS,
    ).splitlines()
    if not commits:
        print("No reusable workflow changes since the latest stable release.")
        return None

    release_labels = set()
    for commit in commits:
        pull_requests = [
            pr
            for pr in github_list(f"repos/{{owner}}/{{repo}}/commits/{commit}/pulls")
            if pr["merged_at"] and pr["base"]["ref"] == "main"
        ]
        if not pull_requests:
            sys.exit(
                f"No merged PR found for {commit[:12]}. Retry the release, or "
                "publish an exact manual tag if this was a direct push."
            )
        for pr in pull_requests:
            labels = labels_at_merge(pr["number"])
            if not labels:
                sys.exit(
                    f"PR #{pr['number']} had no release label at merge. "
                    "Publish an exact manual tag to include this change."
                )
            release_labels.update(labels)

    return next(label for label in RELEASE_LABELS if label in release_labels)


def bump_version(version: tuple[int, int, int], label: str) -> str:
    major, minor, patch = version
    if label == "major":
        return f"v{major + 1}.0.0"
    if label == "minor":
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


def main() -> None:
    head = command("git", "rev-parse", "HEAD")
    manual = os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
    requested_tag = os.environ.get("REQUESTED_TAG", "")
    requested_version = parse_version(requested_tag) if manual else None
    if manual and requested_tag and requested_version is None:
        sys.exit("Enter a release tag in vMAJOR.MINOR.PATCH form, such as v1.1.0.")
    if manual and head != os.environ["GITHUB_SHA"]:
        sys.exit(
            "main advanced after dispatch. Run the release again from the current main."
        )

    releases = {
        release["tag_name"]: release
        for release in github_list("repos/{owner}/{repo}/releases?per_page=100")
    }
    versions = {
        version: tag
        for tag, release in releases.items()
        if not release["draft"]
        and not release["prerelease"]
        and (version := parse_version(tag))
    }
    latest_version = max(versions, default=None)
    latest_tag = versions[latest_version] if latest_version is not None else None

    if latest_tag:
        previous_ref = f"refs/tags/{latest_tag}"
        ancestor = subprocess.run(
            ("git", "merge-base", "--is-ancestor", previous_ref, head), check=False
        )
        if ancestor.returncode == 1:
            sys.exit(
                f"The latest release {latest_tag} is outside the current main history."
            )
        ancestor.check_returncode()

    if requested_version is not None:
        if latest_version is not None and requested_version <= latest_version:
            sys.exit(f"The requested version must be newer than {latest_tag}.")
        tag = requested_tag
    else:
        if latest_version is None:
            if manual:
                sys.exit("Enter an exact tag to publish the first release.")
            print("Create the first release manually to enable automatic releases.")
            return
        previous_ref = f"refs/tags/{versions[latest_version]}"
        bump = release_bump(previous_ref, head)
        if bump is None:
            return
        tag = bump_version(latest_version, bump)
        print(f"Release labels select a {bump} bump from {latest_tag} to {tag}.")

    if tag in releases or command("git", "tag", "--list", tag):
        sys.exit(f"{tag} is already used by a release, draft, or Git tag.")

    args = ["gh", "release", "create", tag, "--target", head, "--generate-notes"]
    if latest_tag:
        args.extend(("--notes-start-tag", latest_tag))
    subprocess.run(args, check=True)


if __name__ == "__main__":
    main()
