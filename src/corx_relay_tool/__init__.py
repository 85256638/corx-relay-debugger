"""Protocol core for the CORX relay debugging tool.

The GUI and network transport deliberately live outside this package-level API.
Only stable, dependency-free protocol/domain objects are re-exported here.
"""

from .domain import (
    LegacyAck,
    LegacyActiveUpload,
    LegacyRelayStatus,
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
    RelayState,
)
from .protocol import LegacyCodec, ModbusCodec
from .version import __version__

__all__ = [
    "LegacyAck",
    "LegacyActiveUpload",
    "LegacyCodec",
    "LegacyRelayStatus",
    "ModbusCodec",
    "ModbusExceptionResponse",
    "ModbusReadCoilsResponse",
    "ModbusWriteMultipleResponse",
    "ModbusWriteSingleResponse",
    "RelayState",
    "__version__",
]
