from __future__ import annotations

import argparse
import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast
from urllib.parse import urlparse

from beartype import beartype


@dataclass
class Config:
    # Mode A: single start URL with global depth
    start_url: str | None = None
    max_depth: int = 3

    # Mode B: per-page dict loaded from JSON {"url": depth, ...}
    pages: dict[str, int] = field(default_factory=lambda: dict[str, int]())

    # Output: always written to parsed_sites/<domain>/
    output_base: Path = field(default_factory=lambda: Path("parsed_sites"))

    same_domain_only: bool = True
    proxy: str | None = None  # "http://login:password@ip:port"
    cookies: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    # Full cookie objects from browser export (name, value, domain, path, secure, httpOnly, ...)
    raw_cookies: list[dict[str, object]] = field(
        default_factory=lambda: list[dict[str, object]]()
    )
    use_playwright: bool = False  # Use headless Chromium for JS-rendered sites
    media: bool = True           # Download images, audio, video, fonts


def _parse_cookies(items: list[dict[str, object]]) -> dict[str, str]:
    """Parse cookies from a list of dicts.

    Supports two formats:
    - Browser export: [{"name": "key", "value": "val", ...}]
    - Simple:         [{"key": "val"}, ...]
    """
    result: dict[str, str] = {}
    for item in items:
        if "name" in item and "value" in item:
            result[str(item["name"])] = str(item["value"])
        else:
            result.update({str(k): str(v) for k, v in item.items()})
    return result


@beartype
def load_config(path: Path) -> Config:
    """Load a Config from a TOML file."""
    with open(path, "rb") as f:
        data = tomllib.load(f)

    config = Config()

    if "start_url" in data:
        config.start_url = str(data["start_url"])
    if "max_depth" in data:
        config.max_depth = int(data["max_depth"])
    if "same_domain_only" in data:
        config.same_domain_only = bool(data["same_domain_only"])
    if "proxy" in data and data["proxy"]:
        config.proxy = str(data["proxy"])
    if "cookies_file" in data:
        cookies_path = Path(str(data["cookies_file"]))
        with open(cookies_path) as cf:
            raw: list[dict[str, object]] = json.load(cf)
        config.cookies = _parse_cookies(raw)
        config.raw_cookies = raw
    elif "cookies" in data and isinstance(data["cookies"], list):
        raw = cast(list[dict[str, object]], data["cookies"])
        config.cookies = _parse_cookies(raw)
        config.raw_cookies = raw
    if "pages_file" in data:
        pages_path = Path(str(data["pages_file"]))
        with open(pages_path) as pf:
            config.pages = json.load(pf)
    if "use_playwright" in data:
        config.use_playwright = bool(data["use_playwright"])
    if "media" in data:
        config.media = bool(data["media"])

    return config


@beartype
def _auto_load_cookies(config: Config) -> None:
    """Auto-load cookies.json from CWD if it exists, is non-empty, and no cookies are set yet."""
    if config.cookies:
        return
    cookies_path = Path("cookies.json")
    if not cookies_path.is_file():
        return
    try:
        with open(cookies_path) as f:
            raw: list[dict[str, object]] = json.load(f)
        if raw:
            config.cookies = _parse_cookies(raw)
            config.raw_cookies = raw
    except (json.JSONDecodeError, ValueError):
        pass


@beartype
def config_from_args(args: argparse.Namespace) -> Config:
    """Build a Config from parsed CLI arguments, optionally loading a TOML file first."""
    config = Config()

    # Load from config file first; CLI flags override
    if getattr(args, "config", None):
        config = load_config(Path(args.config))

    if getattr(args, "url", None):
        config.start_url = args.url
    if getattr(args, "depth", None) is not None:
        config.max_depth = args.depth
    if getattr(args, "proxy", None):
        config.proxy = args.proxy
    if getattr(args, "pages", None):
        with open(args.pages) as f:
            config.pages = json.load(f)
    if getattr(args, "playwright", False):
        config.use_playwright = True

    _auto_load_cookies(config)

    return config


@beartype
def resolve_output_dir(config: Config, url: str) -> Path:
    """Return parsed_sites/<netloc> for a given URL."""
    parsed = urlparse(url)
    netloc = parsed.netloc
    return config.output_base / netloc
