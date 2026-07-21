"""Dependency-free domain models shared by the protocol and UI layers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union


@dataclass(frozen=True)
class RelayState:
    """A bit mask exposed as relay channels numbered from one.

    Bit zero maps to channel 1, which is the ordering used by both the legacy
    CORX protocol and Modbus coil payloads.
    """

    mask: int
    channel_count: int = 4

    def __post_init__(self) -> None:
        if not isinstance(self.mask, int) or isinstance(self.mask, bool):
            raise TypeError("mask must be an integer")
        if not isinstance(self.channel_count, int) or isinstance(
            self.channel_count, bool
        ):
            raise TypeError("channel_count must be an integer")
        if not 1 <= self.channel_count <= 16:
            raise ValueError("channel_count must be between 1 and 16")
        if not 0 <= self.mask <= self.allowed_mask:
            raise ValueError(
                f"mask 0x{self.mask:X} exceeds {self.channel_count} channels"
            )

    @property
    def allowed_mask(self) -> int:
        return (1 << self.channel_count) - 1

    @property
    def channels(self) -> tuple[bool, ...]:
        """Channel states in human order: channel 1, channel 2, ..."""

        return tuple(bool(self.mask & (1 << bit)) for bit in range(self.channel_count))

    @property
    def active_channels(self) -> tuple[int, ...]:
        return tuple(index for index, state in enumerate(self.channels, 1) if state)

    def is_on(self, channel: int) -> bool:
        if not isinstance(channel, int) or isinstance(channel, bool):
            raise TypeError("channel must be an integer")
        if not 1 <= channel <= self.channel_count:
            raise ValueError(
                f"channel must be between 1 and {self.channel_count}"
            )
        return bool(self.mask & (1 << (channel - 1)))

    @classmethod
    def from_channels(cls, channels: tuple[bool, ...] | list[bool]) -> "RelayState":
        if not channels:
            raise ValueError("at least one channel is required")
        if len(channels) > 16:
            raise ValueError("at most 16 channels are supported")
        mask = 0
        for bit, state in enumerate(channels):
            if not isinstance(state, bool):
                raise TypeError("channel states must be bool values")
            if state:
                mask |= 1 << bit
        return cls(mask=mask, channel_count=len(channels))


@dataclass(frozen=True)
class LegacyAck:
    """The ASCII ``OK!`` acknowledgement returned after a legacy command."""

    raw: bytes = b"OK!"

    @property
    def ok(self) -> bool:
        return True


@dataclass(frozen=True)
class LegacyRelayStatus:
    address: int
    state: RelayState
    raw: bytes
    checksum_verified: bool = True
    checksum_mode: Literal["double", "first_byte_aa_tail", "omitted"] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.checksum_verified, bool):
            raise TypeError("checksum_verified must be bool")
        mode = self.checksum_mode
        if mode is None:
            mode = "double" if self.checksum_verified else "omitted"
            object.__setattr__(self, "checksum_mode", mode)
        elif mode not in {"double", "first_byte_aa_tail", "omitted"}:
            raise ValueError(f"unsupported legacy checksum mode: {mode}")
        if self.checksum_verified != (mode == "double"):
            raise ValueError(
                "checksum_verified must be true exactly when checksum_mode is double"
            )

    @property
    def mask(self) -> int:
        return self.state.mask

    @property
    def payload_checksum_verified(self) -> bool:
        """Whether at least CH verifies the function-through-end payload."""

        return self.checksum_mode != "omitted"


@dataclass(frozen=True)
class LegacyActiveUpload:
    """Unsolicited 4/8-channel input and relay-state report (function C0)."""

    address: int
    relays: RelayState
    inputs: RelayState
    triggered_high: RelayState
    triggered_low: RelayState
    raw: bytes

    @property
    def relay_mask(self) -> int:
        return self.relays.mask

    @property
    def input_mask(self) -> int:
        return self.inputs.mask

    @property
    def triggered_high_mask(self) -> int:
        return self.triggered_high.mask

    @property
    def triggered_low_mask(self) -> int:
        return self.triggered_low.mask


LegacyResponse = Union[LegacyAck, LegacyRelayStatus, LegacyActiveUpload]


@dataclass(frozen=True)
class ModbusReadCoilsResponse:
    transaction_id: int
    unit_id: int
    coils: tuple[bool, ...]
    raw: bytes
    function_code: int = 0x01

    @property
    def mask(self) -> int:
        return sum((1 << bit) for bit, state in enumerate(self.coils) if state)


@dataclass(frozen=True)
class ModbusWriteSingleResponse:
    transaction_id: int
    unit_id: int
    address: int
    state: bool
    raw: bytes
    function_code: int = 0x05


@dataclass(frozen=True)
class ModbusWriteMultipleResponse:
    transaction_id: int
    unit_id: int
    address: int
    quantity: int
    raw: bytes
    function_code: int = 0x0F


@dataclass(frozen=True)
class ModbusExceptionResponse:
    transaction_id: int
    unit_id: int
    function_code: int
    exception_code: int
    raw: bytes


ModbusResponse = Union[
    ModbusReadCoilsResponse,
    ModbusWriteSingleResponse,
    ModbusWriteMultipleResponse,
    ModbusExceptionResponse,
]
