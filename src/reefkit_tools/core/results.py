"""A tool result that carries images next to its data (previews). Plain results stay plain dicts and lists."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class WithImages:
    """``data`` is the structured answer; ``images`` are ``(mime type, base64 text)`` pairs sent as MCP image content."""

    data: Any
    images: list[tuple[str, str]] = field(default_factory=list)


def without_images(value: Any) -> Any:
    """What a text-only consumer (the CLI) gets: the data, with a note of what was left out."""
    if not isinstance(value, WithImages):
        return value
    notes = [{"mime": mime, "base64_chars": len(data)} for mime, data in value.images]
    if isinstance(value.data, dict):
        return {**value.data, "images_omitted": notes}
    return {"result": value.data, "images_omitted": notes}
