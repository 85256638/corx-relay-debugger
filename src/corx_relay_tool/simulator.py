"""Stateful TCP simulator for the CORX relay protocols.

The simulator deliberately depends only on the Python standard library and
the project's dependency-free protocol/domain modules.  It is useful for
developing the GUI without a relay controller on the network.
"""

from __future__ import annotations

import argparse
import socketserver
import threading
from collections.abc import Iterable, Sequence
from typing import Final

from .domain import RelayState
from .protocol import LegacyCodec


_LEGACY_HEADER: Final[bytes] = b"\xCC\xDD"
_LEGACY_SET: Final[int] = 0xA1
_LEGACY_QUERY: Final[int] = 0xB0
_LEGACY_FRAME_LENGTHS: Final[dict[int, int]] = {
    _LEGACY_SET: 10,
    _LEGACY_QUERY: 9,
}

_MODBUS_READ_COILS: Final[int] = 0x01
_MODBUS_WRITE_SINGLE: Final[int] = 0x05
_MODBUS_WRITE_MULTIPLE: Final[int] = 0x0F
_MODBUS_MAX_MBAP_LENGTH: Final[int] = 254  # unit identifier plus a 253-byte PDU


class RelayBank:
    """Thread-safe shared state for four visible relays and eight wire coils."""

    def __init__(
        self,
        *,
        channel_count: int = 4,
        wire_coil_count: int = 8,
        coil_base: int = 0,
        initial_mask: int = 0,
    ) -> None:
        _validate_positive_int("channel_count", channel_count, maximum=16)
        _validate_positive_int("wire_coil_count", wire_coil_count, maximum=2000)
        if wire_coil_count < channel_count:
            raise ValueError("wire_coil_count cannot be less than channel_count")
        _validate_uint16("coil_base", coil_base)
        if coil_base + wire_coil_count > 0x10000:
            raise ValueError("wire coil range exceeds address 0xFFFF")
        if not isinstance(initial_mask, int) or isinstance(initial_mask, bool):
            raise TypeError("initial_mask must be an integer")
        visible_mask = (1 << channel_count) - 1
        if not 0 <= initial_mask <= visible_mask:
            raise ValueError(f"initial_mask must be between 0 and 0x{visible_mask:X}")

        self.channel_count = channel_count
        self.wire_coil_count = wire_coil_count
        self.coil_base = coil_base
        self._lock = threading.RLock()
        self._coils = [
            bool(initial_mask & (1 << bit)) for bit in range(wire_coil_count)
        ]

    @property
    def coils(self) -> tuple[bool, ...]:
        """Return all Modbus wire coils, including the four non-visible bits."""

        with self._lock:
            return tuple(self._coils)

    @property
    def state(self) -> RelayState:
        """Return the four-channel state exposed by the physical relay model."""

        with self._lock:
            mask = sum(
                1 << bit
                for bit, enabled in enumerate(self._coils[: self.channel_count])
                if enabled
            )
        return RelayState(mask=mask, channel_count=self.channel_count)

    @property
    def visible_state(self) -> RelayState:
        """Readable alias that makes the 4-of-8 mapping explicit."""

        return self.state

    def apply_legacy_masks(self, control_mask: int, enable_mask: int) -> RelayState:
        """Atomically apply the vendor A1 control/enable mask semantics."""

        allowed_mask = (1 << self.channel_count) - 1
        _validate_mask("control_mask", control_mask, allowed_mask)
        _validate_mask("enable_mask", enable_mask, allowed_mask)
        with self._lock:
            for bit in range(self.channel_count):
                if enable_mask & (1 << bit):
                    self._coils[bit] = bool(control_mask & (1 << bit))
            mask = sum(
                1 << bit
                for bit, enabled in enumerate(self._coils[: self.channel_count])
                if enabled
            )
        return RelayState(mask=mask, channel_count=self.channel_count)

    def read_coils(self, address: int, quantity: int) -> tuple[bool, ...]:
        offset = self._offset(address, quantity)
        with self._lock:
            return tuple(self._coils[offset : offset + quantity])

    def write_single(self, address: int, state: bool) -> None:
        if not isinstance(state, bool):
            raise TypeError("state must be bool")
        offset = self._offset(address, 1)
        with self._lock:
            self._coils[offset] = state

    def write_multiple(self, address: int, states: Iterable[bool]) -> None:
        try:
            values = tuple(states)
        except TypeError as exc:
            raise TypeError("states must be an iterable of bool values") from exc
        if not values:
            raise ValueError("at least one coil state is required")
        if any(not isinstance(state, bool) for state in values):
            raise TypeError("states must contain only bool values")
        offset = self._offset(address, len(values))
        with self._lock:
            self._coils[offset : offset + len(values)] = values

    def _offset(self, address: int, quantity: int) -> int:
        _validate_uint16("address", address)
        _validate_positive_int("quantity", quantity, maximum=2000)
        offset = address - self.coil_base
        if offset < 0 or offset + quantity > self.wire_coil_count:
            raise IndexError("coil range is outside the simulated wire coils")
        return offset


