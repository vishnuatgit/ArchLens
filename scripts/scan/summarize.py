"""Compute the findings of the scan from the CSV files and write docs/scan-2026-11/README.md.

    python scripts/scan/summarize.py [--dir docs/scan-2026-11]

Every number in the README comes from results.csv, checks.csv, failures.csv and selection.json;
nothing is typed in by hand. The same numbers are printed to the terminal.
"""

import argparse
import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

DIMENSIONS = (
    ("documentation", "Documentation"),
    ("activity", "Activity"),
    ("organization", "Organization"),
    ("community", "Community"),
    ("maintainability", "Maintainability"),
    ("security", "Security"),
    ("code_quality", "Code quality"),
)
PASSING = {"passed", "given"}


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def ranks(values: list[float]) -> list[float]:
    """Average ranks (ties share the mean of their positions)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    result = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            result[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return result


def pearson(x: list[float], y: list[float]) -> float:
    mx, my = statistics.fmean(x), statistics.fmean(y)
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    return cov / (sx * sy) if sx and sy else float("nan")


def spearman(x: list[float], y: list[float]) -> float:
    return pearson(ranks(x), ranks(y))


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


def compute(directory: Path) -> dict:
    selection = json.loads((directory / "selection.json").read_text(encoding="utf-8"))
    results = read_csv(directory / "results.csv")
    checks = read_csv(directory / "checks.csv")
    failures = read_csv(directory / "failures.csv")

    totals = [int(r["total"]) for r in results]
    q = statistics.quantiles(totals, n=4, method="inclusive")
    bins = Counter(min(t // 10, 9) for t in totals)
    grades = Counter(r["grade"] for r in results)

    dim_maxima: dict[str, Counter] = defaultdict(Counter)
    per_repo_possible: dict[tuple[str, str], int] = defaultdict(int)
    for c in checks:
        if c["status"] != "skipped":
            per_repo_possible[(c["repo"], c["dimension"])] += int(c["possible"])
    for (_, dim), possible in per_repo_possible.items():
        dim_maxima[dim][possible] += 1
    dimension_rows = []
    for key, label in DIMENSIONS:
        scores = [int(r[f"score_{key}"]) for r in results if r[f"score_{key}"] != ""]
        maximum = dim_maxima[key].most_common(1)[0][0] if dim_maxima[key] else 0
        dimension_rows.append(
            {
                "key": key,
                "label": label,
                "median": statistics.median(scores),
                "mean": statistics.fmean(scores),
                "max": maximum,
                "full": sum(1 for s in scores if s >= maximum),
                "n": len(scores),
            }
        )

    by_check: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for c in checks:
        by_check[(c["dimension"], c["check"], c["label"])][c["status"]] += 1
    check_rows = []
    for (dim, key, label), counter in by_check.items():
        scored = sum(v for s, v in counter.items() if s != "skipped")
        if not scored:
            continue
        check_rows.append(
            {
                "dimension": dim,
                "key": key,
                "label": label,
                "scored": scored,
                "passed": sum(counter[s] for s in PASSING),
                "partial": counter["partial"],
                "missing": counter["missing"],
            }
        )

    checked = [r for r in results if r["vulnerability_check"] == "ok"]
    advisories = [int(r["advisory_count"]) for r in checked]
    with_deps = [r for r in results if int(r["dependency_count"] or 0) > 0]
    stars = [float(r["stars"]) for r in results]

    return {
        "selection": selection,
        "results": results,
        "failures": failures,
        "totals": totals,
        "quartiles": q,
        "mean": statistics.fmean(totals),
        "bins": bins,
        "grades": grades,
        "dimension_rows": dimension_rows,
        "check_rows": check_rows,
        "dep_repos": len(with_deps),
        "pinned_repos": sum(1 for r in with_deps if int(r["pinned_count"] or 0) > 0),
        "dependency_total": sum(int(r["dependency_count"] or 0) for r in results),
        "osv_checked": len(checked),
        "osv_vulnerable": sum(1 for a in advisories if a > 0),
        "advisory_total": sum(advisories),
        "vulnerable_packages_total": sum(int(r["vulnerable_packages"]) for r in checked),
        "advisory_max": max(advisories) if advisories else 0,
        "advisory_median_among_vulnerable": (
            statistics.median([a for a in advisories if a > 0]) if any(advisories) else 0
        ),
        "spearman_total": spearman(stars, [float(t) for t in totals]),
        "spearman_by_dim": {
            d[0]: spearman(
                [float(r["stars"]) for r in results if r[f"score_{d[0]}"] != ""],
                [float(r[f"score_{d[0]}"]) for r in results if r[f"score_{d[0]}"] != ""],
            )
            for d in DIMENSIONS
        },
        "analysed_from": min(r["analysed_at"] for r in results),
        "analysed_to": max(r["analysed_at"] for r in results),
    }


def render(s: dict) -> str:
    sel = s["selection"]
    n = len(s["results"])
    failures = s["failures"]
    q1, med, q3 = s["quartiles"]
    out: list[str] = []
    w = out.append

    w("# Scan of 500 Python repositories (November 2026)")
    w("")
    w(
        "ArchLens run over the most-starred public Python repositories on GitHub, to see what the "
        "scores look like on real, popular projects. This page is generated by "
        "`scripts/scan/summarize.py` from the files next to it; every number below comes from "
        "them. It describes a sample of popular repositories on one day, not Python projects in "
        "general, and the scores come from heuristics on repository metadata (see Limitations)."
    )
    w("")
    w("## What was scanned")
    w("")
    w(f"- Selected: {sel['count']} repositories, on {sel['selected_at'][:10]}.")
    w(f"- Search query: `{sel['query']}`, sorted by stars (descending).")
    w(
        f"- That query matched {sel['matching_repositories']:,} repositories; the scan took the "
        f"top {sel['count']} (stars from {max(int(r['stars']) for r in s['results']):,} down to "
        f"{min(int(r['stars']) for r in s['results']):,} among those analysed)."
    )
    w(f"- Analysed: {n}. Failed and skipped: {len(failures)}.")
    if failures:
        reasons = Counter(f["reason"].split(":")[0] for f in failures)
        w("- Failure reasons: " + ", ".join(f"{k} ({v})" for k, v in reasons.most_common()) + ".")
    w(f"- Analysis window: {s['analysed_from']} to {s['analysed_to']} (UTC).")
    w("- Profile: `library` for every repository, so scores are comparable with one another.")
    w("")
    w("## Score distribution")
    w("")
    w(
        f"Total score (0-100) over {n} repositories: median {med:g}, lower quartile {q1:g}, "
        f"upper quartile {q3:g}, mean {s['mean']:.1f}, lowest {min(s['totals'])}, "
        f"highest {max(s['totals'])}."
    )
    w("")
    w("| Score | Repositories | Share |")
    w("| :--- | ---: | ---: |")
    for b in range(10):
        label = f"{b * 10}-{b * 10 + 9}" if b < 9 else "90-100"
        w(f"| {label} | {s['bins'][b]} | {pct(s['bins'][b], n)} |")
    w("")
    w("Grades: " + ", ".join(f"{g} {c}" for g, c in sorted(s["grades"].items())) + ".")
    w("")
    w("## Dimensions")
    w("")
    w(
        "Points per dimension (each is worth up to the maximum shown). 'Full marks' is the number "
        "of repositories that earned every point of the dimension."
    )
    w("")
    w("| Dimension | Maximum | Median | Mean | Full marks |")
    w("| :--- | ---: | ---: | ---: | ---: |")
    for d in s["dimension_rows"]:
        w(
            f"| {d['label']} | {d['max']} | {d['median']:g} | {d['mean']:.1f} | "
            f"{d['full']} ({pct(d['full'], d['n'])}) |"
        )
    w("")
    w("## Checks: how many repositories pass each one")
    w("")
    w(
        "'Pass' means the check earned all its points (or, for the checks a profile gives for "
        "free, was given). 'Partial' is for checks scored in steps. Checks that do not apply to "
        "the profile are left out."
    )
    w("")
    labels = dict(DIMENSIONS)
    for key, label in DIMENSIONS:
        rows = sorted(
            (c for c in s["check_rows"] if c["dimension"] == key),
            key=lambda c: -c["passed"] / c["scored"],
        )
        if not rows:
            continue
        w(f"### {label}")
        w("")
        w("| Check | Pass | Partial | Missing |")
        w("| :--- | ---: | ---: | ---: |")
        for c in rows:
            w(
                f"| {c['label']} | {pct(c['passed'], c['scored'])} | "
                f"{pct(c['partial'], c['scored'])} | {pct(c['missing'], c['scored'])} |"
            )
        w("")
    w("## Most common missing items")
    w("")
    w("The ten checks that earned no points in the largest share of repositories.")
    w("")
    w("| Check | Dimension | Repositories with it missing | Share |")
    w("| :--- | :--- | ---: | ---: |")
    for c in sorted(s["check_rows"], key=lambda c: -c["missing"] / c["scored"])[:10]:
        w(
            f"| {c['label']} | {labels[c['dimension']]} | {c['missing']} of {c['scored']} | "
            f"{pct(c['missing'], c['scored'])} |"
        )
    w("")
    w("## Dependencies and known vulnerabilities (OSV.dev)")
    w("")
    w(
        "ArchLens reads dependency manifests in the repository root, then asks OSV.dev about "
        "dependencies pinned to an exact version. Repositories without such manifests, or with no "
        "exact versions, are not checked."
    )
    w("")
    w(
        f"- Repositories with at least one dependency found: {s['dep_repos']} of {n} "
        f"({pct(s['dep_repos'], n)}); {s['dependency_total']:,} dependencies in total."
    )
    w(f"- Of those, with at least one pinned dependency: {s['pinned_repos']}.")
    w(f"- Repositories where OSV was queried successfully: {s['osv_checked']} of {n}.")
    w(
        f"- Of those, with at least one known advisory in a pinned dependency: "
        f"{s['osv_vulnerable']} ({pct(s['osv_vulnerable'], s['osv_checked'])})."
    )
    w(
        f"- Advisories in total: {s['advisory_total']:,} across {s['vulnerable_packages_total']:,} "
        f"vulnerable packages (largest single repository: {s['advisory_max']}; median among "
        f"repositories that have any: {s['advisory_median_among_vulnerable']:g})."
    )
    w("")
    w("Advisories are counted per advisory and package version, as OSV reports them. They are not")
    w("proof that a project is exploitable, and a repository's pinned test or documentation")
    w("dependencies count too.")
    w("")
    w("## Stars and score")
    w("")
    w(
        f"Spearman rank correlation between stars and total score: {s['spearman_total']:+.2f} "
        f"(n = {n}). By dimension:"
    )
    w("")
    w("| Dimension | Spearman rho with stars |")
    w("| :--- | ---: |")
    for key, label in DIMENSIONS:
        w(f"| {label} | {s['spearman_by_dim'][key]:+.2f} |")
    w("")
    w(
        "Stars span a narrow, very popular range here (every repository is in the top "
        f"{sel['count']} of {sel['matching_repositories']:,}), so a weak correlation says little "
        "about repositories with few stars."
    )
    w("")
    w("## Method")
    w("")
    w(
        "1. `scripts/scan/select_repos.py` queries the GitHub search API (via the authenticated `gh api`) "
        "and writes `selection.json` with the query, the date and the repositories."
    )
    w(
        "2. `scripts/scan/run_scan.py` calls ArchLens' analysis service in-process for each repository "
        "(the code the CLI and web app use), with the `library` profile, one repository at a time. "
        "It appends to `results.csv` (one row per repository) and `checks.csv` (one row per check) "
        "as it goes, so it can resume after an interruption; failures go to `failures.csv`."
    )
    w(
        "3. Rate limits: the script reads GitHub's `/rate_limit` (free) before each repository and "
        "sleeps until the reset when fewer than 200 requests remain; a rate-limit error during an "
        "analysis also waits for the reset and retries. OSV.dev is queried by ArchLens itself, "
        "sequentially, one repository at a time. The token came from the environment only."
    )
    w("4. `scripts/scan/summarize.py` computes this page from the CSV files.")
    w("")
    w(
        "To reproduce: `python scripts/scan/select_repos.py`, then `python scripts/scan/run_scan.py` "
        "(needs `GITHUB_TOKEN`), then `python scripts/scan/summarize.py`. Results will differ "
        "because repositories change."
    )
    w("")
    w("## Limitations")
    w("")
    w(
        "- **Heuristics on metadata.** ArchLens does not clone or read source code. It looks at "
        "repository metadata and which files exist in the root (see the scoring guide in the "
        "app). A repository can score low because its tests or CI live somewhere the checks do "
        "not look, and a high score does not mean the code is good."
    )
    w("- **A snapshot.** Everything was measured in the window above and changes daily.")
    w(
        "- **Selection bias.** These are the most-starred repositories whose primary language is "
        "Python. They are popular, mostly well-known and often maintained by organisations; they "
        "are not typical Python repositories. 'Primary language Python' also includes projects "
        "that are mostly documentation or lists (for example curated lists or tutorials), which "
        "a code-health score fits poorly. The `library` profile was applied to all of them."
    )
    w(
        "- **Conventions, not faults.** Some checks encode one convention: for example 'Source "
        "folder' looks for a `src/` or similarly named folder, so projects with a flat or "
        "package-named layout count as missing it, and 'Open issues' penalises large issue "
        "trackers, which popular projects naturally have. Low pass rates on such checks describe "
        "the heuristic as much as the repositories."
    )
    w(
        "- **Dependency coverage.** Only manifests in the repository root are read, and only exact "
        "pins are checked against OSV, so the vulnerability counts are a lower bound on what a "
        "full scan would find and say nothing about repositories that declare ranges."
    )
    w(
        "- **Authenticated requests.** The scan used an authenticated GitHub token (5,000 requests "
        "per hour). Unauthenticated use (60 per hour) could not scan this many repositories, and "
        "no unauthenticated run was done for comparison, so any difference is untested."
    )
    w(
        "- **No individual rankings.** The CSV files are public data for reproducibility. This page "
        "reports distributions only; a single score is one imperfect measure of one repository."
    )
    w("")
    w("## Files")
    w("")
    w("- `selection.json`: the query, the date and the 500 repositories.")
    w("- `results.csv`: one row per analysed repository (scores, dependency and advisory counts).")
    w("- `checks.csv`: one row per repository and check (status and points).")
    w("- `failures.csv`: repositories that could not be analysed, with the reason (if any).")
    w("")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path("docs/scan-2026-11"))
    args = parser.parse_args()
    stats = compute(args.dir)
    text = render(stats)
    (args.dir / "README.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
