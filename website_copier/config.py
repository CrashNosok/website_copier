from __future__ import annotations

import argparse
import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from beartype import beartype


@dataclass
class Config:
    # Mode A: single start URL with global depth
    start_url: str | None = None
    max_depth: int = 3

    # Mode B: per-page dict loaded from JSON {"url": depth, ...}
    pages: dict[str, int] = field(default_factory=dict)

    # Output: always written to parsed_sites/<domain>/
    output_base: Path = field(default_factory=lambda: Path("parsed_sites"))

    same_domain_only: bool = True
    proxy: str | None = None  # "http://login:password@ip:port"
    cookies: dict[str, str] = field(default_factory=dict)
    use_playwright: bool = False  # Use headless Chromium for JS-rendered sites


@beartype
def load_config(path: Path) -> Config:
    """Load a Config from a TOML file."""
    with open(path, "rb") as f:
        data = tomllib.load(f)

    config = Config()

    if "start_url" in data:
        config.start_url = str(data["start_url"])
    if "max_depth" in data:
        config.max_depth = int(data["max_depth"])  # type: ignore[arg-type]
    if "same_domain_only" in data:
        config.same_domain_only = bool(data["same_domain_only"])
    if "proxy" in data and data["proxy"]:
        config.proxy = str(data["proxy"])
    if "cookies" in data and isinstance(data["cookies"], dict):
        config.cookies = {str(k): str(v) for k, v in data["cookies"].items()}
    if "pages_file" in data:
        pages_path = Path(str(data["pages_file"]))
        with open(pages_path) as pf:
            config.pages = json.load(pf)
    if "use_playwright" in data:
        config.use_playwright = bool(data["use_playwright"])

    return config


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

    return config


@beartype
def resolve_output_dir(config: Config, url: str) -> Path:
    """Return parsed_sites/<netloc> for a given URL."""
    parsed = urlparse(url)
    netloc = parsed.netloc
    return config.output_base / netloc
