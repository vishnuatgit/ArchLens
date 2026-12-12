from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The pages load their own scripts and styles, fonts from Google Fonts (a stylesheet from
# fonts.googleapis.com and font files from fonts.gstatic.com) and an inline SVG as a data: URI
# in the stylesheet. The templates use style="..." attributes (chart widths and colours), which
# is why style-src allows 'unsafe-inline'; script-src does not, so an injected script cannot run.
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

# FastAPI's built-in /docs and /redoc pages load their UI from cdn.jsdelivr.net and start it
# with an inline script (ReDoc also takes fonts and a logo from Google Fonts and cdn.redoc.ly),
# so they get a looser policy. Nothing else does.
DOCS_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.redoc.ly",
        "worker-src blob:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
    ]
)
DOCS_PATHS = ("/docs", "/redoc")

HSTS = "max-age=31536000; includeSubDomains"
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def _resource_policy(path: str) -> str:
    """Which sites may load a response: README badges and the health check are public on purpose."""
    public = path == "/health" or path.startswith("/badge/")
    return "cross-origin" if public else "same-origin"


def _is_https(scope: Scope) -> bool:
    if scope.get("scheme") == "https":
        return True
    headers = dict(scope.get("headers", []))
    # Render's proxy terminates TLS and tells the app which scheme the browser used
    return headers.get(b"x-forwarded-proto", b"").split(b",")[0].strip().lower() == b"https"


class SecurityHeadersMiddleware:
    """Adds the standard browser security headers to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        csp = DOCS_CSP if path in DOCS_PATHS else CSP
        https = _is_https(scope)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = csp
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                headers["X-Frame-Options"] = "DENY"
                headers["Permissions-Policy"] = PERMISSIONS_POLICY
                headers["Cross-Origin-Opener-Policy"] = "same-origin"
                headers["Cross-Origin-Resource-Policy"] = _resource_policy(path)
                headers["X-Permitted-Cross-Domain-Policies"] = "none"
                if https:
                    headers["Strict-Transport-Security"] = HSTS
            await send(message)

        await self.app(scope, receive, send_with_headers)
