"""One error type for every failure the user or an assistant can see; each code maps to a CLI exit code."""

from __future__ import annotations

# Exit codes are part of the CLI contract (docs/cli.md).
EXIT_CODES = {
    "tool_error": 1,
    "internal": 1,
    "usage": 2,
    "permission_denied": 3,
    "unavailable": 4,
    "connection_error": 5,
    "timeout": 5,
    "invalid_input": 6,
    "config_error": 7,
}


class BridgeError(Exception):
    """A failure with a stable machine-readable ``code`` and a message safe to show (never a secret)."""

    def __init__(self, code: str, message: str, *, hint: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint

    @property
    def exit_code(self) -> int:
        return EXIT_CODES.get(self.code, 1)

    def to_dict(self) -> dict[str, str]:
        data = {"code": self.code, "message": self.message}
        if self.hint:
            data["hint"] = self.hint
        return data
