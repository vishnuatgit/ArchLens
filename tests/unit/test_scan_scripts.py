"""Smoke test for the one-off scan scripts: the summary is computed from CSV files."""

import csv
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "scan" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_spearman_handles_ties_and_perfect_order():
    summarize = _load("summarize")
    assert abs(summarize.spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1) < 1e-9
    assert abs(summarize.spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1) < 1e-9
    assert summarize.ranks([5, 5, 1]) == [2.5, 2.5, 1.0]


def test_summary_is_computed_from_the_csv_files(tmp_path):
    summarize = _load("summarize")
    run_scan = _load("run_scan")
    repos = [{"repo": f"o/r{i}", "stars": 100 * (i + 1)} for i in range(4)]
    selection = {
        "query": "q",
        "selected_at": "2026-11-29T00:00:00+00:00",
        "matching_repositories": 10,
        "count": 4,
        "repos": repos,
    }
    (tmp_path / "selection.json").write_text(json.dumps(selection), encoding="utf-8")
    with (tmp_path / "results.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=run_scan.RESULT_FIELDS)
        writer.writeheader()
        for i, repo in enumerate(repos):
            row = dict.fromkeys(run_scan.RESULT_FIELDS, 5)
            row.update(
                repo=repo["repo"],
                stars=repo["stars"],
                total=40 + 10 * i,
                grade="B",
                dependency_count=2,
                pinned_count=2,
                vulnerability_check="ok",
                advisory_count=i,
                vulnerable_packages=min(i, 1),
                analysed_at=f"2026-11-29T0{i}:00:00+00:00",
            )
            writer.writerow(row)
    with (tmp_path / "checks.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=run_scan.CHECK_FIELDS)
        writer.writeheader()
        for i, repo in enumerate(repos):
            writer.writerow(
                dict(
                    repo=repo["repo"],
                    dimension="documentation",
                    check="readme",
                    label="README",
                    status="passed" if i < 3 else "missing",
                    earned=7 if i < 3 else 0,
                    possible=7,
                )
            )
    stats = summarize.compute(tmp_path)
    assert stats["quartiles"][1] == 55
    assert stats["advisory_total"] == 6 and stats["osv_vulnerable"] == 3
    assert abs(stats["spearman_total"] - 1) < 1e-9
    text = summarize.render(stats)
    assert "| README | 75% | 0% | 25% |" in text
