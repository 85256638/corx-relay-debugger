"""Provisional codec for the vendor's legacy 16-bit CORX instruction set.

The source document itself labels this profile "not recommended".  It has
therefore intentionally been kept separate from Modbus TCP and is marked
provisional until frames are confirmed against a CX-5104E-L device.
"""

from __future__ import annotations

from typing import Final

from ..domain import LegacyAck, LegacyActiveUpload, LegacyRelayStatus, RelayState
from .errors import ChecksumError, FrameFormatError


LEGACY_PROFILE_PROVISIONAL: Final[bool] = True
LEGACY_PROFILE_STATUS: Final[str] = "provisional"

_COMMAND_HEADER: Final[bytes] = b"\xCC\xDD"
_STATUS_HEADER: Final[bytes] = b"\xAA\xBB"
_UPLOAD_HEADER: Final[bytes] = b"\xEE\xFF"
_SET_FUNCTION: Final[int] = 0xA1
_STATUS_FUNCTION: Final[int] = 0xB0
_UPLOAD_FUNCTION: Final[int] = 0xC0
_FRAME_END: Final[int] = 0x0D


class LegacyCodec:
    """Builder/parser for the four-channel legacy profile.

    Methods are static so callers can use either ``LegacyCodec.build_query()``
    or an instance without retaining protocol state.
    """

    PROFILE_PROVISIONAL: Final[bool] = LEGACY_PROFILE_PROVISIONAL
    PROFILE_STATUS: Final[str] = LEGACY_PROFILE_STATUS

    @staticmethod
    def build_set(
        channel: int | None,
        state: bool,
        channel_count: int = 4,
        *,
        address: int = 1,
    ) -> bytes:
        """Build an A1 command for one relay or for all relays.

        ``channel`` is one-based. ``None`` targets all channels in
        ``channel_count``. A disabled bit leaves the corresponding relay
        unchanged, as described by the vendor document.
        """

        _validate_channel_count(channel_count)
        _validate_address(address)
        if not isinstance(state, bool):
            raise TypeError("state must be bool")

        if channel is None:
            enable_mask = (1 << channel_count) - 1
        else:
            if not isinstance(channel, int) or isinstance(channel, bool):
                raise TypeError("channel must be an integer or None")
            if not 1 <= channel <= channel_count:
                raise ValueError(f"channel must be between 1 and {channel_count}")
            enable_mask = 1 << (channel - 1)
        control_mask = enable_mask if state else 0
        return LegacyCodec.build_set_mask(
            control_mask,
            enable_mask,
            address=address,
            channel_count=channel_count,
        )

    @staticmethod
    def build_set_mask(
        control_mask: int,
        enable_mask: int,
        *,
        address: int = 1,
        channel_count: int = 4,
    ) -> bytes:
        """Build an A1 command from raw control and enable masks."""

        _validate_channel_count(channel_count)
        _validate_address(address)
        allowed_mask = (1 << channel_count) - 1
        _validate_mask("control_mask", control_mask, allowed_mask)
        _validate_mask("enable_mask", enable_mask, allowed_mask)

        body = bytes((_SET_FUNCTION, address))
        body += control_mask.to_bytes(2, "big")
        body += enable_mask.to_bytes(2, "big")
        return _COMMAND_HEADER + body + _double_checksum(body)

    @staticmethod
    def build_query(*, address: int = 1) -> bytes:
        """Build the documented B0 relay-status query."""

        _validate_address(address)
        body = bytes((_STATUS_FUNCTION, address, 0x00, 0x00, _FRAME_END))
        return _COMMAND_HEADER + body + _double_checksum(body)

    @staticmethod
    def parse_response(
        data: bytes | bytearray | memoryview,
        *,
        channel_count: int = 4,
        allow_omitted_status_checksum: bool = False,
        allow_aa_tail_status_checksum: bool = False,
        expected_address: int | None = None,
    ) -> LegacyAck | LegacyRelayStatus | LegacyActiveUpload:
        """Parse ``OK!``, a B0 status reply, or a C0 active upload.

        Some network-controller firmware follows the vendor document's
        optional-checksum rule by returning ``00 00`` for a B0 status frame.
        Field-captured CX-5104E-L firmware also returns a valid first checksum
        byte followed by a fixed ``AA`` tail. Both compatibility forms require
        explicit opt-in; every other mismatch remains an error.
        ``expected_address`` binds a B0 reply to the queried device address.
        """

        _validate_channel_count(channel_count)
        if expected_address is not None:
            _validate_address(expected_address)
        raw = _as_bytes(data)

        # Some TCP terminal/firmware combinations append only line endings.
        if raw.rstrip(b"\r\n") == b"OK!":
            return LegacyAck(raw=raw)

        if raw.startswith(_STATUS_HEADER):
            return _parse_status(
                raw,
                channel_count,
                allow_omitted_checksum=allow_omitted_status_checksum,
                allow_aa_tail_checksum=allow_aa_tail_status_checksum,
                expected_address=expected_address,
            )
        if raw.startswith(_UPLOAD_HEADER):
            return _parse_active_upload(raw, channel_count)
        raise FrameFormatError("unsupported legacy response header or acknowledgement")


