from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable
from urllib.parse import urldefrag, urlparse

import httpx
from beartype import beartype
from tqdm import tqdm

from .config import Config, resolve_output_dir
from .fetcher import build_client, fetch
from .logging_setup import setup_domain_logging
from .parser import AssetKind, extract_links_from_css, extract_links_from_html, should_follow

_MEDIA_KINDS: frozenset[AssetKind] = frozenset(
    {AssetKind.IMAGE, AssetKind.AUDIO, AssetKind.VIDEO, AssetKind.FONT}
)


def _is_media(kind: AssetKind) -> bool:
    return kind in _MEDIA_KINDS
from .playwright_fetcher import PlaywrightFetcher
from .rewriter import rewrite_css, rewrite_html, url_to_local_path
from .saver import save_bytes, save_text

logger = logging.getLogger(__name__)


@runtime_checkable
class ProgressBar(Protocol):
    """Subset of tqdm used to report the active crawl phase."""

    def set_postfix_str(self, s: str = "", refresh: bool = True) -> None: ...


def _normalize_url(url: str) -> str:
    """Strip fragment from URL."""
    clean, _ = urldefrag(url)
    return clean


def _decode(content: bytes, encoding: str) -> str:
    try:
        return content.decode(encoding, errors="replace")
    except (LookupError, UnicodeDecodeError):
        return content.decode("utf-8", errors="replace")


@dataclass
class CrawlState:
    visited: set[str] = field(default_factory=lambda: set[str]())
    # URLs that were visited but fetch failed — can be retried
    failed: set[str] = field(default_factory=lambda: set[str]())
    url_to_path: dict[str, Path] = field(default_factory=lambda: dict[str, Path]())
    # url -> (text_content, encoding, final_url_after_redirects)
    pending_rewrites: dict[str, tuple[str, str, str]] = field(
        default_factory=lambda: dict[str, tuple[str, str, str]]()
    )


