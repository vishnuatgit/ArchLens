# Security Policy

## Supported Versions

Security fixes go to the newest minor release.

| Version | Supported          |
| ------- | ------------------ |
| 1.1.x   | :white_check_mark: |
| < 1.1   | :x:                |

## Reporting a Vulnerability

Please report vulnerabilities privately, not in a public issue: open the repository's
**Security** tab and choose **Report a vulnerability** (GitHub private vulnerability reporting,
[direct link](https://github.com/vishnuatgit/ArchLens/security/advisories/new)).

Please include:
- A description of the vulnerability and its impact.
- Steps to reproduce (proof-of-concept code is welcome).
- The affected version or commit.

I will acknowledge your report within 72 hours, keep you updated, and credit you in the advisory
if you want that.

## Scope

In scope: the `archlens` command and the `archlens-cli` package, the web app and REST API in this
repository (injection, SSRF, XSS, authentication or rate-limit bypass, leaking secrets such as a
GitHub token), the GitHub Action (`action.yml`) and the release workflows (anything that could
let someone publish or alter a release).

Out of scope: vulnerabilities in third-party dependencies that do not affect ArchLens (report
those upstream; Dependabot and `pip-audit` track them here), the free demo host's availability,
and findings that need a compromised maintainer account or runner.

## How releases are built

- **PyPI Trusted Publishing:** `archlens-cli` is published from `.github/workflows/release.yml`
  with short-lived OpenID Connect credentials. No PyPI token is stored anywhere. The `pypi`
  environment requires the owner's approval, and only `v*` tags can deploy to it.
- **Provenance:** the sdist and wheel get a SLSA build provenance attestation
  (`actions/attest-build-provenance`) and PyPI publishes PEP 740 attestations next to them.
- **Pinned actions:** every GitHub Action in every workflow and in `action.yml` is pinned to a
  full commit SHA; Dependabot proposes updates. A unit test (`tests/unit/test_supply_chain.py`)
  fails if one is not pinned.
- **Hash-locked dependencies:** `requirements*.txt` lock every package by hash, so the Docker image and
  CI refuse a file that was swapped or tampered with. Edit the `.in` files, then regenerate.
- **Least privilege:** workflows start with no permissions and each job asks only for what it
  needs; checkouts do not keep the token on disk.
- **Checks:** CodeQL, dependency review on pull requests, `pip-audit` on the pinned runtime
  dependencies, secret scanning with push protection, and a weekly OpenSSF Scorecard.
