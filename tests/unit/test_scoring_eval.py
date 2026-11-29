"""Gates CI on the offline scoring evaluation (see evals/README.md).

The fixtures are recorded GitHub responses for 8 mature and 5 toy repositories, scored with the
real GitHubService (over a mock transport) and MetricsService, with the clock frozen at the
recording time. The thresholds come from the measured result (AUC 1.000, margin +18) with some
room for deliberate scoring changes; if a change to the scorer breaks them, look at
`python -m evals.evaluate` before loosening them.
"""

import json

import pytest

from evals.evaluate import LABELS, evaluate, separation
from evals.replay import fixture_path


@pytest.fixture(scope="module")
async def result():
    return await evaluate()


def test_every_labelled_repo_has_a_fixture():
    labels = json.loads(LABELS.read_text(encoding="utf-8"))["repos"]
    assert {"mature", "toy"} <= set(labels.values())
    for slug in labels:
        assert fixture_path(slug).exists(), slug


async def test_mature_repos_outrank_toy_repos(result):
    summary = result["summary"]
    assert summary["auc"] == 1.0
    assert summary["margin"] >= 10


async def test_scores_are_deterministic(result):
    again = await evaluate()
    assert again["rows"] == result["rows"]


def test_separation_counts_ties_as_half():
    stats = separation([5, 3], [3, 1])
    assert stats["pairs"] == 4
    assert stats["auc"] == pytest.approx(3.5 / 4)
    assert stats["margin"] == 0
