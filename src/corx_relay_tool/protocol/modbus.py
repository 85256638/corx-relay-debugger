"""Small, dependency-free Modbus TCP codec for relay coil operations."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from ..domain import (
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
)
from .errors import FrameFormatError


_READ_COILS: Final[int] = 0x01
_WRITE_SINGLE_COIL: Final[int] = 0x05
_WRITE_MULTIPLE_COILS: Final[int] = 0x0F


class ModbusCodec:
    """Builders and response parser for Modbus TCP functions 01, 05 and 0F."""

    @staticmethod
    def build_read_coils(
        transaction_id: int,
        unit_id: int,
        address: int,
        quantity: int,
    ) -> bytes:
        """Build function 01 (Read Coils), using zero-based coil addresses."""

        _validate_transaction_id(transaction_id)
        _validate_unit_id(unit_id)
        _validate_address(address)
        _validate_quantity(quantity, maximum=2000)
        if address + quantity > 0x10000:
            raise ValueError("coil range exceeds address 0xFFFF")
        pdu = bytes((_READ_COILS,)) + address.to_bytes(2, "big")
        pdu += quantity.to_bytes(2, "big")
        return _with_mbap(transaction_id, unit_id, pdu)

    @staticmethod
    def build_write_single(
        transaction_id: int,
        unit_id: int,
        address: int,
        state: bool,
    ) -> bytes:
        """Build function 05 (Write Single Coil)."""

        _validate_transaction_id(transaction_id)
        _validate_unit_id(unit_id)
        _validate_address(address)
        if not isinstance(state, bool):
            raise TypeError("state must be bool")
        value = b"\xFF\x00" if state else b"\x00\x00"
        pdu = bytes((_WRITE_SINGLE_COIL,)) + address.to_bytes(2, "big") + value
        return _with_mbap(transaction_id, unit_id, pdu)

    @staticmethod
    def build_write_multiple(
        transaction_id: int,
        unit_id: int,
        address: int,
        states: Iterable[bool],
    ) -> bytes:
        """Build function 0F; coils are packed least-significant-bit first."""

        _validate_transaction_id(transaction_id)
        _validate_unit_id(unit_id)
        _validate_address(address)
        try:
            values = tuple(states)
        except TypeError as exc:
            raise TypeError("states must be an iterable of bool values") from exc
        _validate_quantity(len(values), maximum=1968)
        if any(not isinstance(state, bool) for state in values):
            raise TypeError("states must contain only bool values")
        if address + len(values) > 0x10000:
            raise ValueError("coil range exceeds address 0xFFFF")

        packed = bytearray((len(values) + 7) // 8)
        for bit, state in enumerate(values):
            if state:
                packed[bit // 8] |= 1 << (bit % 8)
        pdu = bytes((_WRITE_MULTIPLE_COILS,)) + address.to_bytes(2, "big")
        pdu += len(values).to_bytes(2, "big") + bytes((len(packed),)) + packed
        return _with_mbap(transaction_id, unit_id, pdu)

    @staticmethod
    def parse_response(
        data: bytes | bytearray | memoryview,
        *,
        quantity: int | None = None,
    ) -> (
        ModbusReadCoilsResponse
        | ModbusWriteSingleResponse
        | ModbusWriteMultipleResponse
        | ModbusExceptionResponse
    ):
        """Parse a complete Modbus TCP response ADU.

        For function 01, pass the requested ``quantity`` to remove padding bits
        from the final data byte. If omitted, all returned byte bits are kept.
        """

        raw = _as_bytes(data)
        transaction_id, unit_id, pdu = _parse_mbap(raw)
        function_code = pdu[0]

        if function_code & 0x80:
            if len(pdu) != 2:
                raise FrameFormatError("Modbus exception PDU must be 2 bytes")
            original_function = function_code & 0x7F
            if original_function not in (
                _READ_COILS,
                _WRITE_SINGLE_COIL,
                _WRITE_MULTIPLE_COILS,
            ):
                raise FrameFormatError(
                    f"unsupported Modbus exception function 0x{original_function:02X}"
                )
            return ModbusExceptionResponse(
                transaction_id=transaction_id,
                unit_id=unit_id,
                function_code=original_function,
                exception_code=pdu[1],
                raw=raw,
            )

        if function_code == _READ_COILS:
            return _parse_read_coils(raw, transaction_id, unit_id, pdu, quantity)
        if function_code == _WRITE_SINGLE_COIL:
            return _parse_write_single(raw, transaction_id, unit_id, pdu)
        if function_code == _WRITE_MULTIPLE_COILS:
            return _parse_write_multiple(raw, transaction_id, unit_id, pdu)
        raise FrameFormatError(f"unsupported Modbus function 0x{function_code:02X}")


def _parse_read_coils(
    raw: bytes,
    transaction_id: int,
    unit_id: int,
    pdu: bytes,
    quantity: int | None,
) -> ModbusReadCoilsResponse:
    if len(pdu) < 2:
        raise FrameFormatError("function 01 response is missing its byte count")
    byte_count = pdu[1]
    if byte_count == 0:
        raise FrameFormatError("function 01 response byte count cannot be zero")
    if byte_count > 250:
        raise FrameFormatError("function 01 response byte count cannot exceed 250")
    if len(pdu) != byte_count + 2:
        raise FrameFormatError(
            "function 01 byte count does not match the response payload"
        )
    coils = tuple(
        bool(value & (1 << bit))
        for value in pdu[2:]
        for bit in range(8)
    )
    if quantity is not None:
        _validate_quantity(quantity, maximum=2000)
        expected_byte_count = (quantity + 7) // 8
        if byte_count != expected_byte_count:
            raise FrameFormatError(
                "function 01 byte count does not match the requested quantity"
            )
        used_bits_in_last_byte = quantity % 8
        if used_bits_in_last_byte:
            unused_mask = 0xFF ^ ((1 << used_bits_in_last_byte) - 1)
            if pdu[-1] & unused_mask:
                raise FrameFormatError(
                    "function 01 response has non-zero unused padding bits"
                )
        coils = coils[:quantity]
    return ModbusReadCoilsResponse(
        transaction_id=transaction_id,
        unit_id=unit_id,
        coils=coils,
        raw=raw,
    )


def _parse_write_single(
    raw: bytes, transaction_id: int, unit_id: int, pdu: bytes
) -> ModbusWriteSingleResponse:
    if len(pdu) != 5:
        raise FrameFormatError("function 05 response PDU must be 5 bytes")
    value = pdu[3:5]
    if value == b"\xFF\x00":
        state = True
    elif value == b"\x00\x00":
        state = False
    else:
        raise FrameFormatError("function 05 coil value must be FF00 or 0000")
    return ModbusWriteSingleResponse(
        transaction_id=transaction_id,
        unit_id=unit_id,
        address=int.from_bytes(pdu[1:3], "big"),
        state=state,
        raw=raw,
    )


def _parse_write_multiple(
    raw: bytes, transaction_id: int, unit_id: int, pdu: bytes
) -> ModbusWriteMultipleResponse:
    if len(pdu) != 5:
        raise FrameFormatError("function 0F response PDU must be 5 bytes")
    quantity = int.from_bytes(pdu[3:5], "big")
    try:
        _validate_quantity(quantity, maximum=1968)
    except (TypeError, ValueError) as exc:
        raise FrameFormatError(str(exc)) from exc
    address = int.from_bytes(pdu[1:3], "big")
    if address + quantity > 0x10000:
        raise FrameFormatError("function 0F response coil range exceeds 0xFFFF")
    return ModbusWriteMultipleResponse(
        transaction_id=transaction_id,
        unit_id=unit_id,
        address=address,
        quantity=quantity,
        raw=raw,
    )


def _with_mbap(transaction_id: int, unit_id: int, pdu: bytes) -> bytes:
    length = len(pdu) + 1  # unit identifier plus PDU
    return (
        transaction_id.to_bytes(2, "big")
        + b"\x00\x00"
        + length.to_bytes(2, "big")
        + bytes((unit_id,))
        + pdu
    )


def _parse_mbap(raw: bytes) -> tuple[int, int, bytes]:
    if len(raw) < 9:
        raise FrameFormatError("Modbus TCP response is shorter than 9 bytes")
    transaction_id = int.from_bytes(raw[0:2], "big")
    protocol_id = int.from_bytes(raw[2:4], "big")
    if protocol_id != 0:
        raise FrameFormatError("Modbus TCP protocol identifier must be zero")
    declared_length = int.from_bytes(raw[4:6], "big")
    if declared_length < 3:
        raise FrameFormatError("Modbus TCP length must include unit, function and data")
    if len(raw) != declared_length + 6:
        raise FrameFormatError(
            f"MBAP length says {declared_length} bytes, "
            f"but frame contains {len(raw) - 6}"
        )
    return transaction_id, raw[6], raw[7:]


def _validate_transaction_id(transaction_id: int) -> None:
    _validate_uint("transaction_id", transaction_id, 0xFFFF)


def _validate_unit_id(unit_id: int) -> None:
    _validate_uint("unit_id", unit_id, 0xFF)


def _validate_address(address: int) -> None:
    _validate_uint("address", address, 0xFFFF)


def _validate_quantity(quantity: int, *, maximum: int) -> None:
    if not isinstance(quantity, int) or isinstance(quantity, bool):
        raise TypeError("quantity must be an integer")
    if not 1 <= quantity <= maximum:
        raise ValueError(f"quantity must be between 1 and {maximum}")


def _validate_uint(name: str, value: int, maximum: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if not 0 <= value <= maximum:
        raise ValueError(f"{name} must be between 0 and {maximum}")


def _as_bytes(data: bytes | bytearray | memoryview) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    return bytes(data)
