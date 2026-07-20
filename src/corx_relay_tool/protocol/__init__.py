"""Legacy CORX and Modbus TCP codecs."""

from .errors import ChecksumError, FrameFormatError, ProtocolError
from .formatting import ascii_to_bytes, bytes_to_ascii, format_hex, parse_hex
from .legacy import (
    LEGACY_PROFILE_PROVISIONAL,
    LEGACY_PROFILE_STATUS,
    LegacyCodec,
)
from .modbus import ModbusCodec

__all__ = [
    "ChecksumError",
    "FrameFormatError",
    "LEGACY_PROFILE_PROVISIONAL",
    "LEGACY_PROFILE_STATUS",
    "LegacyCodec",
    "ModbusCodec",
    "ProtocolError",
    "ascii_to_bytes",
    "bytes_to_ascii",
    "format_hex",
    "parse_hex",
]
