"""Visitor-supplied values must not be able to forge log lines (CWE-117)."""

import logging

from app.log_safety import LOG_VALUE_LIMIT, clean


def test_line_breaks_are_escaped():
    assert clean("a\nb") == "a\\nb"
    assert clean("a\r\nb") == "a\\r\\nb"
    assert clean("a\rb") == "a\\rb"


def test_other_control_and_separator_characters_are_escaped():
    out = clean("x\x1b[31m\x00\t\x7f\x85  y")
    assert out == "x\\x1b[31m\\x00\\t\\x7f\\x85\\u2028\\u2029y"
    assert out.isprintable()


def test_plain_values_pass_through_unchanged():
    assert clean("https://github.com/psf/requests") == "https://github.com/psf/requests"
    assert clean("café/ünïcode") == "café/ünïcode"


def test_non_strings_and_exceptions_are_accepted():
    assert clean(42) == "42"
    assert clean(ValueError("bad\nline")) == "bad\\nline"


def test_long_values_are_capped():
    out = clean("a" * (LOG_VALUE_LIMIT + 50))
    assert out.startswith("a" * LOG_VALUE_LIMIT)
    assert out.endswith("...[truncated]")


def test_a_forged_line_stays_inside_one_record(caplog):
    forged = "psf/requests\nINFO ArchLens: Admin password reset"
    with caplog.at_level(logging.INFO):
        logging.getLogger("ArchLens.test").info(f"Starting analysis for {clean(forged)}")
    (record,) = caplog.records
    assert "\n" not in record.getMessage()
