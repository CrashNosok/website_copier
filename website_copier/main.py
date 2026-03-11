from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from beartype import beartype

from .config import config_from_args
from .crawler import crawl


@beartype
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="website-copier",
        description="Crawl and save a website for offline viewing.",
    )
    parser.add_argument("--config", metavar="FILE", help="TOML config file (CLI flags override)")
    parser.add_argument("--url", metavar="URL", help="Start URL — Mode A (single URL + global depth)")
    parser.add_argument("--pages", metavar="FILE", help="JSON file with {url: depth} pairs — Mode B")
    parser.add_argument("--depth", type=int, metavar="N", help="Max crawl depth (default: 3)")
    parser.add_argument("--proxy", metavar="URL", help="HTTP proxy (http://user:pass@host:port)")
    parser.add_argument(
        "--playwright",
        action="store_true",
        help="Use headless Chromium to render pages (handles JS/SPA sites)",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose/debug logging")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    config = config_from_args(args)

    if not config.start_url and not config.pages:
        parser.error("Provide --url (Mode A), --pages (Mode B), or a --config file with start_url/pages_file.")
        sys.exit(1)

    asyncio.run(crawl(config))


if __name__ == "__main__":
    main()
