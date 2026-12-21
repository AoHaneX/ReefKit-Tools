"""Logging goes to stderr only (stdout belongs to the MCP protocol or to the CLI result) and never shows secrets."""

from __future__ import annotations

import logging
import os
import re
import sys

# Claminder tokens (clm_ static, clr_ refresh), bearer headers and key=value secrets.
_SECRETS = re.compile(r"(clm_|clr_)[A-Za-z0-9_\-]+|(?i:bearer)\s+\S+|(?i:(?:token|secret|password)=)\S+")


def redact(text: str) -> str:
    return _SECRETS.sub("[redacted]", text)


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        if record.exc_info:  # the formatter appends the traceback after filters run: redact it here
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        return True


def setup_logging() -> None:
    level = os.environ.get("REEFKIT_BRIDGE_LOG", "warning").upper()
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(_RedactFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level, logging.WARNING))
