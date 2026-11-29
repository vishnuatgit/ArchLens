"""Checks for the PyPI package and its release workflow (no network, no build)."""

import importlib.util
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
RELEASE = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8"))


def test_distribution_is_archlens_cli_with_the_archlens_command():
    project = PYPROJECT["project"]
    assert project["name"] == "archlens-cli"
    assert project["scripts"] == {"archlens": "app.cli:app"}
    assert project["readme"] == "README.md"
    assert project["license"] == "MIT"
    assert project["requires-python"] == ">=3.11"
    assert {"Homepage", "Issues", "Source"} <= set(project["urls"])


def test_cli_dependencies_exclude_the_web_stack_which_is_an_extra():
    deps = " ".join(PYPROJECT["project"]["dependencies"])
    for needed in ("typer", "rich", "httpx", "sqlalchemy", "pydantic-settings"):
        assert needed in deps
    for web in ("fastapi", "uvicorn", "jinja2", "alembic"):
        assert web not in deps
    server = " ".join(PYPROJECT["project"]["optional-dependencies"]["server"])
    assert "fastapi" in server and "alembic" in server


def test_wheel_packages_leave_out_the_web_app_and_tests():
    packages = PYPROJECT["tool"]["setuptools"]["packages"]
    assert packages == ["app", "app.models", "app.repositories", "app.services"]


def test_build_hook_drops_only_web_only_modules():
    pytest.importorskip("setuptools")  # absent from a bare Python 3.12 environment
    spec = importlib.util.spec_from_file_location("archlens_setup_hook", ROOT / "setup.py")
    source = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert spec is not None
    # The hook is data plus a filter; check the data without running setuptools' setup()
    namespace: dict = {}
    exec(
        compile(source.replace("setup(cmdclass", "_ = dict(cmdclass"), "setup.py", "exec"),
        namespace,
    )
    hook = namespace["BuildPy"]
    web_only = namespace["WEB_ONLY_MODULES"]
    assert ("app.services", "charts") in web_only
    assert ("app", "cli") not in web_only

    # Every module the CLI imports is still shipped
    shipped = {("app", "cli"), ("app.services", "analysis_service"), ("app", "config")}
    assert not shipped & web_only
    assert hook.__name__ == "BuildPy"


def test_release_workflow_publishes_with_trusted_publishing_from_a_separate_job():
    assert list(RELEASE[True]) == ["release"]  # PyYAML reads the key `on` as True
    assert RELEASE["permissions"] == {}  # each job asks for its own
    jobs = RELEASE["jobs"]
    assert jobs["publish-pypi"]["needs"] == "build"
    assert jobs["publish-pypi"]["environment"] == "pypi"
    assert jobs["publish-pypi"]["permissions"]["id-token"] == "write"
    uses = [s.get("uses", "") for s in jobs["publish-pypi"]["steps"]]
    assert any(u.startswith("pypa/gh-action-pypi-publish@") for u in uses)
    # Only the publish job (Trusted Publishing) and the build job (provenance attestation) get a
    # token; the tag-moving job never does
    assert {n for n, j in jobs.items() if "id-token" in (j.get("permissions") or {})} == {
        "build",
        "publish-pypi",
    }


def test_only_the_major_tag_job_can_write_contents():
    jobs = RELEASE["jobs"]
    writers = [
        n for n, j in jobs.items() if (j.get("permissions") or {}).get("contents") == "write"
    ]
    assert writers == ["move-major-tag"]
    assert "publish-pypi" in jobs["move-major-tag"]["needs"]
