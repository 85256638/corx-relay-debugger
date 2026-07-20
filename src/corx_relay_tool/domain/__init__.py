"""Immutable data models returned by protocol parsers."""

from .models import (
    LegacyAck,
    LegacyActiveUpload,
    LegacyRelayStatus,
    LegacyResponse,
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
    RelayState,
)

__all__ = [
    "LegacyAck",
    "LegacyActiveUpload",
    "LegacyRelayStatus",
    "LegacyResponse",
    "ModbusExceptionResponse",
    "ModbusReadCoilsResponse",
    "ModbusResponse",
    "ModbusWriteMultipleResponse",
    "ModbusWriteSingleResponse",
    "RelayState",
]
