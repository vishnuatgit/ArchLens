"""Guards for the supply-chain rules: pinned actions, no stored credentials, least privilege."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_FILES = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
ACTION_FILE = ROOT / "action.yml"
SHA_PIN = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")

# Checkout steps that may keep the token on disk, as "workflow-file:job" (none today: the
# job that moves the v1 tag uses the REST API and has no checkout at all)
PERSIST_CREDENTIALS_ALLOWED: set[str] = set()


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _steps(path: Path):
    doc = _load(path)
    if path == ACTION_FILE:
        yield "action", doc["runs"]["steps"]
        return
    for job_id, job in doc["jobs"].items():
        yield job_id, job.get("steps", [])


def test_there_are_workflows_to_check():
    names = {p.name for p in WORKFLOW_FILES}
    assert {
        "ci.yml",
        "release.yml",
        "codeql.yml",
        "scorecard.yml",
        "dependency-review.yml",
    } <= names


@pytest.mark.parametrize("path", [*WORKFLOW_FILES, ACTION_FILE], ids=lambda p: p.name)
def test_every_action_is_local_or_pinned_to_a_full_commit_sha(path):
    for job_id, steps in _steps(path):
        for step in steps:
            uses = step.get("uses")
            if uses is None or uses == "./":
                continue
            assert SHA_PIN.match(
                uses
            ), f"{path.name}:{job_id}: {uses} is not pinned to a 40-hex SHA"


@pytest.mark.parametrize("path", [*WORKFLOW_FILES, ACTION_FILE], ids=lambda p: p.name)
def test_pinned_actions_name_their_version_in_a_comment(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.search(r"\buses:\s+\S+@[0-9a-f]{40}", line):
            assert re.search(r"#\s*v\d+\.\d+\.\d+\s*$", line), f"{path.name}: {line.strip()}"


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.name)
def test_every_checkout_drops_the_token_after_cloning(path):
    for job_id, steps in _steps(path):
        for step in steps:
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                persists = step.get("with", {}).get("persist-credentials")
                if f"{path.name}:{job_id}" in PERSIST_CREDENTIALS_ALLOWED:
                    continue
                assert persists is False, f"{path.name}:{job_id} keeps the token on disk"


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.name)
def test_every_workflow_declares_top_level_permissions(path):
    doc = _load(path)
    assert "permissions" in doc, f"{path.name} has no top-level permissions"
    top = doc["permissions"]
    assert top in (
        {},
        {"contents": "read"},
    ), f"{path.name}: top-level permissions must be none or contents: read"


def test_powerful_permissions_are_limited_to_the_jobs_that_need_them():
    allowed = {
        ("write", "id-token"): {
            "release.yml:build",
            "release.yml:publish-pypi",
            "scorecard.yml:analysis",
        },
        ("write", "attestations"): {"release.yml:build"},
        ("write", "contents"): {"release.yml:move-major-tag"},
        ("write", "security-events"): {"codeql.yml:analyze", "scorecard.yml:analysis"},
        ("write", "pull-requests"): set(),
    }
    for path in WORKFLOW_FILES:
        for job_id, job in _load(path)["jobs"].items():
            for scope, level in (job.get("permissions") or {}).items():
                if level == "write":
                    assert f"{path.name}:{job_id}" in allowed.get(
                        ("write", scope), set()
                    ), f"{path.name}:{job_id} has {scope}: write"


def test_release_publishes_only_version_tags_and_only_after_the_build():
    jobs = _load(ROOT / ".github" / "workflows" / "release.yml")["jobs"]
    assert "startsWith(github.event.release.tag_name, 'v')" in jobs["build"]["if"]
    assert jobs["publish-pypi"]["needs"] == "build"
    assert "startsWith(github.event.release.tag_name, 'v')" in jobs["publish-pypi"]["if"]
    major = jobs["move-major-tag"]
    assert "publish-pypi" in major["needs"]
    assert "!github.event.release.prerelease" in major["if"]
    assert "startsWith(github.event.release.tag_name, 'v1.')" in major["if"]


def test_release_attests_build_provenance_and_pins_the_build_tools():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "actions/attest-build-provenance@" in text
    assert re.search(r"pip install build==\d+\.\d+\.\d+ twine==\d+\.\d+\.\d+", text)


def test_action_scripts_never_interpolate_inputs():
    for step in _load(ACTION_FILE)["runs"]["steps"]:
        run = step.get("run", "")
        assert "${{ inputs." not in run, step.get("name")
        assert "${{ steps." not in run, step.get("name")
        if run:
            assert "set -euo pipefail" in run, step.get("name")


def test_action_never_prints_the_token():
    for step in _load(ACTION_FILE)["runs"]["steps"]:
        assert not re.search(r"echo[^\n]*\$\{?GITHUB_TOKEN", step.get("run", ""))


def test_dependabot_keeps_the_pinned_actions_current():
    config = _load(ROOT / ".github" / "dependabot.yml")
    ecosystems = {u["package-ecosystem"] for u in config["updates"]}
    assert {"github-actions", "pip"} <= ecosystems
