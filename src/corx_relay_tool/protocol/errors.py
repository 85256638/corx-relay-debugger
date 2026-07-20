"""Exceptions raised for malformed or unsupported wire data."""


class ProtocolError(ValueError):
    """Base class for protocol encoding and decoding errors."""


class FrameFormatError(ProtocolError):
    """A frame is truncated, internally inconsistent, or unsupported."""


class ChecksumError(ProtocolError):
    """A legacy CORX checksum did not match the received bytes."""