class LegacyProtocolSimulator:
    """Pure protocol engine for complete legacy A1 and B0 request frames."""

    def __init__(self, bank: RelayBank, *, address: int = 1) -> None:
        if not isinstance(address, int) or isinstance(address, bool):
            raise TypeError("address must be an integer")
        if not 0 <= address <= 0xFF:
            raise ValueError("address must be between 0 and 255")
        self.bank = bank
        self.address = address

    def handle_frame(self, frame: bytes | bytearray | memoryview) -> bytes | None:
        raw = _as_bytes(frame)
        if len(raw) < 4 or raw[:2] != _LEGACY_HEADER:
            return None
        if raw[3] != self.address:
            return None

        function = raw[2]
        if function == _LEGACY_SET:
            if len(raw) != _LEGACY_FRAME_LENGTHS[_LEGACY_SET]:
                return None
            control_mask = int.from_bytes(raw[4:6], "big")
            enable_mask = int.from_bytes(raw[6:8], "big")
            try:
                expected = LegacyCodec.build_set_mask(
                    control_mask,
                    enable_mask,
                    address=self.address,
                    channel_count=self.bank.channel_count,
                )
            except (TypeError, ValueError):
                return None
            if raw != expected:
                return None
            self.bank.apply_legacy_masks(control_mask, enable_mask)
            return b"OK!"

        if function == _LEGACY_QUERY:
            if raw != LegacyCodec.build_query(address=self.address):
                return None
            return self._build_status_response()
        return None

    def _build_status_response(self) -> bytes:
        body = bytes((_LEGACY_QUERY, self.address))
        body += self.bank.state.mask.to_bytes(2, "big") + b"\x0D"
        checksum = sum(body) & 0xFF
        return b"\xAA\xBB" + body + bytes((checksum, (checksum * 2) & 0xFF))


