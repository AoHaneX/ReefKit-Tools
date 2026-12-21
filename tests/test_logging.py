import logging

from reefkit_bridge.core.logging import _RedactFilter, redact


def test_secrets_are_redacted_in_messages_and_tracebacks():
    assert redact("Authorization: Bearer abc.def and token=xyz and clm_AbC-123") == (
        "Authorization: [redacted] and [redacted] and [redacted]"
    )
    try:
        raise ValueError("bad header Bearer s3cret")
    except ValueError:
        import sys

        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed with %s", ("clm_zzz",), sys.exc_info())
    assert _RedactFilter().filter(record)
    text = logging.Formatter("%(message)s").format(record)
    assert "clm_zzz" not in text and "s3cret" not in text and "ValueError" in text
