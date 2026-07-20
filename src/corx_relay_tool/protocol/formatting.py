"""Strict text/byte conversion helpers for a TCP debugging console."""

from __future__ import annotations

import re
from typing import SupportsBytes


_HEX_PREFIX_RE = re.compile(r"(?i)(?:0x|\\x)")
_HEX_SEPARATORS_RE = re.compile(r"[\s,:;_\-]+")
_HEX_RE = re.compile(r"[0-9a-fA-F]*\Z")


def parse_hex(text: str) -> bytes:
    """Parse common human-entered hexadecimal forms.

    Whitespace, commas, colons, semicolons, underscores, dashes, ``0x`` and
    ``\\x`` prefixes are accepted. An odd nibble or any other character is an
    error instead of being silently discarded.
    """

    if not isinstance(text, str):
        raise TypeError("hex input must be text")
    compact = _HEX_PREFIX_RE.sub("", text.strip())
    compact = _HEX_SEPARATORS_RE.sub("", compact)
    if not _HEX_RE.fullmatch(compact):
        raise ValueError("hex input contains a non-hexadecimal character")
    if len(compact) % 2:
        raise ValueError("hex input must contain an even number of digits")
    return bytes.fromhex(compact)


def format_hex(
    data: bytes | bytearray | memoryview | SupportsBytes,
    separator: str = " ",
    *,
    uppercase: bool = True,
) -> str:
    """Format bytes as two-digit octets for display or copy/paste."""

    raw = _coerce_bytes(data)
    rendered = separator.join(f"{value:02X}" for value in raw)
    return rendered if uppercase else rendered.lower()


def ascii_to_bytes(text: str) -> bytes:
    """Encode strict 7-bit ASCII text."""

    if not isinstance(text, str):
        raise TypeError("ASCII input must be text")
    return text.encode("ascii", errors="strict")


def bytes_to_ascii(
    data: bytes | bytearray | memoryview | SupportsBytes,
    *,
    errors: str = "strict",
) -> str:
    """Decode bytes using ASCII and an explicit Python codec error policy."""

    return _coerce_bytes(data).decode("ascii", errors=errors)


def _coerce_bytes(
    data: bytes | bytearray | memoryview | SupportsBytes,
) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, (bytearray, memoryview)):
        return bytes(data)
    bytes_method = getattr(data, "__bytes__", None)
    if bytes_method is None:
        raise TypeError("data must be bytes-like")
    try:
        raw = bytes_method()
    except (TypeError, ValueError) as exc:
        raise TypeError("data must be bytes-like") from exc
    if not isinstance(raw, bytes):
        raise TypeError("data.__bytes__() must return bytes")
    return raw
