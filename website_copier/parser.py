from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urljoin, urlparse

from beartype import beartype
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class AssetKind(StrEnum):
    HTML = "html"
    CSS = "css"
    JS = "js"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    FONT = "font"
    OTHER = "other"


@dataclass
class Asset:
    original_url: str  # absolute URL
    kind: AssetKind


def _classify_url(url: str) -> AssetKind:
    path = urlparse(url).path.lower()
    if path.endswith((".html", ".htm")):
        return AssetKind.HTML
    if path.endswith(".css"):
        return AssetKind.CSS
    if path.endswith(".js"):
        return AssetKind.JS
    if path.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".avif", ".bmp", ".tiff")):
        return AssetKind.IMAGE
    if path.endswith((".mp3", ".ogg", ".wav", ".flac", ".aac", ".m4a", ".opus")):
        return AssetKind.AUDIO
    if path.endswith((".mp4", ".webm", ".ogv", ".avi", ".mov", ".mkv", ".m4v")):
        return AssetKind.VIDEO
    if path.endswith((".woff", ".woff2", ".ttf", ".eot", ".otf")):
        return AssetKind.FONT
    # No extension or trailing slash → likely HTML
    name = Path_name(path)
    if not name or "." not in name:
        return AssetKind.HTML
    return AssetKind.OTHER


def Path_name(path: str) -> str:
    """Return the last path segment."""
    return path.rstrip("/").rsplit("/", 1)[-1]


@beartype
def extract_links_from_html(html: str, base_url: str) -> list[Asset]:
    """Extract all asset links from an HTML page, resolving to absolute URLs."""
    assets: list[Asset] = []
    seen: set[str] = set()

    soup = BeautifulSoup(html, "html.parser")

    def add(url: str, kind: AssetKind) -> None:  # type: ignore[misc]
        if not url or url.startswith(("data:", "javascript:", "#")):
            return
        abs_url = urljoin(base_url, url)
        # Strip fragment
        abs_url = abs_url.split("#")[0]
        if not abs_url or abs_url in seen:
            return
        seen.add(abs_url)
        assets.append(Asset(original_url=abs_url, kind=kind))

    # <a href> — HTML links
    for tag in soup.find_all("a", href=True):  # type: ignore[call-overload]
        href = tag.get("href", "")
        if isinstance(href, list):
            href = href[0] if href else ""
        add(str(href), AssetKind.HTML)

    # <link href> — stylesheets, icons, etc.
    for tag in soup.find_all("link", href=True):  # type: ignore[call-overload]
        href = tag.get("href", "")
        if isinstance(href, list):
            href = href[0] if href else ""
        rel = tag.get("rel", [])
        rel_str = " ".join(rel).lower() if isinstance(rel, list) else str(rel).lower()
        if "stylesheet" in rel_str:
            add(str(href), AssetKind.CSS)
        elif "icon" in rel_str or "shortcut" in rel_str:
            add(str(href), AssetKind.IMAGE)
        else:
            add(str(href), AssetKind.OTHER)

    # <script src>
    for tag in soup.find_all("script", src=True):  # type: ignore[call-overload]
        src = tag.get("src", "")
        if isinstance(src, list):
            src = src[0] if src else ""
        add(str(src), AssetKind.JS)

    # <img src> and srcset
    for tag in soup.find_all("img"):  # type: ignore[call-overload]
        src = tag.get("src")
        if src:
            add(str(src), AssetKind.IMAGE)
        srcset = tag.get("srcset")
        if srcset:
            for part in str(srcset).split(","):
                url_part = part.strip().split()[0]
                if url_part:
                    add(url_part, AssetKind.IMAGE)

    # <source src/srcset> (picture/video/audio)
    for tag in soup.find_all("source"):  # type: ignore[call-overload]
        src = tag.get("src")
        if src:
            add(str(src), _classify_url(str(src)))
        srcset = tag.get("srcset")
        if srcset:
            for part in str(srcset).split(","):
                url_part = part.strip().split()[0]
                if url_part:
                    add(url_part, AssetKind.IMAGE)

    # <audio src> and <video src/poster>
    for tag in soup.find_all("audio"):  # type: ignore[call-overload]
        src = tag.get("src")
        if src:
            add(str(src), AssetKind.AUDIO)
    for tag in soup.find_all("video"):  # type: ignore[call-overload]
        src = tag.get("src")
        if src:
            add(str(src), AssetKind.VIDEO)
        poster = tag.get("poster")
        if poster:
            add(str(poster), AssetKind.IMAGE)

    # inline style="background-image: url(...)" and style="background: url(...)"
    _CSS_URL_RE = re.compile(r"""url\(\s*['"]?([^'"\)\s]+)['"]?\s*\)""")
    for tag in soup.find_all(style=True):  # type: ignore[call-overload]
        style_val = tag.get("style", "")
        for m in _CSS_URL_RE.finditer(str(style_val)):
            href = m.group(1)
            if href:
                add(href, _classify_url(href))

    return assets


@beartype
def extract_links_from_css(css_text: str, base_url: str) -> list[Asset]:
    """Extract asset links from CSS text (url() and @import)."""
    assets: list[Asset] = []
    seen: set[str] = set()

    def add(href: str, kind: AssetKind) -> None:  # type: ignore[misc]
        if not href or href.startswith("data:"):
            return
        abs_url = urljoin(base_url, href).split("#")[0]
        if abs_url in seen:
            return
        seen.add(abs_url)
        assets.append(Asset(original_url=abs_url, kind=kind))

    # url(...) — images, fonts, etc.
    for match in re.finditer(r"""url\(\s*(['"]?)([^'"\)\s]+)\1\s*\)""", css_text):
        href = match.group(2)
        add(href, _classify_url(href))

    # @import "..." or @import '...'
    for match in re.finditer(r"""@import\s+['"]([^'"]+)['"]""", css_text):
        add(match.group(1), AssetKind.CSS)

    return assets


@beartype
def should_follow(asset: Asset, base_domain: str, same_domain_only: bool) -> bool:
    """Return True if this HTML asset should be followed during BFS."""
    if asset.kind != AssetKind.HTML:
        return False
    if not same_domain_only:
        return True
    parsed = urlparse(asset.original_url)
    return parsed.netloc == base_domain
