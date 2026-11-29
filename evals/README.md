# Scoring evaluation

Checks that ArchLens scores repositories the way a reader would expect: mature, well-run Python projects above minimal toy repositories. It runs offline.

```bash
python -m evals.evaluate            # score every fixture and print the table
pytest tests/unit/test_scoring_eval.py   # the CI gate
```

## Labels (a judgement, not ground truth)

`labels.json` holds the labels. I chose them by hand before looking at any score.

- **mature** (8): psf/requests, pallets/flask, pallets/click, fastapi/fastapi, encode/httpx, pydantic/pydantic, pytest-dev/pytest, sqlalchemy/sqlalchemy. Widely used Python libraries with many contributors, tests, continuous integration, documentation and years of maintenance.
- **toy** (5): octocat/Hello-World and octocat/Spoon-Knife (GitHub's own demo repositories, one or two files), and three of my own early projects (vishnuatgit/CLI_Task_Tracker, LibMS, carbon-footprint-tracker): single-author, no CI, no contributors, written to learn. Only my own repositories and GitHub's demo repositories are used.

All repositories are scored with the `library` profile so that the same bar applies to every one.

## Fixtures

`fixtures/*.json` are the GitHub API responses the scorer reads, recorded once with `python -m evals.record` (it needs `GITHUB_TOKEN` to avoid the anonymous rate limit; the token is never written to a file) and trimmed to the fields the scorer uses: six metadata fields, the language bytes, the contributor and recent-commit counts (a count, because the scorer only counts them), and the root and `.github/workflows` file names and types. Replay (`replay.py`) serves them to the real `GitHubService` through an `httpx.MockTransport`, and the clock is frozen at the recording time so push recency does not age.

The dependency scan (OSV.dev) does not affect the score, so it is not recorded.

## Re-recording

Recording again changes the numbers, because repositories change. Re-run `python -m evals.record`, then `python -m evals.evaluate`, then update the table in the main README and revisit the thresholds in `tests/unit/test_scoring_eval.py`.
