import runpy
from pathlib import Path

import pytest


@pytest.fixture
def release():
    script = (
        Path(__file__).resolve().parents[3] / ".github/scripts/release-workflows.py"
    )
    return runpy.run_path(str(script))["release_bump"].__globals__


@pytest.mark.parametrize(
    ("label", "expected"),
    [("major", "v2.0.0"), ("minor", "v1.2.0"), ("patch", "v1.1.2")],
)
def test_bump_version(release, label, expected):
    assert release["bump_version"]((1, 1, 1), label) == expected


def test_uses_labels_from_before_merge(release, monkeypatch):
    monkeypatch.setitem(
        release,
        "github_list",
        lambda _: [
            {"event": "labeled", "label": {"name": "major"}},
            {"event": "unlabeled", "label": {"name": "major"}},
            {"event": "labeled", "label": {"name": "patch"}},
            {"event": "merged"},
            {"event": "unlabeled", "label": {"name": "patch"}},
        ],
    )
    assert release["labels_at_merge"](1) == {"patch"}


def test_no_release_for_internal_only_changes(release, monkeypatch):
    monkeypatch.setitem(release, "command", lambda *_: "")
    assert release["release_bump"]("base", "head") is None


def test_missing_pr_blocks_release_with_actionable_error(release, monkeypatch):
    monkeypatch.setitem(release, "command", lambda *_: "test-sha")
    monkeypatch.setitem(release, "github_list", lambda _: [])
    with pytest.raises(SystemExit, match="No merged PR found for test-sha"):
        release["release_bump"]("base", "head")


def test_missing_label_blocks_release_with_actionable_error(release, monkeypatch):
    monkeypatch.setitem(release, "command", lambda *_: "test-sha")
    monkeypatch.setitem(
        release,
        "github_list",
        lambda _: [{"number": 7, "merged_at": "date", "base": {"ref": "main"}}],
    )
    monkeypatch.setitem(release, "labels_at_merge", lambda _: set())
    with pytest.raises(SystemExit, match="PR #7 had no release label at merge"):
        release["release_bump"]("base", "head")
