"""Scores the labelled fixture repositories offline and measures how well the scores separate them.

Run from the repository root:
    python -m evals.evaluate
"""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from app.services import metrics_service
from app.services.github_service import GitHubNotFoundError
from app.services.metrics_service import MetricsService
from evals.replay import load_fixture, replay_service

LABELS = Path(__file__).parent / "labels.json"
DIMENSIONS = (
    "documentation",
    "activity",
    "organization",
    "community",
    "maintainability",
    "security",
    "code_quality",
)


def _frozen_datetime(moment: datetime):
    """A datetime whose now() is the recording time, so push recency does not age."""

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment if tz else moment.replace(tzinfo=None)

    return Frozen


async def score_repo(slug: str, profile: str) -> dict:
    """Fetches the recorded responses through GitHubService, then scores them like AnalysisService."""
    data = load_fixture(slug)
    owner, repo = slug.split("/")
    github = replay_service(slug, data)
    try:
        metadata = await github.fetch_repo_metadata(owner, repo)
        languages = await github.fetch_languages(owner, repo)
        contributors = await github.fetch_contributors(owner, repo)
        root = await github.fetch_contents(owner, repo, "")
        commits = await github.fetch_recent_commits(owner, repo, since_iso="")
        workflows = await github.fetch_contents(owner, repo, ".github/workflows")
    except GitHubNotFoundError as exc:  # a fixture missing an endpoint is a recording bug
        raise RuntimeError(f"fixture for {slug} is incomplete: {exc}") from exc
    finally:
        await github.aclose()

    recorded_at = datetime.fromisoformat(data["recorded_at"].replace("Z", "+00:00")).astimezone(UTC)
    with patch.object(metrics_service, "datetime", _frozen_datetime(recorded_at)):
        report = MetricsService().calculate_overall_report(
            metadata=metadata,
            languages=languages,
            root_contents=root,
            contributor_count=len(contributors),
            recent_commits=commits,
            workflow_contents=workflows,
            repo_type=profile,
        )
    return {"total": report["overall_score"], **report["breakdown"]}


def separation(mature: list[float], toy: list[float]) -> dict:
    """Pairwise ranking quality of mature scores over toy scores (ties count half)."""
    pairs = [(m, t) for m in mature for t in toy]
    correct = sum(1.0 if m > t else 0.5 if m == t else 0.0 for m, t in pairs)
    return {
        "pairs": len(pairs),
        "auc": correct / len(pairs),
        "mean_mature": sum(mature) / len(mature),
        "mean_toy": sum(toy) / len(toy),
        "margin": min(mature) - max(toy),
    }


async def evaluate() -> dict:
    spec = json.loads(LABELS.read_text(encoding="utf-8"))
    profile = spec["profile"]
    rows = []
    for slug, label in spec["repos"].items():
        rows.append(
            {
                "repo": slug,
                "label": label,
                "recorded_at": load_fixture(slug)["recorded_at"],
                **await score_repo(slug, profile),
            }
        )
    by_label = {
        label: [r["total"] for r in rows if r["label"] == label] for label in ("mature", "toy")
    }
    return {"profile": profile, "rows": rows, "summary": separation(**by_label)}


def format_report(result: dict) -> str:
    rows = sorted(result["rows"], key=lambda r: (r["label"] != "mature", -r["total"]))
    short = ("docs", "activity", "org", "community", "maint", "security", "quality")
    lines = [
        f"Profile: {result['profile']}   Recorded: {rows[0]['recorded_at']}",
        "",
        f"{'repo':40} {'label':7} {'total':>5}  " + " ".join(f"{s:>9}" for s in short),
    ]
    for r in rows:
        dims = " ".join(f"{r[d]:>9}" for d in DIMENSIONS)
        lines.append(f"{r['repo']:40} {r['label']:7} {r['total']:>5}  {dims}")
    s = result["summary"]
    lines += [
        "",
        f"Mean total, mature: {s['mean_mature']:.1f}    toy: {s['mean_toy']:.1f}",
        f"Mature/toy pairs ranked correctly: {s['auc']:.3f} of {s['pairs']} pairs (ROC AUC)",
        f"Smallest mature total minus largest toy total: {s['margin']:+d} points",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(format_report(asyncio.run(evaluate())))
