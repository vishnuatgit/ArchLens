"""Records the GitHub responses the scorer reads, trimmed to the fields it uses.

Usage (needs a token only to avoid the anonymous rate limit; it is never written anywhere):
    GITHUB_TOKEN=$(gh auth token) python -m evals.record
"""

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta

from app.services.github_service import GitHubService
from evals.replay import FIXTURE_DIR, METADATA_FIELDS, fixture_path

LABELS = FIXTURE_DIR.parent / "labels.json"


def _entries(items: list[dict]) -> list[dict]:
    return [{"name": i.get("name", ""), "type": i.get("type", "")} for i in items]


async def record(github: GitHubService, slug: str, recorded_at: datetime) -> dict:
    owner, repo = slug.split("/")
    since = (recorded_at - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    metadata = await github.fetch_repo_metadata(owner, repo)
    languages = await github.fetch_languages(owner, repo)
    contributors = await github.fetch_contributors(owner, repo)
    root = await github.fetch_contents(owner, repo, "")
    commits = await github.fetch_recent_commits(owner, repo, since_iso=since)
    workflows = await github.fetch_contents(owner, repo, ".github/workflows")
    return {
        "recorded_at": recorded_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metadata": {k: metadata.get(k) for k in METADATA_FIELDS},
        "languages": languages,
        "contributor_count": len(contributors),
        "recent_commit_count": len(commits),
        "root_contents": _entries(root),
        "workflow_contents": _entries(workflows),
    }


async def main() -> None:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GITHUB_TOKEN (for example GITHUB_TOKEN=$(gh auth token)).")
    labels = json.loads(LABELS.read_text(encoding="utf-8"))["repos"]
    github = GitHubService(token=token)
    recorded_at = datetime.now(UTC).replace(microsecond=0)
    try:
        for slug in labels:
            data = await record(github, slug, recorded_at)
            fixture_path(slug).write_text(
                json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            print(f"recorded {slug}")
    finally:
        await github.aclose()


if __name__ == "__main__":
    asyncio.run(main())
