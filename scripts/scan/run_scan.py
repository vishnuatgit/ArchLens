"""Run the real ArchLens analysis over the selected repositories, resumably.

    GITHUB_TOKEN=... python scripts/scan/run_scan.py [--selection ...] [--out-dir docs/scan-2026-11]
                                                      [--db scan.db] [--limit N]

The analysis service is called in-process (the same code path as the CLI and the web app), one
repository at a time. The token comes from the environment only and is never written anywhere.

Output (appended after every repository, so a crash loses nothing and a rerun continues):
  results.csv   one row per analysed repository
  checks.csv    one row per scored check (repo, dimension, check, status, points)
  failures.csv  repositories that could not be analysed, with the reason

GitHub rate limit: before each repository the script reads /rate_limit (free of charge); when fewer
than --min-remaining requests are left it sleeps until the window resets. A rate-limit error in the
middle of an analysis also sleeps until the reset and retries the repository.
"""

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

DIMENSIONS = (
    "documentation",
    "activity",
    "organization",
    "community",
    "maintainability",
    "security",
    "code_quality",
)
RESULT_FIELDS = [
    "repo",
    "stars",
    "profile",
    "total",
    "grade",
    *[f"score_{d}" for d in DIMENSIONS],
    "dependency_count",
    "pinned_count",
    "vulnerability_check",
    "advisory_count",
    "vulnerable_packages",
    "analysed_at",
]
CHECK_FIELDS = ["repo", "dimension", "check", "label", "status", "earned", "possible"]
FAILURE_FIELDS = ["repo", "reason", "failed_at"]


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def read_done(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as f:
        return {row["repo"] for row in csv.DictReader(f)}


def append_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerows(rows)


def rate_limit(token: str) -> tuple[int, int]:
    """Remaining core requests and the reset time (epoch seconds). /rate_limit costs nothing."""
    response = httpx.get(
        "https://api.github.com/rate_limit",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )
    core = response.json()["resources"]["core"]
    return core["remaining"], core["reset"]


def wait_for_quota(token: str, minimum: int) -> None:
    while True:
        try:
            remaining, reset = rate_limit(token)
        except Exception as error:  # a network blip: wait and look again
            log(f"rate_limit check failed ({type(error).__name__}); retrying in 30 s")
            time.sleep(30)
            continue
        if remaining >= minimum:
            return
        pause = max(5, reset - int(time.time()) + 5)
        log(f"only {remaining} GitHub requests left; sleeping {pause} s until the reset")
        time.sleep(pause)


async def analyse(repo: str, profile: str) -> dict:
    from app.models.db_models import Analysis
    from app.repositories.db import SessionLocal
    from app.services.analysis_service import AnalysisService
    from app.services.evidence import build_evidence
    from app.services.report_view import build_report_view

    service = AnalysisService()
    db = SessionLocal()
    try:
        result = await service.run(db=db, url=repo, repo_type=profile)
        report = build_report_view(db.get(Analysis, result["analysis_id"]))
        return {"report": report, "evidence": build_evidence(report)}
    finally:
        db.close()
        await service.github.aclose()


def rows_for(repo: str, stars: int, data: dict) -> tuple[dict, list[dict]]:
    report = data["report"]
    scan = report.dependency_scan
    checked = scan is not None and scan.vulnerability_check == "ok"
    vulnerabilities = scan.vulnerabilities if checked else []
    scores = {d.key: d.points for d in report.dimensions}
    result = {
        "repo": repo,
        "stars": stars,
        "profile": report.repo_type,
        "total": report.score,
        "grade": report.grade,
        **{f"score_{d}": scores.get(d, "") for d in DIMENSIONS},
        "dependency_count": len(scan.dependencies) if scan else "",
        "pinned_count": scan.pinned_count if scan else "",
        "vulnerability_check": scan.vulnerability_check if scan else "none",
        "advisory_count": len(vulnerabilities) if checked else "",
        "vulnerable_packages": (
            len({(v.ecosystem, v.package) for v in vulnerabilities}) if checked else ""
        ),
        "analysed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    checks = [
        {
            "repo": repo,
            "dimension": dim.key,
            "check": check.key,
            "label": check.label,
            "status": check.status,
            "earned": "" if check.earned is None else check.earned,
            "possible": check.possible,
        }
        for dim in data["evidence"]
        for check in dim.checks
    ]
    return result, checks


async def run(args: argparse.Namespace) -> int:
    from app.models import db_models  # noqa: F401  (registers the tables)
    from app.repositories.db import Base, engine
    from app.services.github_service import GitHubRateLimitError

    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        log("GITHUB_TOKEN is not set; export it (for example from `gh auth token`)")
        return 2
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results_path = args.out_dir / "results.csv"
    checks_path = args.out_dir / "checks.csv"
    failures_path = args.out_dir / "failures.csv"

    Base.metadata.create_all(bind=engine)  # the tables of the scratch database

    done = read_done(results_path) | read_done(failures_path)
    todo = [r for r in selection["repos"] if r["repo"] not in done]
    log(f"{len(selection['repos'])} selected, {len(done)} already done, {len(todo)} to go")

    started = time.time()
    processed = 0
    for entry in todo:
        if args.limit is not None and processed >= args.limit:
            break
        repo = entry["repo"]
        for attempt in range(1, 4):
            wait_for_quota(token, args.min_remaining)
            try:
                data = await analyse(repo, args.profile)
            except GitHubRateLimitError as error:
                reset = getattr(error, "reset_time", None) or int(time.time()) + 300
                pause = max(10, reset - int(time.time()) + 5)
                log(f"{repo}: GitHub rate limit hit; sleeping {pause} s (attempt {attempt})")
                time.sleep(pause)
                continue
            except Exception as error:
                reason = f"{type(error).__name__}: {str(error)[:200]}".replace("\n", " ")
                failed_at = datetime.now(UTC).isoformat(timespec="seconds")
                append_rows(
                    failures_path,
                    FAILURE_FIELDS,
                    [{"repo": repo, "reason": reason, "failed_at": failed_at}],
                )
                log(f"{repo}: FAILED {reason}")
                break
            result, checks = rows_for(repo, entry["stars"], data)
            append_rows(results_path, RESULT_FIELDS, [result])
            append_rows(checks_path, CHECK_FIELDS, checks)
            log(
                f"{repo}: {result['total']} ({result['grade']}), advisories={result['advisory_count']}"
            )
            break
        processed += 1

    log(f"finished {processed} repositories in {(time.time() - started) / 60:.1f} minutes")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=ROOT / "docs/scan-2026-11/selection.json")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "docs/scan-2026-11")
    parser.add_argument("--db", type=Path, default=Path("scan.db"), help="scratch SQLite file")
    parser.add_argument("--limit", type=int, default=None, help="stop after N new repositories")
    parser.add_argument("--min-remaining", type=int, default=200)
    parser.add_argument("--profile", default="library")
    args = parser.parse_args()
    # Must be set before the app is imported (done lazily, inside run())
    os.environ["DATABASE_URL"] = f"sqlite:///{args.db.resolve().as_posix()}"
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
