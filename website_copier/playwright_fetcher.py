from __future__ import annotations

import logging
from urllib.parse import urlparse

from beartype import beartype
from playwright.async_api import (
    Browser,
    BrowserContext,
    Playwright,
    TimeoutError as PwTimeoutError,
    async_playwright,
)

from .config import Config
from .fetcher import FetchResult

logger = logging.getLogger(__name__)


class PlaywrightFetcher:
    """Async context manager wrapping a headless Chromium browser.

    Fetches fully JS-rendered HTML so that SPA links are discoverable.
    Assets (CSS, JS, images) are still fetched via httpx in the crawler.
    """

    def __init__(self, config: Config) -> None:
        self._config = config
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._cookies_added: bool = False

    async def __aenter__(self) -> PlaywrightFetcher:
        self._pw = await async_playwright().start()

        launch_kwargs: dict[str, object] = {"headless": True}
        if self._config.proxy:
            launch_kwargs["proxy"] = {"server": self._config.proxy}

        self._browser = await self._pw.chromium.launch(**launch_kwargs)  # type: ignore[arg-type]
        self._context = await self._browser.new_context(ignore_https_errors=True)
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    @beartype
    async def fetch(self, url: str) -> FetchResult | None:
        """Open url in a headless browser, wait for JS to render, return HTML."""
        if self._context is None:
            return None

        # Cookies are added once per context using original browser-export data.
        if self._config.cookies and not self._cookies_added:
            pw_cookies: list[dict[str, object]] = []
            if self._config.raw_cookies:
                for c in self._config.raw_cookies:
                    name = str(c.get("name", ""))
                    value = str(c.get("value", ""))
                    domain = str(c.get("domain", ""))
                    path = str(c.get("path", "/"))
                    if not name or not domain:
                        continue
                    entry: dict[str, object] = {
                        "name": name,
                        "value": value,
                        "domain": domain,
                        "path": path,
                    }
                    if c.get("secure"):
                        entry["secure"] = True
                    if c.get("httpOnly"):
                        entry["httpOnly"] = True
                    exp = c.get("expirationDate")
                    if isinstance(exp, (int, float)) and exp > 0:
                        entry["expires"] = int(exp)
                    pw_cookies.append(entry)
            else:
                # Fallback: infer domain from current URL
                parsed = urlparse(url)
                pw_cookies = [
                    {"name": k, "value": v, "domain": parsed.netloc, "path": "/"}
                    for k, v in self._config.cookies.items()
                ]
            if pw_cookies:
                await self._context.add_cookies(pw_cookies)  # type: ignore[arg-type]
            self._cookies_added = True

        page = await self._context.new_page()
        status_code = 200
        try:
            try:
                response = await page.goto(url, wait_until="networkidle", timeout=30_000)
                if response:
                    status_code = response.status
            except PwTimeoutError:
                # Page has continuous background activity — use whatever rendered so far
                logger.debug("networkidle timeout for %s — using partial content", url)

            # Give React/Vue an extra moment to finish rendering after network goes idle.
            # Without this, JS frameworks (React, Vue) may not have committed the final
            # DOM update yet (state update → re-render is async after fetch completes).
            await page.wait_for_timeout(2_000)

            final_url = page.url
            html = await page.content()
        except Exception as e:
            logger.warning("Playwright: %s → %s", url, e)
            return None
        finally:
            await page.close()

        return FetchResult(
            url=final_url,
            content_type="text/html",
            content=html.encode("utf-8"),
            encoding="utf-8",
            status_code=status_code,
        )
