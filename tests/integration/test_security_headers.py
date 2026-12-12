"""Security headers are sent on every kind of response."""

from html.parser import HTMLParser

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
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert response.headers["X-Permitted-Cross-Domain-Policies"] == "none"
    assert "camera=()" in response.headers["Permissions-Policy"]


def test_only_badges_and_the_health_check_load_on_other_sites():
    def policy(path):
        return client.get(path).headers["Cross-Origin-Resource-Policy"]

    assert policy("/health") == "cross-origin"
    assert policy("/badge/acme/widget.svg") == "cross-origin"
    for path in ("/", "/healthy", "/api/v1/analyses/999999", "/static/js/site.js"):
        assert policy(path) == "same-origin", path


def test_csp_blocks_framing_and_inline_scripts():
    directives = {d.split()[0]: d for d in CSP.split("; ")}
    assert directives["frame-ancestors"] == "frame-ancestors 'none'"
    assert directives["script-src"] == "script-src 'self'"
    assert "'unsafe-inline'" not in directives["script-src"]
    assert directives["object-src"] == "object-src 'none'"


class _ScriptAudit(HTMLParser):
    """Collects inline scripts and inline event handlers with a real HTML parser.

    A parser (unlike a regex) also catches upper-case tags, unquoted attributes and
    scripts that have both a src and a body.
    """

    def __init__(self):
        super().__init__()
        self.problems: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        names = {name.lower() for name, _ in attrs}
        self.problems += [f"inline handler {n} on <{tag}>" for n in names if n.startswith("on")]
        if tag == "script":
            self._in_script = True
            if "src" not in names:
                self.problems.append("<script> without src")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script and data.strip():
            self.problems.append(f"inline script body: {data.strip()[:60]}")


def test_pages_have_no_inline_scripts():
    """The CSP forbids them; this catches one being added to a template."""
    for path in ("/", "/about", "/scoring", "/history", "/compare"):
        audit = _ScriptAudit()
        audit.feed(client.get(path).text)
        assert audit.problems == [], f"{path}: {audit.problems}"


def test_script_audit_catches_what_the_old_regex_missed():
    for html in (
        "<SCRIPT>alert(1)</SCRIPT>",
        '<script src="/a.js">alert(1)</script>',
        "<img src=x onerror=alert(1)>",
        "<div ONCLICK='x()'></div>",
    ):
        audit = _ScriptAudit()
        audit.feed(html)
        assert audit.problems, html


def test_hsts_only_over_https():
    assert "Strict-Transport-Security" not in client.get("/health").headers
    proxied = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert proxied.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
    direct = TestClient(app, base_url="https://testserver").get("/health")
    assert direct.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
    plain = client.get("/health", headers={"X-Forwarded-Proto": "http"})
    assert "Strict-Transport-Security" not in plain.headers


def test_api_docs_get_their_own_looser_policy():
    for path in ("/docs", "/redoc"):
        response = client.get(path)
        assert response.headers["Content-Security-Policy"] == DOCS_CSP
        assert "frame-ancestors 'none'" in DOCS_CSP
    assert client.get("/openapi.json").headers["Content-Security-Policy"] == CSP