def _parse_status(
    raw: bytes,
    channel_count: int,
    *,
    allow_omitted_checksum: bool,
    allow_aa_tail_checksum: bool,
    expected_address: int | None,
) -> LegacyRelayStatus:
    if len(raw) != 9:
        raise FrameFormatError("B0 status response must be exactly 9 bytes")
    if raw[2] != _STATUS_FUNCTION:
        raise FrameFormatError(
            f"unsupported AA BB function code 0x{raw[2]:02X}; expected B0"
        )
    if raw[6] != _FRAME_END:
        raise FrameFormatError("B0 status response is missing the 0D end byte")
    if expected_address is not None and raw[3] != expected_address:
        raise FrameFormatError(
            f"B0 response address mismatch: got {raw[3]}, expected {expected_address}"
        )

    received_checksum = raw[7:9]
    expected_checksum = _double_checksum(raw[2:7])
    if received_checksum == expected_checksum:
        checksum_mode = "double"
    elif allow_omitted_checksum and received_checksum == b"\x00\x00":
        checksum_mode = "omitted"
    elif (
        allow_aa_tail_checksum
        and received_checksum[0] == expected_checksum[0]
        and received_checksum[1] == 0xAA
    ):
        checksum_mode = "first_byte_aa_tail"
    else:
        _verify_double_checksum(raw[2:7], received_checksum)
        raise AssertionError("unreachable checksum verification branch")

    mask = int.from_bytes(raw[4:6], "big")
    try:
        state = RelayState(mask=mask, channel_count=channel_count)
    except ValueError as exc:
        raise FrameFormatError(str(exc)) from exc
    return LegacyRelayStatus(
        address=raw[3],
        state=state,
        raw=raw,
        checksum_verified=checksum_mode == "double",
        checksum_mode=checksum_mode,
    )


def _parse_active_upload(raw: bytes, channel_count: int) -> LegacyActiveUpload:
    if channel_count > 8:
        raise FrameFormatError(
            "the 9-byte C0 active-upload format only represents 2/4/8 channels"
        )
    if len(raw) != 9:
        raise FrameFormatError("C0 active upload must be exactly 9 bytes")
    if raw[2] != _UPLOAD_FUNCTION:
        raise FrameFormatError(
            f"unsupported EE FF function code 0x{raw[2]:02X}; expected C0"
        )
    expected = sum(raw[2:8]) & 0xFF
    if raw[8] != expected:
        raise ChecksumError(
            f"active-upload checksum mismatch: got {raw[8]:02X}, "
            f"expected {expected:02X}"
        )

    masks = raw[4:8]
    try:
        states = tuple(
            RelayState(mask=mask, channel_count=channel_count) for mask in masks
        )
    except ValueError as exc:
        raise FrameFormatError(str(exc)) from exc
    return LegacyActiveUpload(
        address=raw[3],
        relays=states[0],
        inputs=states[1],
        triggered_high=states[2],
        triggered_low=states[3],
        raw=raw,
    )


def _double_checksum(body: bytes) -> bytes:
    first = sum(body) & 0xFF
    return bytes((first, (first * 2) & 0xFF))


def _verify_double_checksum(body: bytes, received: bytes) -> None:
    expected = _double_checksum(body)
    if received != expected:
        raise ChecksumError(
            f"legacy checksum mismatch: got {received.hex(' ').upper()}, "
            f"expected {expected.hex(' ').upper()}"
        )


def _validate_channel_count(channel_count: int) -> None:
    if not isinstance(channel_count, int) or isinstance(channel_count, bool):
        raise TypeError("channel_count must be an integer")
    if not 1 <= channel_count <= 16:
        raise ValueError("channel_count must be between 1 and 16")


def _validate_address(address: int) -> None:
    if not isinstance(address, int) or isinstance(address, bool):
        raise TypeError("address must be an integer")
    if not 0 <= address <= 0xFF:
        raise ValueError("address must be between 0 and 255")


def _validate_mask(name: str, mask: int, allowed_mask: int) -> None:
    if not isinstance(mask, int) or isinstance(mask, bool):
        raise TypeError(f"{name} must be an integer")
    if not 0 <= mask <= allowed_mask:
        raise ValueError(f"{name} must be between 0 and 0x{allowed_mask:X}")


def _as_bytes(data: bytes | bytearray | memoryview) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    return bytes(data)
