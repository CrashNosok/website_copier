from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urldefrag, urlparse

import httpx
from beartype import beartype

from .config import Config, resolve_output_dir
from .fetcher import FetchResult, build_client, fetch
from .parser import AssetKind, extract_links_from_css, extract_links_from_html, should_follow
from .rewriter import rewrite_css, rewrite_html, url_to_local_path
from .saver import save_bytes, save_text

logger = logging.getLogger(__name__)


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
    visited: set[str] = field(default_factory=set)
    url_to_path: dict[str, Path] = field(default_factory=dict)
    # url -> (text_content, encoding, final_url_after_redirects)
    pending_rewrites: dict[str, tuple[str, str, str]] = field(default_factory=dict)


@beartype
async def crawl_one(
    start_url: str,
    max_depth: int,
    output_dir: Path,
    config: Config,
    client: httpx.AsyncClient,
    state: CrawlState,
) -> None:
    """BFS crawl from a single start URL up to max_depth, then rewrite."""
    parsed_start = urlparse(start_url)
    base_domain = parsed_start.netloc

    start_norm = _normalize_url(start_url)
    if start_norm in state.visited:
        return

    html_queue: deque[tuple[str, int]] = deque([(start_norm, 0)])
    asset_queue: deque[str] = deque()

    # ── Phase 1: BFS over HTML pages ──────────────────────────────────────────
    while html_queue:
        url, depth = html_queue.popleft()
        url = _normalize_url(url)

        if url in state.visited:
            continue
        state.visited.add(url)

        logger.info("[depth=%d] %s", depth, url)
        result = await fetch(client, url)
        if result is None:
            continue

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

    # ── Phase 1b: Fetch all non-HTML assets ────────────────────────────────────
    while asset_queue:
        url = _normalize_url(asset_queue.popleft())

        if url in state.visited:
            continue
        state.visited.add(url)

        if config.same_domain_only:
            parsed = urlparse(url)
            if parsed.netloc and parsed.netloc != base_domain:
                continue

        logger.debug("asset %s", url)
        result = await fetch(client, url)
        if result is None:
            continue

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
        else:
            save_bytes(local_path, result.content)

    # ── Phase 2: Rewrite and save HTML/CSS ────────────────────────────────────
    for url, (text, encoding, final_url) in state.pending_rewrites.items():
        local_path = state.url_to_path.get(url)
        if local_path is None:
            logger.warning("No local path for %s — skipping rewrite", url)
            continue

        is_css = local_path.suffix == ".css"
        if is_css:
            rewritten = rewrite_css(text, final_url, state.url_to_path, local_path)
        else:
            rewritten = rewrite_html(text, final_url, state.url_to_path, local_path)

        save_text(local_path, rewritten, encoding)
        logger.debug("saved %s", local_path)


@beartype
async def crawl(config: Config) -> None:
    """Entry point: run Mode A (single URL) or Mode B (per-page JSON)."""
    async with build_client(config) as client:
        if config.pages:
            # Mode B: group by domain, share visited state per domain
            domain_states: dict[str, CrawlState] = {}

            for url, depth in config.pages.items():
                parsed = urlparse(url)
                domain = parsed.netloc
                output_dir = resolve_output_dir(config, url)

                if domain not in domain_states:
                    domain_states[domain] = CrawlState()

                await crawl_one(url, depth, output_dir, config, client, domain_states[domain])

        elif config.start_url:
            # Mode A: single URL
            output_dir = resolve_output_dir(config, config.start_url)
            state = CrawlState()
            await crawl_one(config.start_url, config.max_depth, output_dir, config, client, state)

        else:
            raise ValueError("Either start_url or pages must be provided in config")