@beartype
async def crawl_one(
    start_url: str,
    max_depth: int,
    output_dir: Path,
    config: Config,
    client: httpx.AsyncClient,
    state: CrawlState,
    pw_fetcher: PlaywrightFetcher | None = None,
    overall_bar: ProgressBar | None = None,
) -> None:
    """BFS crawl from a single start URL up to max_depth (no rewrite — that happens later)."""
    parsed_start = urlparse(start_url)
    base_domain = parsed_start.netloc

    start_norm = _normalize_url(start_url)

    # Even if start URL was visited before (e.g. as a depth-1 link from another root),
    # we must re-process it at depth 0 to discover and follow its own links.
    # We use pending_rewrites to check if we already have its content cached.
    html_queue: deque[tuple[str, int]] = deque([(start_norm, 0)])
    asset_queue: deque[str] = deque()

    def _update_overall(phase: str, detail: str = "") -> None:
        if overall_bar is not None:
            msg = phase
            if detail:
                msg += f" | {detail}"
            overall_bar.set_postfix_str(msg, refresh=True)

    # ── Phase 1: BFS over HTML pages ──────────────────────────────────────────
    _update_overall("Pages")
    pbar_html = tqdm(total=len(html_queue), desc="  Pages", unit="pg", dynamic_ncols=True, leave=False)
    while html_queue:
        url, depth = html_queue.popleft()
        url = _normalize_url(url)

        is_root = (url == start_norm and depth == 0)

        if url in state.visited and not is_root:
            pbar_html.update(1)
            continue
        state.visited.add(url)

        logger.info("[depth=%d] %s", depth, url)
        path_short = urlparse(url).path[:40]
        pbar_html.set_postfix_str(path_short, refresh=False)
        _update_overall("Pages", path_short)

        # If this is a root URL already visited (cached in pending_rewrites),
        # reuse its HTML to extract links without re-downloading.
        cached = state.pending_rewrites.get(url)
        if is_root and cached is not None:
            text, _enc, cached_final_url = cached
            for asset in extract_links_from_html(text, cached_final_url):
                asset_url = _normalize_url(asset.original_url)
                if asset_url in state.visited:
                    continue
                if asset.kind == AssetKind.HTML:
                    if should_follow(asset, base_domain, config.same_domain_only):
                        if depth < max_depth:
                            html_queue.append((asset_url, depth + 1))
                            pbar_html.total = (pbar_html.total or 0) + 1
                elif _is_media(asset.kind) and not config.media:
                    pass
                else:
                    asset_queue.append(asset_url)
            pbar_html.update(1)
            continue

        # HTML pages: use Playwright (JS rendering) or plain httpx
        result = (
            await pw_fetcher.fetch(url)
            if pw_fetcher is not None
            else await fetch(client, url)
        )
        if result is None:
            # Mark as failed so it can be retried from another root
            state.visited.discard(url)
            state.failed.add(url)
            pbar_html.update(1)
            continue

        # Successful fetch — remove from failed if it was there
        state.failed.discard(url)

        final_url = _normalize_url(result.url)
        local_path = url_to_local_path(result.url, output_dir)
        state.url_to_path[url] = local_path
        if final_url != url:
            state.url_to_path[final_url] = local_path
            state.visited.add(final_url)

        is_html = "html" in result.content_type or local_path.suffix in (".html", ".htm", "")

        if is_html:
            text = _decode(result.content, result.encoding)
            state.pending_rewrites[url] = (text, result.encoding, result.url)

            for asset in extract_links_from_html(text, result.url):
                asset_url = _normalize_url(asset.original_url)
                if asset_url in state.visited:
                    continue
                if asset.kind == AssetKind.HTML:
                    if should_follow(asset, base_domain, config.same_domain_only):
                        if depth < max_depth:
                            html_queue.append((asset_url, depth + 1))
                            pbar_html.total = (pbar_html.total or 0) + 1
                elif _is_media(asset.kind) and not config.media:
                    pass  # skip media when media=false
                else:
                    asset_queue.append(asset_url)
        else:
            # Non-HTML item ended up in html_queue (e.g. start_url is a CSS file)
            is_css = "css" in result.content_type or local_path.suffix == ".css"
            if is_css:
                text = _decode(result.content, result.encoding)
                state.pending_rewrites[url] = (text, result.encoding, result.url)
                for asset in extract_links_from_css(text, result.url):
                    asset_url = _normalize_url(asset.original_url)
                    if asset_url not in state.visited:
                        asset_queue.append(asset_url)
            else:
                save_bytes(local_path, result.content)

        pbar_html.update(1)
    pbar_html.close()

    # ── Phase 1b: Fetch all non-HTML assets ────────────────────────────────────
    if asset_queue:
        _update_overall("Assets")
        pbar_assets = tqdm(total=len(asset_queue), desc="  Assets", unit="file", dynamic_ncols=True, leave=False)
        while asset_queue:
            url = _normalize_url(asset_queue.popleft())

            if url in state.visited:
                pbar_assets.update(1)
                continue
            state.visited.add(url)

            if config.same_domain_only:
                parsed = urlparse(url)
                if parsed.netloc and parsed.netloc != base_domain:
                    pbar_assets.update(1)
                    continue

            logger.debug("asset %s", url)
            path_short = urlparse(url).path[-40:]
            pbar_assets.set_postfix_str(path_short, refresh=False)
            _update_overall("Assets", path_short)
            result = await fetch(client, url)
            if result is None:
                state.visited.discard(url)
                state.failed.add(url)
                pbar_assets.update(1)
                continue

            state.failed.discard(url)

            final_url = _normalize_url(result.url)
            local_path = url_to_local_path(result.url, output_dir)
            state.url_to_path[url] = local_path
            if final_url != url:
                state.url_to_path[final_url] = local_path

            is_css = "css" in result.content_type or local_path.suffix == ".css"
            if is_css:
                text = _decode(result.content, result.encoding)
                state.pending_rewrites[url] = (text, result.encoding, result.url)
                for asset in extract_links_from_css(text, result.url):
                    asset_url = _normalize_url(asset.original_url)
                    if asset_url not in state.visited:
                        asset_queue.append(asset_url)
                        pbar_assets.total = (pbar_assets.total or 0) + 1
            else:
                save_bytes(local_path, result.content)

            pbar_assets.update(1)
        pbar_assets.close()


