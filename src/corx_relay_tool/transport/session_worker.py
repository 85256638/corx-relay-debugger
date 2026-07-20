from __future__ import annotations

import socket
import time
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot


TCP_MODES = {"legacy_tcp", "modbus_tcp", "raw_tcp"}
UDP_MODES = {"legacy_udp", "raw_udp"}


class SessionWorker(QObject):
    """Owns the socket and performs blocking I/O outside the GUI thread."""

    connection_changed = Signal(bool, str)
    traffic = Signal(str, bytes, str)
    request_finished = Signal(object)
    request_failed = Signal(object)
    stats_changed = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self._socket: socket.socket | None = None
        self._mode = "legacy_tcp"
        self._host = ""
        self._port = 0
        self._default_timeout = 1.2
        self._rx_buffer = bytearray()
        self._tx_bytes = 0
        self._rx_bytes = 0

    def abort(self) -> None:
        """Interrupt a blocking socket call during disconnect or app shutdown.

        ``socket.shutdown`` is safe to invoke from the GUI thread and causes
        the worker's pending ``recv`` to return immediately. The worker remains
        the only code that creates or performs normal I/O on the socket.
        """

        sock = self._socket
        self._socket = None
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass
        self.connection_changed.emit(False, "已断开连接")

    @Slot(object)
    def open_session(self, config: dict[str, Any]) -> None:
        self._close_socket(notify=False)
        self._mode = str(config["mode"])
        self._host = str(config["host"])
        self._port = int(config["port"])
        self._default_timeout = max(0.1, int(config.get("timeout_ms", 1200)) / 1000)

        try:
            if self._mode in TCP_MODES:
                sock = socket.create_connection(
                    (self._host, self._port), timeout=self._default_timeout
                )
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            elif self._mode in UDP_MODES:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(self._default_timeout)
                # A connected UDP socket only accepts datagrams from this peer.
                sock.connect((self._host, self._port))
            else:
                raise ValueError(f"不支持的协议模式: {self._mode}")
        except (OSError, ValueError) as exc:
            self.connection_changed.emit(False, self._friendly_error(exc))
            return

        self._socket = sock
        self._rx_buffer.clear()
        self._tx_bytes = 0
        self._rx_bytes = 0
        self.stats_changed.emit(0, 0)
        self.connection_changed.emit(True, f"已连接 {self._host}:{self._port}")

    @Slot()
    def close_session(self) -> None:
        self._close_socket(notify=True)

    @Slot(object)
    def execute(self, request: dict[str, Any]) -> None:
        if self._socket is None:
            self.request_failed.emit({**request, "error": "当前未连接设备"})
            return

        payload = bytes(request["payload"])
        response_mode = str(request.get("response_mode", "raw"))
        timeout = max(0.05, int(request.get("timeout_ms", 1200)) / 1000)
        retries = max(0, int(request.get("retries", 0)))
        last_error: Exception | None = None

        for attempt in range(retries + 1):
            try:
                if self._mode in UDP_MODES:
                    self._drain_udp()
                self._require_socket().settimeout(timeout)
                self._send(payload)
                self.traffic.emit("TX", payload, str(request.get("label", "发送")))

                if response_mode == "none":
                    response = b""
                else:
                    response = self._receive(response_mode, timeout, request)
                    self.traffic.emit("RX", response, str(request.get("label", "接收")))

                self.request_finished.emit(
                    {**request, "response": response, "attempt": attempt + 1}
                )
                return
            except (OSError, TimeoutError, ValueError) as exc:
                last_error = exc
                if attempt < retries:
                    continue

        error_text = self._friendly_error(last_error or RuntimeError("未知网络错误"))
        self._rx_buffer.clear()
        self.request_failed.emit({**request, "error": error_text})
        if isinstance(last_error, (ConnectionError, BrokenPipeError, ConnectionResetError)):
            self._close_socket(notify=True, reason=error_text)

    def _send(self, payload: bytes) -> None:
        sock = self._require_socket()
        if self._mode in TCP_MODES:
            sock.sendall(payload)
        else:
            sent = sock.send(payload)
            if sent != len(payload):
                raise OSError(f"UDP 仅发送 {sent}/{len(payload)} 字节")
        self._tx_bytes += len(payload)
        self.stats_changed.emit(self._tx_bytes, self._rx_bytes)

    def _drain_udp(self) -> None:
        """Discard delayed datagrams before starting a new UDP request."""

        self._rx_buffer.clear()
        sock = self._require_socket()
        sock.setblocking(False)
        try:
            while True:
                try:
                    stale = sock.recv(65535)
                except (BlockingIOError, socket.timeout):
                    break
                if not stale:
                    break
                self._rx_bytes += len(stale)
                self.stats_changed.emit(self._tx_bytes, self._rx_bytes)
                self.traffic.emit("RX", stale, "丢弃过期 UDP 数据")
        finally:
            sock.settimeout(self._default_timeout)

    def _receive(
        self, response_mode: str, timeout: float, request: dict[str, Any]
    ) -> bytes:
        if response_mode == "modbus":
            return self._receive_modbus(timeout, int(request.get("transaction_id", -1)))
        if response_mode in {"legacy_ack", "legacy_status"}:
            return self._receive_legacy(response_mode, timeout)
        return self._receive_raw(timeout)

    def _recv_chunk(self, size: int = 4096) -> bytes:
        chunk = self._require_socket().recv(size)
        if not chunk:
            raise ConnectionResetError("远端已关闭连接")
        self._rx_bytes += len(chunk)
        self.stats_changed.emit(self._tx_bytes, self._rx_bytes)
        return chunk

    def _receive_modbus(self, timeout: float, expected_tid: int) -> bytes:
        deadline = time.monotonic() + timeout
        header = self._read_exact(7, deadline)
        transaction_id = int.from_bytes(header[0:2], "big")
        protocol_id = int.from_bytes(header[2:4], "big")
        length = int.from_bytes(header[4:6], "big")
        if protocol_id != 0 or length < 2 or length > 260:
            raise ValueError("收到无效的 Modbus TCP MBAP 头")
        if expected_tid >= 0 and transaction_id != expected_tid:
            raise ValueError(
                f"Modbus 事务号不匹配: 期望 {expected_tid}, 收到 {transaction_id}"
            )
        body = self._read_exact(length - 1, deadline)
        return header + body

    def _receive_legacy(self, mode: str, timeout: float) -> bytes:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if mode == "legacy_ack":
                index = self._rx_buffer.find(b"OK!")
                if index >= 0:
                    end = index + 3
                    result = bytes(self._rx_buffer[:end])
                    del self._rx_buffer[:end]
                    return result

            frame = self._extract_legacy_frame()
            if frame is not None:
                return frame

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._require_socket().settimeout(remaining)
            self._rx_buffer.extend(self._recv_chunk())
        raise TimeoutError("等待科星协议响应超时")

    def _extract_legacy_frame(self) -> bytes | None:
        candidates = [
            index
            for index in (self._rx_buffer.find(b"\xAA\xBB"), self._rx_buffer.find(b"\xEE\xFF"))
            if index >= 0
        ]
        if not candidates:
            if len(self._rx_buffer) > 4096:
                self._rx_buffer.clear()
            return None
        start = min(candidates)
        if start:
            del self._rx_buffer[:start]
        if len(self._rx_buffer) < 3:
            return None

        function = self._rx_buffer[2]
        frame_length = 12 if function == 0xCE else 9
        if len(self._rx_buffer) < frame_length:
            return None
        result = bytes(self._rx_buffer[:frame_length])
        del self._rx_buffer[:frame_length]
        return result

    def _receive_raw(self, timeout: float) -> bytes:
        sock = self._require_socket()
        deadline = time.monotonic() + timeout
        chunks: list[bytes] = []
        first = True
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            sock.settimeout(remaining if first else min(0.15, remaining))
            try:
                chunks.append(self._recv_chunk())
                first = False
                if self._mode in UDP_MODES:
                    break
            except socket.timeout:
                if chunks:
                    break
                raise TimeoutError("等待响应超时") from None
        return b"".join(chunks)

    def _read_exact(self, count: int, deadline: float) -> bytes:
        data = bytearray()
        while len(data) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("等待完整响应帧超时")
            sock = self._require_socket()
            sock.settimeout(remaining)
            data.extend(self._recv_chunk(count - len(data)))
        return bytes(data)

    def _require_socket(self) -> socket.socket:
        sock = self._socket
        if sock is None:
            raise ConnectionAbortedError("连接已被取消")
        return sock

    def _close_socket(
        self, notify: bool, reason: str = "已断开连接"
    ) -> None:
        sock, self._socket = self._socket, None
        self._rx_buffer.clear()
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if notify and sock is not None:
            self.connection_changed.emit(False, reason)

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        if isinstance(exc, socket.timeout):
            return "网络操作超时"
        if isinstance(exc, ConnectionRefusedError):
            return "连接被拒绝，请检查 IP、端口和设备模式"
        if isinstance(exc, socket.gaierror):
            return f"无法解析主机名: {exc}"
        return str(exc) or exc.__class__.__name__
