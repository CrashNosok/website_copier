from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from beartype import beartype

from .config import Config

logger = logging.getLogger(__name__)


@dataclass
class FetchResult:
    url: str          # final URL after redirects
    content_type: str
    content: bytes    # always raw bytes
    encoding: str
    status_code: int


@beartype
def build_client(config: Config) -> httpx.AsyncClient:
    """Build an httpx.AsyncClient with proxy and cookie config applied."""
    # Set Cookie header directly — avoids httpx domain-filtering on the cookie jar.
    headers: dict[str, str] = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    if config.cookies:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in config.cookies.items())

    kwargs: dict[str, object] = dict(
        headers=headers,
        follow_redirects=True,
        timeout=30.0,
    )
    if config.proxy:
        kwargs["proxy"] = config.proxy

    return httpx.AsyncClient(**kwargs)  # type: ignore[arg-type]


@beartype
async def fetch(client: httpx.AsyncClient, url: str) -> FetchResult | None:
    """Fetch a URL and return a FetchResult, or None on error."""
    try:
        response = await client.get(url)
        response.raise_for_status()

        content_type = response.headers.get("content-type", "")
        mime = content_type.split(";")[0].strip()

        return FetchResult(
            url=str(response.url),
            content_type=mime,
            content=response.content,
            encoding=response.encoding or "utf-8",
            status_code=response.status_code,
        )
    except Exception as e:
        logger.warning("Failed to fetch %s: %s", url, e)
        return None
