"""Submitted text must not be able to start a forged line in the application log."""

import logging

from fastapi.testclient import TestClient

from main import app


def test_newline_in_submitted_url_is_escaped_in_the_api_log(caplog):
    caplog.set_level(logging.INFO)
    TestClient(app).post("/api/v1/analyze", json={"url": "x\nFORGED-LOG-LINE"})
    messages = [r.getMessage() for r in caplog.records if "FORGED-LOG-LINE" in r.getMessage()]
    assert messages
    assert all("\n" not in m for m in messages)
