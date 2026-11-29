"""Replays recorded GitHub responses through the real GitHubService, with no network."""

import json
from pathlib import Path

import httpx

from app.services.github_service import GitHubService

FIXTURE_DIR = Path(__file__).parent / "fixtures"

# The only metadata fields the scorer reads (app/services/metrics_service.py)
METADATA_FIELDS = (
    "full_name",
    "pushed_at",
    "stargazers_count",
    "forks_count",
    "open_issues_count",
    "size",
)


def fixture_path(slug: str) -> Path:
    return FIXTURE_DIR / (slug.replace("/", "__") + ".json")


def load_fixture(slug: str) -> dict:
    return json.loads(fixture_path(slug).read_text(encoding="utf-8"))


def _transport(slug: str, data: dict) -> httpx.MockTransport:
    base = f"/repos/{slug}"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == base:
            return httpx.Response(200, json=data["metadata"])
        if path == f"{base}/languages":
            return httpx.Response(200, json=data["languages"])
        if path == f"{base}/contributors":
            return httpx.Response(200, json=[{}] * data["contributor_count"])
        if path == f"{base}/commits":
            return httpx.Response(200, json=[{}] * data["recent_commit_count"])
        if path == f"{base}/contents/.github/workflows":
            return httpx.Response(200, json=data["workflow_contents"])
        if path in (f"{base}/contents/", f"{base}/contents"):
            return httpx.Response(200, json=data["root_contents"])
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.MockTransport(handler)


def replay_service(slug: str, data: dict) -> GitHubService:
    """A GitHubService whose HTTP client answers from the fixture."""
    service = GitHubService(token="replay-only")
    service._client = httpx.AsyncClient(transport=_transport(slug, data))
    return service
