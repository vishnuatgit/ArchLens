"""
Every string that originates in a scanned repository or in OSV must reach the page escaped.

A hostile repository controls its language names, its dependency files (declared version
ranges) and, through OSV, advisory text. The unauthenticated URL path is also echoed back
on the "no report yet" page.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_analysis_service
from app.repositories.db import Base
from app.services.analysis_service import AnalysisService
from main import app
from tests.integration.conftest import test_engine
from tests.integration.test_dependencies_e2e import VECTOR
from tests.integration.test_progress_and_pages import use_service

SCRIPT = "<script>alert(1)</script>"
BREAKOUT = '"><img src=x onerror=1>'
ESCAPED_SCRIPT = "&lt;script&gt;alert(1)&lt;/script&gt;"
RAW_MARKERS = ("<script>alert", "<img src=x", 'onerror=1>"')


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    app.dependency_overrides.pop(get_analysis_service, None)


def hostile_service() -> AnalysisService:
    def github(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/acme/widget":
            return httpx.Response(
                200,
                json={
                    "full_name": "acme/widget",
                    "description": SCRIPT,
                    "topics": [SCRIPT, BREAKOUT],
                    "license": {"spdx_id": SCRIPT},
                    "stargazers_count": 5,
                    "size": 100,
                    "pushed_at": "2026-11-01T00:00:00Z",
                },
            )
        if path.endswith("/languages"):
            return httpx.Response(200, json={SCRIPT: 600, BREAKOUT: 400})
        if path.endswith("/contributors"):
            return httpx.Response(200, json=[{"login": SCRIPT}])
        if path.endswith("/commits"):
            return httpx.Response(200, json=[])
        if path == "/repos/acme/widget/contents/":
            files = [SCRIPT + ".md", BREAKOUT + ".txt", "requirements.txt"]
            return httpx.Response(
                200, json=[{"name": n, "type": "file", "size": 50} for n in files]
            )
        if path == "/repos/acme/widget/contents/requirements.txt":
            return httpx.Response(200, text=f"flask>={BREAKOUT}\njinja2==2.1\n")
        return httpx.Response(404, json={"message": "Not Found"})

    def osv(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/querybatch":
            queries = json.loads(request.content)["queries"]
            return httpx.Response(
                200, json={"results": [{"vulns": [{"id": "GHSA-1"}]}] * len(queries)}
            )
        return httpx.Response(
            200,
            json={
                "id": "GHSA-1",
                "summary": SCRIPT + BREAKOUT,
                "aliases": ["CVE-2024-0001"],
                "severity": [{"type": "CVSS_V3", "score": VECTOR}],
                "affected": [],
            },
        )

    service = AnalysisService(osv_client=httpx.AsyncClient(transport=httpx.MockTransport(osv)))
    service.github._client = httpx.AsyncClient(transport=httpx.MockTransport(github))
    use_service(service)
    return service


def assert_escaped(html: str) -> None:
    for marker in RAW_MARKERS:
        assert marker not in html, marker


def test_report_page_escapes_repository_and_advisory_text():
    hostile_service()
    client = TestClient(app, follow_redirects=False)
    created = client.post("/api/v1/analyze", json={"url": "acme/widget"})
    assert created.status_code == 201, created.text
    analysis_id = created.json()["id"]

    page = client.get(f"/analysis/{analysis_id}")
    assert page.status_code == 200
    assert_escaped(page.text)
    # The hostile text is shown, as text, so the checks above are not passing on missing data
    assert ESCAPED_SCRIPT in page.text
    assert "&#34;&gt;&lt;img src=x onerror=1&gt;" in page.text

    # The history list and the compare page render the same stored report
    assert_escaped(client.get("/history").text)
    assert_escaped(client.get("/compare?a=acme/widget&b=acme/widget&profile=library").text)


@pytest.mark.parametrize(
    "path",
    [
        "/repo/%3Cscript%3Ealert(1)%3C/script%3E/x",
        "/repo/acme/%22%3E%3Cimg%20src=x%20onerror=1%3E",
        "/badge/%3Cscript%3Ealert(1)%3C/script%3E/x.svg",
        "/history?q=%22%3E%3Cimg%20src=x%20onerror=1%3E",
        "/?url=%22%3E%3Cimg%20src=x%20onerror=1%3E&autostart=1",
        "/compare?a=%22%3E%3Cimg%20src=x%20onerror=1%3E&b=x/y",
    ],
)
def test_reflected_input_is_escaped(path):
    response = TestClient(app, follow_redirects=False).get(path)
    assert response.status_code < 500
    assert_escaped(response.text)


def test_only_the_two_audited_safe_filters_exist():
    """`|safe` switches escaping off. Both uses take fixed, template-literal input (audited)."""
    from pathlib import Path

    from app.templating import TEMPLATES_DIR

    found = {
        path.name: path.read_text(encoding="utf-8").count("|safe")
        for path in Path(TEMPLATES_DIR).glob("*.html")
        if "|safe" in path.read_text(encoding="utf-8")
    }
    # _ui.html: ICONS[name] is a dict of fixed SVG fragments, name is always a template literal
    # or a fixed lookup. home.html: iterates a literal list of API paths.
    assert found == {"_ui.html": 1, "home.html": 1}
    assert "autoescape" not in "".join(
        p.read_text(encoding="utf-8") for p in Path(TEMPLATES_DIR).glob("*.html")
    )
