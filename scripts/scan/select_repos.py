"""Select the most-starred public Python repositories for the scan.

    python scripts/scan/select_repos.py [--count 500] [--out docs/scan-2026-11/selection.json]

Uses the authenticated `gh api` (GitHub CLI), so no token is read or stored here. The search API
returns at most 1,000 results per query and 100 per page. The query asks for primary language
Python, not archived, not a fork, ordered by stars. The query, the date and the result are saved.
"""

import argparse
import json
import subprocess  # nosec B404
import sys
from datetime import UTC, datetime
from pathlib import Path

QUERY = "language:Python fork:false archived:false stars:>1000"


# The argv list is fixed (the `gh` CLI found on PATH by design, no shell); only a constant query
# and an integer page number are interpolated, so there is no untrusted input.  Hence the nosec.
def search_page(page: int) -> dict:
    result = subprocess.run(  # nosec B603 B607
        [
            "gh",
            "api",
            "-X",
            "GET",
            "search/repositories",
            "-f",
            f"q={QUERY}",
            "-f",
            "sort=stars",
            "-f",
            "order=desc",
            "-f",
            "per_page=100",
            "-f",
            f"page={page}",
        ],
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--out", type=Path, default=Path("docs/scan-2026-11/selection.json"))
    args = parser.parse_args()

    repos: list[dict] = []
    total_matching = None
    page = 1
    while len(repos) < args.count and page <= 10:
        data = search_page(page)
        total_matching = data["total_count"]
        items = data["items"]
        if not items:
            break
        for item in items:
            # Belt and braces: the query already excludes both
            if item["fork"] or item["archived"]:
                continue
            repos.append(
                {
                    "repo": item["full_name"],
                    "stars": item["stargazers_count"],
                    "created_at": item["created_at"],
                    "pushed_at": item["pushed_at"],
                    "license": (item.get("license") or {}).get("spdx_id"),
                }
            )
        page += 1
    repos = repos[: args.count]

    selection = {
        "query": QUERY,
        "sort": "stars desc",
        "selected_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "matching_repositories": total_matching,
        "count": len(repos),
        "repos": repos,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(selection, indent=1) + "\n", encoding="utf-8")
    print(f"Selected {len(repos)} of {total_matching} matching repositories -> {args.out}")
    print(f"Stars range: {repos[0]['stars']} to {repos[-1]['stars']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
