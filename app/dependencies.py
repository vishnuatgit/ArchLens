"""
FastAPI dependency injection providers.

Centralises service instantiation so that routers receive fully-configured
service instances via `Depends()` rather than importing module-level singletons.
"""

import ipaddress
import logging
from datetime import timedelta
from functools import lru_cache

from fastapi import Request

from app.config import settings
from app.services.analysis_service import AnalysisService
from app.services.rate_limiter import SlidingWindowRateLimiter
from app.services.repository_service import RepositoryService

logger = logging.getLogger("ArchLens.dependencies")


@lru_cache(maxsize=1)
def get_analysis_service() -> AnalysisService:
    """Returns a cached singleton AnalysisService instance."""
    logger.debug("Initialising AnalysisService singleton")
    cache_minutes = settings.ANALYSIS_CACHE_MINUTES
    return AnalysisService(
        cache_ttl=timedelta(minutes=cache_minutes) if cache_minutes > 0 else None,
        rate_limiter=SlidingWindowRateLimiter(
            max_events=settings.ANALYSIS_RATE_LIMIT,
            window_seconds=settings.ANALYSIS_RATE_WINDOW_SECONDS,
        ),
    )


@lru_cache(maxsize=1)
def get_repository_service() -> RepositoryService:
    """Returns a cached singleton RepositoryService instance."""
    logger.debug("Initialising RepositoryService singleton")
    return RepositoryService()


def get_client_ip(request: Request) -> str:
    """
    Identifies the caller for per-client rate limiting.

    Each proxy appends the address it received the request from to X-Forwarded-For, so
    only the entries it adds are trustworthy; anything to their left was sent by the client
    and can be forged. With ARCHLENS_TRUSTED_PROXIES=N the Nth entry from the right is used
    (Render adds one hop, so the default is 1: the last entry). With 0 proxies, or when the
    header has fewer than N entries or the chosen entry is not an IP address, the header is
    ignored and the socket peer is used. (uvicorn run with FORWARDED_ALLOW_IPS=* already
    replaces the peer with the first, forgeable entry, which is why the header is read here.)
    """
    peer = request.client.host if request.client else "unknown"
    trusted = settings.TRUSTED_PROXIES
    if trusted <= 0:
        return peer
    # A client may send the header several times; read every line, in order, as one list
    forwarded_for = ",".join(request.headers.getlist("x-forwarded-for"))
    hops = [hop.strip() for hop in forwarded_for.split(",")]
    if len(hops) < trusted:
        return peer
    try:
        return str(ipaddress.ip_address(hops[-trusted]))
    except ValueError:
        return peer
