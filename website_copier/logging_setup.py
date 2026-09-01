from __future__ import annotations

import logging
from pathlib import Path

from beartype import beartype


def _clear_handlers(logger: logging.Logger) -> None:
    """Detach and close all handlers owned by the logger."""
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


@beartype
def init_logging(verbose: bool) -> None:
    """Configure root logger: no console output, file handlers added per-domain later."""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    _clear_handlers(root)


@beartype
def setup_domain_logging(domain: str, *, reset: bool = False) -> None:
    """Write subsequent messages to logs/<domain>/, optionally replacing old logs."""
    log_dir = Path("logs") / domain
    log_dir.mkdir(parents=True, exist_ok=True)

    log_format = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    root = logging.getLogger()

    _clear_handlers(root)
    mode = "w" if reset else "a"

    # All logs → logs/<domain>/log.log
    all_handler = logging.FileHandler(log_dir / "log.log", mode=mode, encoding="utf-8")
    all_handler.setLevel(logging.DEBUG)
    all_handler.setFormatter(logging.Formatter(log_format, datefmt=date_format))
    root.addHandler(all_handler)

    # Errors only → logs/<domain>/errors.log
    err_handler = logging.FileHandler(log_dir / "errors.log", mode=mode, encoding="utf-8")
    err_handler.setLevel(logging.WARNING)
    err_handler.setFormatter(logging.Formatter(log_format, datefmt=date_format))
    root.addHandler(err_handler)