@beartype
def _rewrite_all(state: CrawlState, strip_scripts: bool) -> None:
    """Phase 2: rewrite all HTML/CSS with the complete url_to_path map."""
    for url, (text, encoding, final_url) in tqdm(
        state.pending_rewrites.items(), desc="Rewrite", unit="file", dynamic_ncols=True
    ):
        local_path = state.url_to_path.get(url)
        if local_path is None:
            logger.warning("No local path for %s — skipping rewrite", url)
            continue

        is_css = local_path.suffix == ".css"
        if is_css:
            rewritten = rewrite_css(text, final_url, state.url_to_path, local_path)
        else:
            rewritten = rewrite_html(text, final_url, state.url_to_path, local_path, strip_scripts=strip_scripts)

        save_text(local_path, rewritten, encoding)
        logger.debug("saved %s", local_path)


async def _dispatch(
    config: Config,
    client: httpx.AsyncClient,
    pw_fetcher: PlaywrightFetcher | None,
) -> None:
    """Run Mode A or Mode B crawl using the provided fetchers."""
    if config.pages:
        # Mode B: group by domain, share visited state per domain
        domain_states: dict[str, CrawlState] = {}
        total = len(config.pages)

        overall = tqdm(total=total, desc="Overall", unit="url", dynamic_ncols=True, position=0)
        for i, (url, depth) in enumerate(config.pages.items()):
            overall.set_description(f"Overall [{i + 1}/{total}]")
            parsed = urlparse(url)
            domain = parsed.netloc
            output_dir = resolve_output_dir(config, url)

            is_new_domain = domain not in domain_states
            if is_new_domain:
                domain_states[domain] = CrawlState()
            setup_domain_logging(domain, reset=is_new_domain)

            await crawl_one(url, depth, output_dir, config, client, domain_states[domain], pw_fetcher, overall_bar=overall)
            overall.update(1)

        overall.set_postfix_str("Rewriting...", refresh=True)

        # Rewrite once per domain after ALL pages are crawled
        for domain, state in domain_states.items():
            setup_domain_logging(domain)
            logger.info("Rewriting %d files for %s", len(state.pending_rewrites), domain)
            _rewrite_all(state, strip_scripts=config.use_playwright)

        overall.set_postfix_str("Done!", refresh=True)
        overall.close()

    elif config.start_url:
        # Mode A: single URL
        domain = urlparse(config.start_url).netloc
        setup_domain_logging(domain, reset=True)
        output_dir = resolve_output_dir(config, config.start_url)
        state = CrawlState()

        overall = tqdm(total=1, desc="Overall", unit="url", dynamic_ncols=True, position=0)
        await crawl_one(config.start_url, config.max_depth, output_dir, config, client, state, pw_fetcher, overall_bar=overall)
        overall.update(1)
        overall.set_postfix_str("Rewriting...", refresh=True)
        _rewrite_all(state, strip_scripts=config.use_playwright)
        overall.set_postfix_str("Done!", refresh=True)
        overall.close()

    else:
        raise ValueError("Either start_url or pages must be provided in config")


@beartype
async def crawl(config: Config) -> None:
    """Entry point: run Mode A (single URL) or Mode B (per-page JSON)."""
    async with build_client(config) as client:
        if config.use_playwright:
            async with PlaywrightFetcher(config) as pw_fetcher:
                await _dispatch(config, client, pw_fetcher)
        else:
            await _dispatch(config, client, None)