class ModbusProtocolSimulator:
    """Pure Modbus TCP server engine for functions 01, 05 and 0F."""

    def __init__(self, bank: RelayBank, *, unit_id: int | None = 1) -> None:
        if unit_id is not None:
            if not isinstance(unit_id, int) or isinstance(unit_id, bool):
                raise TypeError("unit_id must be an integer or None")
            if not 0 <= unit_id <= 0xFF:
                raise ValueError("unit_id must be between 0 and 255")
        self.bank = bank
        self.unit_id = unit_id

    def handle_frame(self, frame: bytes | bytearray | memoryview) -> bytes | None:
        raw = _as_bytes(frame)
        if len(raw) < 8 or raw[2:4] != b"\x00\x00":
            return None
        declared_length = int.from_bytes(raw[4:6], "big")
        if declared_length < 2 or len(raw) != declared_length + 6:
            return None
        transaction_id = raw[:2]
        unit_id = raw[6]
        if self.unit_id is not None and unit_id != self.unit_id:
            return None
        pdu = raw[7:]
        function = pdu[0]

        if function == _MODBUS_READ_COILS:
            response_pdu = self._read_coils(pdu)
        elif function == _MODBUS_WRITE_SINGLE:
            response_pdu = self._write_single(pdu)
        elif function == _MODBUS_WRITE_MULTIPLE:
            response_pdu = self._write_multiple(pdu)
        else:
            response_pdu = _modbus_exception(function, 0x01)
        return _with_mbap(transaction_id, unit_id, response_pdu)

    def _read_coils(self, pdu: bytes) -> bytes:
        if len(pdu) != 5:
            return _modbus_exception(_MODBUS_READ_COILS, 0x03)
        address = int.from_bytes(pdu[1:3], "big")
        quantity = int.from_bytes(pdu[3:5], "big")
        if not 1 <= quantity <= 2000:
            return _modbus_exception(_MODBUS_READ_COILS, 0x03)
        try:
            coils = self.bank.read_coils(address, quantity)
        except IndexError:
            return _modbus_exception(_MODBUS_READ_COILS, 0x02)
        packed = bytearray((quantity + 7) // 8)
        for bit, state in enumerate(coils):
            if state:
                packed[bit // 8] |= 1 << (bit % 8)
        return bytes((_MODBUS_READ_COILS, len(packed))) + bytes(packed)

    def _write_single(self, pdu: bytes) -> bytes:
        if len(pdu) != 5:
            return _modbus_exception(_MODBUS_WRITE_SINGLE, 0x03)
        address = int.from_bytes(pdu[1:3], "big")
        value = pdu[3:5]
        if value == b"\xFF\x00":
            state = True
        elif value == b"\x00\x00":
            state = False
        else:
            return _modbus_exception(_MODBUS_WRITE_SINGLE, 0x03)
        try:
            self.bank.write_single(address, state)
        except IndexError:
            return _modbus_exception(_MODBUS_WRITE_SINGLE, 0x02)
        return pdu

    def _write_multiple(self, pdu: bytes) -> bytes:
        if len(pdu) < 6:
            return _modbus_exception(_MODBUS_WRITE_MULTIPLE, 0x03)
        address = int.from_bytes(pdu[1:3], "big")
        quantity = int.from_bytes(pdu[3:5], "big")
        byte_count = pdu[5]
        expected_byte_count = (quantity + 7) // 8
        if not 1 <= quantity <= 1968:
            return _modbus_exception(_MODBUS_WRITE_MULTIPLE, 0x03)
        if byte_count != expected_byte_count or len(pdu) != 6 + byte_count:
            return _modbus_exception(_MODBUS_WRITE_MULTIPLE, 0x03)
        states = tuple(
            bool(pdu[6 + bit // 8] & (1 << (bit % 8))) for bit in range(quantity)
        )
        try:
            self.bank.write_multiple(address, states)
        except IndexError:
            return _modbus_exception(_MODBUS_WRITE_MULTIPLE, 0x02)
        return bytes((_MODBUS_WRITE_MULTIPLE,)) + pdu[1:5]


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _ThreadingUDPServer(socketserver.ThreadingMixIn, socketserver.UDPServer):
    allow_reuse_address = True
    daemon_threads = True


class _LegacyTCPServer(_ThreadingTCPServer):
    protocol: LegacyProtocolSimulator


class _LegacyUDPServer(_ThreadingUDPServer):
    protocol: LegacyProtocolSimulator


class _ModbusTCPServer(_ThreadingTCPServer):
    protocol: ModbusProtocolSimulator


class _LegacyTCPHandler(socketserver.BaseRequestHandler):
    server: _LegacyTCPServer

    def handle(self) -> None:
        buffer = bytearray()
        try:
            while chunk := self.request.recv(4096):
                buffer.extend(chunk)
                for frame in _extract_legacy_frames(buffer):
                    response = self.server.protocol.handle_frame(frame)
                    if response is not None:
                        self.request.sendall(response)
        except (ConnectionError, OSError):
            return


class _LegacyUDPHandler(socketserver.BaseRequestHandler):
    server: _LegacyUDPServer

    def handle(self) -> None:
        data, datagram_socket = self.request
        buffer = bytearray(data)
        try:
            for frame in _extract_legacy_frames(buffer):
                response = self.server.protocol.handle_frame(frame)
                if response is not None:
                    datagram_socket.sendto(response, self.client_address)
        except (ConnectionError, OSError):
            return


class _ModbusTCPHandler(socketserver.BaseRequestHandler):
    server: _ModbusTCPServer

    def handle(self) -> None:
        buffer = bytearray()
        try:
            while chunk := self.request.recv(4096):
                buffer.extend(chunk)
                while True:
                    if len(buffer) < 6:
                        break
                    protocol_id = int.from_bytes(buffer[2:4], "big")
                    declared_length = int.from_bytes(buffer[4:6], "big")
                    if (
                        protocol_id != 0
                        or declared_length < 2
                        or declared_length > _MODBUS_MAX_MBAP_LENGTH
                    ):
                        return
                    frame_length = 6 + declared_length
                    if len(buffer) < frame_length:
                        break
                    frame = bytes(buffer[:frame_length])
                    del buffer[:frame_length]
                    response = self.server.protocol.handle_frame(frame)
                    if response is not None:
                        self.request.sendall(response)
        except (ConnectionError, OSError):
            return


class RelaySimulator:
    """Run legacy TCP/UDP and Modbus TCP endpoints backed by one relay state.

    Ports may be set to ``0`` to ask the operating system for an ephemeral
    port, or to ``None`` to disable that endpoint.  The context manager starts
    and reliably stops both listener threads.
    """

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        legacy_port: int | None = 50000,
        legacy_udp_port: int | None = 50000,
        modbus_port: int | None = 1502,
        legacy_address: int = 1,
        unit_id: int | None = 1,
        channel_count: int = 4,
        wire_coil_count: int = 8,
        coil_base: int = 0,
        initial_mask: int = 0,
    ) -> None:
        if not isinstance(host, str):
            raise TypeError("host must be a string")
        if not host.strip():
            raise ValueError("host cannot be empty")
        _validate_optional_port("legacy_port", legacy_port)
        _validate_optional_port("legacy_udp_port", legacy_udp_port)
        _validate_optional_port("modbus_port", modbus_port)
        if legacy_port is None and legacy_udp_port is None and modbus_port is None:
            raise ValueError("at least one network endpoint must be enabled")

        self.host = host
        self.requested_legacy_port = legacy_port
        self.requested_legacy_udp_port = legacy_udp_port
        self.requested_modbus_port = modbus_port
        self.bank = RelayBank(
            channel_count=channel_count,
            wire_coil_count=wire_coil_count,
            coil_base=coil_base,
            initial_mask=initial_mask,
        )
        self.legacy_protocol = LegacyProtocolSimulator(
            self.bank, address=legacy_address
        )
        self.modbus_protocol = ModbusProtocolSimulator(self.bank, unit_id=unit_id)
        self._lifecycle_lock = threading.RLock()
        self._legacy_server: _LegacyTCPServer | None = None
        self._legacy_udp_server: _LegacyUDPServer | None = None
        self._modbus_server: _ModbusTCPServer | None = None
        self._server_threads: list[
            tuple[socketserver.BaseServer, threading.Thread]
        ] = []

    @property
    def running(self) -> bool:
        with self._lifecycle_lock:
            return bool(self._server_threads)

    @property
    def state(self) -> RelayState:
        return self.bank.state

    @property
    def coils(self) -> tuple[bool, ...]:
        return self.bank.coils

    @property
    def legacy_endpoint(self) -> tuple[str, int]:
        with self._lifecycle_lock:
            if self._legacy_server is None:
                raise RuntimeError("legacy TCP endpoint is not running")
            host, port = self._legacy_server.server_address[:2]
            return str(host), int(port)

    @property
    def modbus_endpoint(self) -> tuple[str, int]:
        with self._lifecycle_lock:
            if self._modbus_server is None:
                raise RuntimeError("Modbus TCP endpoint is not running")
            host, port = self._modbus_server.server_address[:2]
            return str(host), int(port)

    @property
    def legacy_udp_endpoint(self) -> tuple[str, int]:
        with self._lifecycle_lock:
            if self._legacy_udp_server is None:
                raise RuntimeError("legacy UDP endpoint is not running")
            host, port = self._legacy_udp_server.server_address[:2]
            return str(host), int(port)

    @property
    def legacy_port(self) -> int:
        return self.legacy_endpoint[1]

    @property
    def legacy_udp_port(self) -> int:
        return self.legacy_udp_endpoint[1]

    @property
    def modbus_port(self) -> int:
        return self.modbus_endpoint[1]

    def start(self) -> "RelaySimulator":
        with self._lifecycle_lock:
            if self._server_threads:
                return self
            created: list[socketserver.BaseServer] = []
            try:
                if self.requested_legacy_port is not None:
                    legacy_server = _LegacyTCPServer(
                        (self.host, self.requested_legacy_port), _LegacyTCPHandler
                    )
                    legacy_server.protocol = self.legacy_protocol
                    self._legacy_server = legacy_server
                    created.append(legacy_server)
                if self.requested_legacy_udp_port is not None:
                    legacy_udp_server = _LegacyUDPServer(
                        (self.host, self.requested_legacy_udp_port),
                        _LegacyUDPHandler,
                    )
                    legacy_udp_server.protocol = self.legacy_protocol
                    self._legacy_udp_server = legacy_udp_server
                    created.append(legacy_udp_server)
                if self.requested_modbus_port is not None:
                    modbus_server = _ModbusTCPServer(
                        (self.host, self.requested_modbus_port), _ModbusTCPHandler
                    )
                    modbus_server.protocol = self.modbus_protocol
                    self._modbus_server = modbus_server
                    created.append(modbus_server)
            except BaseException:
                for server in created:
                    server.server_close()
                self._legacy_server = None
                self._legacy_udp_server = None
                self._modbus_server = None
                raise

            try:
                for server, name in (
                    (self._legacy_server, "corx-legacy-simulator"),
                    (self._legacy_udp_server, "corx-legacy-udp-simulator"),
                    (self._modbus_server, "corx-modbus-simulator"),
                ):
                    if server is None:
                        continue
                    thread = threading.Thread(
                        target=server.serve_forever,
                        kwargs={"poll_interval": 0.05},
                        name=name,
                        daemon=True,
                    )
                    thread.start()
                    self._server_threads.append((server, thread))
            except BaseException:
                self._stop_locked()
                raise
        return self

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._stop_locked()

    close = stop

    def _stop_locked(self) -> None:
        servers = tuple(
            server
            for server in (
                self._legacy_server,
                self._legacy_udp_server,
                self._modbus_server,
            )
            if server is not None
        )
        server_threads = tuple(self._server_threads)
        self._legacy_server = None
        self._legacy_udp_server = None
        self._modbus_server = None
        self._server_threads.clear()
        # shutdown() blocks forever if serve_forever() was never started, so
        # only call it for listeners paired with a successfully started thread.
        for server, _thread in server_threads:
            server.shutdown()
        for server in servers:
            server.server_close()
        for _server, thread in server_threads:
            thread.join(timeout=2)

    def __enter__(self) -> "RelaySimulator":
        return self.start()

    def __exit__(self, *_exc_info: object) -> None:
        self.stop()


def _extract_legacy_frames(buffer: bytearray) -> list[bytes]:
    frames: list[bytes] = []
    while True:
        header_at = buffer.find(_LEGACY_HEADER)
        if header_at < 0:
            # A final CC may be the first half of a header split across recv().
            buffer[:] = b"\xCC" if buffer[-1:] == b"\xCC" else b""
            break
        if header_at:
            del buffer[:header_at]
        if len(buffer) < 3:
            break
        frame_length = _LEGACY_FRAME_LENGTHS.get(buffer[2])
        if frame_length is None:
            # Move one byte forward so a later valid CC DD pair can be found.
            del buffer[0]
            continue
        if len(buffer) < frame_length:
            break
        frames.append(bytes(buffer[:frame_length]))
        del buffer[:frame_length]
    return frames


def _with_mbap(transaction_id: bytes, unit_id: int, pdu: bytes) -> bytes:
    length = len(pdu) + 1
    return (
        transaction_id
        + b"\x00\x00"
        + length.to_bytes(2, "big")
        + bytes((unit_id,))
        + pdu
    )


def _modbus_exception(function: int, code: int) -> bytes:
    return bytes((function | 0x80, code))


def _validate_mask(name: str, value: int, allowed_mask: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if not 0 <= value <= allowed_mask:
        raise ValueError(f"{name} must be between 0 and 0x{allowed_mask:X}")


def _validate_positive_int(name: str, value: int, *, maximum: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")


def _validate_uint16(name: str, value: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if not 0 <= value <= 0xFFFF:
        raise ValueError(f"{name} must be between 0 and 65535")


def _validate_optional_port(name: str, port: int | None) -> None:
    if port is None:
        return
    if not isinstance(port, int) or isinstance(port, bool):
        raise TypeError(f"{name} must be an integer or None")
    if not 0 <= port <= 65535:
        raise ValueError(f"{name} must be between 0 and 65535")


def _as_bytes(data: bytes | bytearray | memoryview) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("frame must be bytes-like")
    return bytes(data)


def _auto_int(value: str) -> int:
    try:
        return int(value, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a decimal or 0x-prefixed integer") from exc


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Local CORX CX-5104E-L legacy TCP/UDP and Modbus TCP simulator"
    )
    parser.add_argument("--host", default="127.0.0.1", help="listen address")
    parser.add_argument("--legacy-port", type=int, default=50000)
    parser.add_argument("--legacy-udp-port", type=int, default=50000)
    parser.add_argument("--modbus-port", type=int, default=1502)
    parser.add_argument("--no-legacy", action="store_true", help="disable legacy TCP")
    parser.add_argument(
        "--no-legacy-udp", action="store_true", help="disable legacy UDP"
    )
    parser.add_argument("--no-modbus", action="store_true", help="disable Modbus TCP")
    parser.add_argument("--legacy-address", type=int, default=1)
    parser.add_argument("--unit-id", type=int, default=1)
    parser.add_argument("--coil-base", type=int, default=0)
    parser.add_argument(
        "--initial-mask",
        type=_auto_int,
        default=0,
        help="initial four-relay mask, for example 0x5",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    try:
        simulator = RelaySimulator(
            host=args.host,
            legacy_port=None if args.no_legacy else args.legacy_port,
            legacy_udp_port=(
                None if args.no_legacy_udp else args.legacy_udp_port
            ),
            modbus_port=None if args.no_modbus else args.modbus_port,
            legacy_address=args.legacy_address,
            unit_id=args.unit_id,
            coil_base=args.coil_base,
            initial_mask=args.initial_mask,
        )
    except (TypeError, ValueError) as exc:
        parser.error(str(exc))

    try:
        with simulator:
            print("CORX relay simulator is running")
            if not args.no_legacy:
                print(f"  Legacy TCP : {simulator.legacy_endpoint[0]}:{simulator.legacy_port}")
            if not args.no_legacy_udp:
                print(
                    "  Legacy UDP : "
                    f"{simulator.legacy_udp_endpoint[0]}:{simulator.legacy_udp_port}"
                )
            if not args.no_modbus:
                print(f"  Modbus TCP : {simulator.modbus_endpoint[0]}:{simulator.modbus_port}")
            print("  Visible relays:", simulator.state.channels)
            print("Press Ctrl+C to stop.")
            stopped = threading.Event()
            while not stopped.wait(3600):
                pass
    except KeyboardInterrupt:
        print("\nSimulator stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
