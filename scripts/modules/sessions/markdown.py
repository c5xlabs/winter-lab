"""Setting a session's text as markdown."""

from __future__ import annotations


def fence(text: str, limit: int = 3000) -> str:
    """Text as a code block, cut where it runs long."""
    body = text if len(text) <= limit else text[:limit] + "\n…(truncated)"
    return f"```\n{body}\n```\n\n"
