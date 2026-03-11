from __future__ import annotations

from pathlib import Path

from beartype import beartype


@beartype
def save_bytes(path: Path, content: bytes) -> None:
    """Save raw bytes to disk, creating parent directories as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@beartype
def save_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Save text content to disk, creating parent directories as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding=encoding)
