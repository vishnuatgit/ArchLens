"""Unicode and regex-backtracking checks for every pattern that sees untrusted text."""

import time

import pytest

from app.services import dependency_service as deps
from app.services import github_service as gh
from app.services.github_service import parse_github_url

KELVIN = "K"  # folds to "k" under IGNORECASE
LONG = 200_000
TIME_LIMIT = 0.5  # seconds; the patterns are linear and finish in milliseconds


@pytest.mark.parametrize(
    "value",
    [
        f"{KELVIN}/repo",
        f"github.com/{KELVIN}owner/repo",
        f"github.com/owner/{KELVIN}ſ",
        "github.com/ａｂ/repo",  # fullwidth letters (NFKC would turn them into ASCII)
        "gıthub.com/owner/repo",  # dotless i matches the "i" of github under IGNORECASE
        "github.com∕owner/repo",
        "owner/repo​",  # zero-width space
        "owner​/repo",
        "ownеr/repo",  # Cyrillic e
        "owner/rep\x00o",
        "owner/repo\r\nHost: evil.example",
    ],
)
def test_non_ascii_owner_and_repo_are_rejected(value):
    assert parse_github_url(value) == (None, None)


@pytest.mark.parametrize(
    "value",
    [
        "github.com@evil.example/owner/repo",
        "https://evil.example/github.com/owner/repo",
        "https://github.com.evil.example/owner/repo",
        "https://user@github.com/owner/repo",
        "https://github.com/../etc",
        "owner/..",
        "../repo",
        "owner/repo/../../x",
        "//evil.example/owner/repo",
        "file:///etc/passwd",
    ],
)
def test_url_tricks_never_yield_an_owner_and_repo(value):
    assert parse_github_url(value) == (None, None)


def test_valid_inputs_still_parse():
    assert parse_github_url("https://www.GitHub.com/Psf/requests.git") == ("Psf", "requests")
    assert parse_github_url("psf/requests/") == ("psf", "requests")
    assert parse_github_url("github.com/a/b/tree/main?x=1#y") == ("a", "b")


def test_semver_and_requirements_name_ignore_non_ascii_digits():
    assert deps._EXACT_SEMVER.match("1.2.٣") is None
    assert deps._REQUIREMENTS_NAME.match("requirements٣.txt") is None
    assert deps._REQUIREMENTS_NAME.match("requirements-dev.txt")
    assert deps._version_key("1.٢.3") == (1, 3)


ADVERSARIAL = {
    "long-name": "a" * LONG,
    "long-url": "github.com/" + "a" * LONG,
    "long-repo": "github.com/a/" + "b" * LONG + "!",
    "spaces": "a" + " " * LONG + "!",
    "tabs": "a" + " \t" * LONG + "[x",
    "open-bracket": "a" + "[" * LONG,
    "close-bracket": "a[" + "]" * LONG,
    "dots": "1." * LONG + "x",
    "pin": "==" + "1" * LONG + "!",
    "dashes": "requirements" + "-" * LONG + "x",
    "slashes": "github.com/a/b" + "/" * LONG,
    "newlines": "github.com/a/b/" + "\n" * LONG,
}
PATTERNS = {
    "url": gh._URL_PATTERN,
    "slug": gh._SLUG_PATTERN,
    "requirement": deps._REQUIREMENT,
    "exact_pin": deps._EXACT_PIN,
    "exact_semver": deps._EXACT_SEMVER,
    "requirements_name": deps._REQUIREMENTS_NAME,
}


@pytest.mark.parametrize("pattern_name", PATTERNS)
@pytest.mark.parametrize("case", ADVERSARIAL)
def test_patterns_do_not_backtrack_catastrophically(pattern_name, case):
    started = time.perf_counter()
    PATTERNS[pattern_name].match(ADVERSARIAL[case])
    assert time.perf_counter() - started < TIME_LIMIT


@pytest.mark.parametrize("case", ADVERSARIAL)
def test_parsers_stay_fast_on_adversarial_text(case):
    started = time.perf_counter()
    parse_github_url(ADVERSARIAL[case])
    deps.parse_requirements_txt(ADVERSARIAL[case] + "\n" + ADVERSARIAL[case], "requirements.txt")
    assert time.perf_counter() - started < TIME_LIMIT * 4
