"""Security headers are sent on every kind of response."""

import re

import pytest
from fastapi.testclient import TestClient

from app.middleware.security_headers import CSP, DOCS_CSP
from app.repositories.db import Base, get_db
from main import app
from tests.integration.conftest import override_get_db, test_engine

app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)


# A page, an API response, an error page, a JSON error, a static file and a redirect-free redoc page
PATHS = [
    "/health",
    "/about",
    "/scoring",
    "/no-such-page",
    "/api/v1/analyses/999999",
    "/static/js/site.js",
]


@pytest.mark.parametrize("path", PATHS)
def test_headers_on_every_response(path):
    response = client.get(path)
    assert response.headers["Content-Security-Policy"] == CSP
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_csp_blocks_framing_and_inline_scripts():
    directives = {d.split()[0]: d for d in CSP.split("; ")}
    assert directives["frame-ancestors"] == "frame-ancestors 'none'"
    assert directives["script-src"] == "script-src 'self'"
    assert "'unsafe-inline'" not in directives["script-src"]
    assert directives["object-src"] == "object-src 'none'"


def test_pages_have_no_inline_scripts():
    """The CSP forbids them; this catches one being added to a template."""
    for path in ("/", "/about", "/scoring", "/history", "/compare"):
        html = client.get(path).text
        for tag in re.findall(r"<script\b[^>]*>", html):
            assert "src=" in tag, f"inline script on {path}: {tag}"
        assert not re.search(r"\son[a-z]+=\"", html), f"inline event handler on {path}"


def test_hsts_only_over_https():
    assert "Strict-Transport-Security" not in client.get("/health").headers
    proxied = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert proxied.headers["Strict-Transport-Security"] == "max-age=31536000"
    direct = TestClient(app, base_url="https://testserver").get("/health")
    assert direct.headers["Strict-Transport-Security"] == "max-age=31536000"
    plain = client.get("/health", headers={"X-Forwarded-Proto": "http"})
    assert "Strict-Transport-Security" not in plain.headers


def test_api_docs_get_their_own_looser_policy():
    for path in ("/docs", "/redoc"):
        response = client.get(path)
        assert response.headers["Content-Security-Policy"] == DOCS_CSP
        assert "frame-ancestors 'none'" in DOCS_CSP
    assert client.get("/openapi.json").headers["Content-Security-Policy"] == CSP
