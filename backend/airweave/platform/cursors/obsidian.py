"""Obsidian cursor schema for incremental sync."""

from ._base import BaseCursor


class ObsidianCursor(BaseCursor):
    """Cursor for tracking the last modified time of notes."""

    last_modified: str = "1970-01-01T00:00:00Z"
