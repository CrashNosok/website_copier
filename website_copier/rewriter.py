from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from beartype import beartype
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


@beartype
def url_to_local_path(url: str, output_dir: Path) -> Path:
    """Convert a URL to a local file path within output_dir.

    Rules:
      https://example.com/           → output_dir/index.html
      https://example.com/about      → output_dir/about/index.html
      https://example.com/css/a.css  → output_dir/css/a.css
    Query strings and fragments are stripped.
    """
    parsed = urlparse(url)
    path = parsed.path  # fragment and query already not here after urldefrag

    if not path or path == "/":
        return output_dir / "index.html"

    path = path.lstrip("/")
    p = Path(path)

    # No extension → treat as a directory index
    if not p.suffix:
        return output_dir / path / "index.html"

    return output_dir / path


@beartype
def compute_relative_url(from_file: Path, to_file: Path) -> str:
    """Compute a relative URL from from_file to to_file."""
    rel = os.path.relpath(str(to_file), str(from_file.parent))
    return rel.replace(os.sep, "/")


@beartype
def rewrite_html(
    html: str,
    page_url: str,
    url_to_path_map: dict[str, Path],
    page_local_path: Path,
    strip_scripts: bool = False,
) -> str:
    """Rewrite absolute URLs in HTML to relative local paths."""
    soup = BeautifulSoup(html, "html.parser")

    if strip_scripts:
        for tag in soup.find_all("script"):  # type: ignore[call-overload]
            tag.decompose()

    def resolve(raw_url: str) -> str | None:
        if not raw_url or raw_url.startswith(("data:", "javascript:", "#")):
            return None
        abs_url = urljoin(page_url, raw_url).split("#")[0]
        if abs_url in url_to_path_map:
            target = url_to_path_map[abs_url]
            # For index.html targets link to the parent directory (e.g. "about/")
            # instead of the explicit file ("about/index.html"). This preserves the
            # URL path that client-side routers (React Router, Vue Router) expect —
            # they match "/about/" but don't know about "/about/index.html".
            if target.name == "index.html":
                rel = compute_relative_url(page_local_path, target.parent)
                return rel if rel.endswith("/") else rel + "/"
            return compute_relative_url(page_local_path, target)
        # Page was not crawled. If the original href was relative or root-relative
        # (e.g. "/courses/publish/what-is-supabase"), the browser would resolve it
        # against the local server and get a 404. Return the absolute live URL instead
        # so the link goes to the real site rather than breaking locally.
        if not urlparse(raw_url).scheme:
            return abs_url
        return None

    def rewrite_attr(tag: object, attr: str) -> None:  # type: ignore[misc]
        val = getattr(tag, "get", lambda _: None)(attr)  # type: ignore[misc]
        if not val:
            return
        if isinstance(val, list):
            val = val[0]
        new_val = resolve(str(val))
        if new_val is not None:
            tag[attr] = new_val  # type: ignore[index]

    def rewrite_srcset(tag: object, attr: str = "srcset") -> None:  # type: ignore[misc]
        """Rewrite each URL in a srcset="url1 w1, url2 w2, ..." attribute."""
        val = getattr(tag, "get", lambda _: None)(attr)  # type: ignore[misc]
        if not val:
            return
        parts: list[str] = []
        for part in str(val).split(","):
            stripped = part.strip()
            if not stripped:
                continue
            tokens = stripped.split()
            new_url = resolve(tokens[0])
            if new_url is not None:
                tokens[0] = new_url
            parts.append(" ".join(tokens))
        tag[attr] = ", ".join(parts)  # type: ignore[index]

    _STYLE_URL_RE = re.compile(r"""url\(\s*(['"]?)([^'"\)\s]+)\1\s*\)""")

    def rewrite_inline_style(tag: object) -> None:  # type: ignore[misc]
        """Rewrite url() references inside a style="" attribute."""
        val = getattr(tag, "get", lambda _: None)("style")  # type: ignore[misc]
        if not val:
            return

        def _replace(m: re.Match[str]) -> str:
            quote = m.group(1)
            href = m.group(2)
            new_url = resolve(href)
            if new_url is not None:
                return f"url({quote}{new_url}{quote})"
            return m.group(0)

        tag["style"] = _STYLE_URL_RE.sub(_replace, str(val))  # type: ignore[index]

    for tag in soup.find_all("a", href=True):  # type: ignore[call-overload]
        rewrite_attr(tag, "href")

    for tag in soup.find_all("link", href=True):  # type: ignore[call-overload]
        rewrite_attr(tag, "href")

    for tag in soup.find_all("script", src=True):  # type: ignore[call-overload]
        rewrite_attr(tag, "src")

    for tag in soup.find_all("img"):  # type: ignore[call-overload]
        rewrite_attr(tag, "src")
        rewrite_srcset(tag)

    for tag in soup.find_all("source"):  # type: ignore[call-overload]
        rewrite_attr(tag, "src")
        rewrite_srcset(tag)

    for tag in soup.find_all("audio"):  # type: ignore[call-overload]
        rewrite_attr(tag, "src")

    for tag in soup.find_all("video"):  # type: ignore[call-overload]
        rewrite_attr(tag, "src")
        rewrite_attr(tag, "poster")

    for tag in soup.find_all(style=True):  # type: ignore[call-overload]
        rewrite_inline_style(tag)

    return str(soup)


@beartype
def rewrite_css(
    css_text: str,
    asset_url: str,
    url_to_path_map: dict[str, Path],
    css_local_path: Path,
) -> str:
    """Rewrite url() and @import references in CSS to relative local paths."""

    def replace_url(match: re.Match[str]) -> str:
        quote = match.group(1)
        inner = match.group(2)
        if not inner or inner.startswith("data:"):
            return match.group(0)
        abs_url = urljoin(asset_url, inner).split("#")[0]
        if abs_url not in url_to_path_map:
            return match.group(0)
        rel = compute_relative_url(css_local_path, url_to_path_map[abs_url])
        return f"url({quote}{rel}{quote})"

    result = re.sub(r"""url\(\s*(['"]?)([^'"\)\s]+)\1\s*\)""", replace_url, css_text)

    def replace_import(match: re.Match[str]) -> str:
        quote = match.group(1)
        inner = match.group(2)
        if not inner:
            return match.group(0)
        abs_url = urljoin(asset_url, inner).split("#")[0]
        if abs_url not in url_to_path_map:
            return match.group(0)
        rel = compute_relative_url(css_local_path, url_to_path_map[abs_url])
        return f"@import {quote}{rel}{quote}"

    result = re.sub(r"""@import\s+(['"])([^'"]+)\1""", replace_import, result)

    return result
