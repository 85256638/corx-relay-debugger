from __future__ import annotations

from typing import Any

from ..domain import (
    LegacyAck,
    LegacyActiveUpload,
    LegacyRelayStatus,
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
)
from ..protocol import LegacyCodec, ModbusCodec
from ..protocol.errors import ProtocolError
from ..protocol.formatting import parse_hex


LEGACY_MODES = {"legacy_tcp", "legacy_udp"}
RAW_MODES = {"raw_tcp", "raw_udp"}

MODBUS_EXCEPTION_TEXT = {
    1: "非法功能码",
    2: "非法数据地址",
    3: "非法数据值",
    4: "设备执行失败",
    5: "设备已确认，仍在处理",
    6: "设备忙",
    10: "网关路径不可用",
    11: "网关目标设备无响应",
}


class DeviceRejectedError(ProtocolError):
    """The device replied with a valid protocol-level rejection."""


class ProtocolFacade:
    """Turns UI-level operations into frames and normalizes responses."""

    def __init__(self, channel_count: int = 4, modbus_wire_coils: int = 8) -> None:
        if not 1 <= channel_count <= 16:
            raise ValueError("channel_count must be between 1 and 16")
        if modbus_wire_coils < channel_count:
            raise ValueError("modbus_wire_coils cannot be less than channel_count")
        self.channel_count = channel_count
        # The vendor Windows utility reads/writes eight coil bits even for the
        # shared 2/4/8-channel family. The UI only exposes the first four.
        self.modbus_wire_coils = modbus_wire_coils

    def build_request(
        self,
        *,
        mode: str,
        operation: str,
        channel: int | None,
        state: bool | None,
        unit_id: int,
        coil_base: int,
        transaction_id: int,
        raw_payload: bytes | None,
        expect_response: bool,
    ) -> dict[str, Any]:
        if operation == "raw":
            if raw_payload is None or not raw_payload:
                raise ProtocolError("发送内容不能为空")
            return {
                "payload": bytes(raw_payload),
                "response_mode": "raw" if expect_response else "none",
                "transaction_id": -1,
            }

        if mode in LEGACY_MODES:
            legacy_address = 1
            if operation == "query":
                payload = LegacyCodec.build_query(address=legacy_address)
                response_mode = "legacy_status"
            elif operation == "set":
                if channel is None or state is None:
                    raise ProtocolError("单路控制缺少通道或目标状态")
                payload = LegacyCodec.build_set(
                    channel,
                    state,
                    channel_count=self.channel_count,
                    address=legacy_address,
                )
                response_mode = "legacy_ack"
            elif operation == "set_all":
                if state is None:
                    raise ProtocolError("全部控制缺少目标状态")
                payload = LegacyCodec.build_set(
                    None,
                    state,
                    channel_count=self.channel_count,
                    address=legacy_address,
                )
                response_mode = "legacy_ack"
            else:
                raise ProtocolError(f"科星协议不支持操作：{operation}")
            return {
                "payload": payload,
                "response_mode": response_mode,
                "transaction_id": -1,
                "legacy_address": legacy_address,
            }

        if mode == "modbus_tcp":
            if not 0 <= coil_base <= 0xFFFF:
                raise ProtocolError("线圈起址必须在 0–65535 范围内")
            if operation == "query":
                payload = ModbusCodec.build_read_coils(
                    transaction_id,
                    unit_id,
                    coil_base,
                    self.modbus_wire_coils,
                )
                function = 0x01
            elif operation == "set":
                if channel is None or state is None:
                    raise ProtocolError("单路控制缺少通道或目标状态")
                if not 1 <= channel <= self.channel_count:
                    raise ProtocolError(f"通道必须在 1–{self.channel_count} 范围内")
                address = coil_base + channel - 1
                payload = ModbusCodec.build_write_single(
                    transaction_id, unit_id, address, state
                )
                function = 0x05
            elif operation == "set_all":
                if state is None:
                    raise ProtocolError("全部控制缺少目标状态")
                payload = ModbusCodec.build_write_multiple(
                    transaction_id,
                    unit_id,
                    coil_base,
                    [state] * self.modbus_wire_coils,
                )
                function = 0x0F
            else:
                raise ProtocolError(f"Modbus TCP 不支持操作：{operation}")
            return {
                "payload": payload,
                "response_mode": "modbus",
                "transaction_id": transaction_id,
                "unit_id": unit_id,
                "modbus_function": function,
                "modbus_quantity": self.modbus_wire_coils,
                "coil_base": coil_base,
            }

        if mode in RAW_MODES:
            raise ProtocolError("原始模式仅支持“原始发送”页，不提供继电器语义控制")
        raise ProtocolError(f"未知协议模式：{mode}")

    def parse_response(
        self,
        *,
        mode: str,
        request: dict[str, Any],
        response: bytes,
    ) -> dict[str, Any]:
        if request["operation"] == "raw":
            return {"raw": response, "warnings": []}
        if mode in LEGACY_MODES:
            return self._parse_legacy(request, response)
        if mode == "modbus_tcp":
            return self._parse_modbus(request, response)
        raise ProtocolError("当前模式没有可解析的语义响应")

    def _parse_legacy(
        self, request: dict[str, Any], response: bytes
    ) -> dict[str, Any]:
        warnings: list[str] = []
        notices: list[str] = []
        parsed = LegacyCodec.parse_response(
            response,
            channel_count=self.channel_count,
            allow_omitted_status_checksum=True,
            allow_aa_tail_status_checksum=True,
            expected_address=int(request.get("legacy_address", 1)),
        )

        if isinstance(parsed, LegacyRelayStatus):
            verification = "verified"
            notice_code = ""
            if parsed.checksum_mode == "double":
                pass
            elif parsed.checksum_mode == "omitted":
                checksum_first = sum(parsed.raw[2:7]) & 0xFF
                expected = bytes((checksum_first, (checksum_first * 2) & 0xFF))
                notices.append(
                    "该固件未提供 B0 状态校验：收到 00 00，按当前帧计算应为 "
                    f"{expected.hex(' ').upper()}；状态按未校验模式显示。"
                )
                verification = "checksum_omitted"
                notice_code = "legacy_b0_checksum_omitted"
            elif parsed.checksum_mode == "first_byte_aa_tail":
                checksum_first = sum(parsed.raw[2:7]) & 0xFF
                expected = bytes((checksum_first, (checksum_first * 2) & 0xFF))
                notices.append(
                    "该固件使用 B0 兼容校验：首校验字节 "
                    f"{checksum_first:02X} 与响应内容一致，收到尾字节 AA；"
                    "按文档完整双校验应为 "
                    f"{expected.hex(' ').upper()}。状态已通过首校验字节验证。"
                )
                verification = "checksum_first_byte"
                notice_code = "legacy_b0_checksum_aa_tail"
            else:
                raise ProtocolError(
                    f"不支持的科星 B0 校验模式：{parsed.checksum_mode}"
                )
            return {
                "states": parsed.state.channels,
                "raw": parsed.raw,
                "warnings": warnings,
                "notices": notices,
                "notice_codes": [notice_code] if notice_code else [],
                "verification": verification,
            }
        if isinstance(parsed, LegacyActiveUpload):
            warnings.append("收到 C0 主动上传帧，已同步其中的继电器状态。")
            return {
                "states": parsed.relays.channels,
                "raw": parsed.raw,
                "warnings": warnings,
            }
        if isinstance(parsed, LegacyAck):
            if request["operation"] == "query":
                raise ProtocolError("查询命令仅收到 OK!，未收到继电器状态帧")
            return {"states": None, "raw": parsed.raw, "warnings": warnings}
        raise ProtocolError("不支持的科星协议响应")

    def _parse_modbus(
        self, request: dict[str, Any], response: bytes
    ) -> dict[str, Any]:
        quantity = self.modbus_wire_coils if request["operation"] == "query" else None
        parsed = ModbusCodec.parse_response(response, quantity=quantity)
        if parsed.transaction_id != request["transaction_id"]:
            raise ProtocolError(
                f"Modbus 事务号不匹配：期望 {request['transaction_id']}，"
                f"收到 {parsed.transaction_id}"
            )
        if parsed.unit_id != request["unit_id"]:
            raise ProtocolError(
                f"Modbus Unit ID 不匹配：期望 {request['unit_id']}，收到 {parsed.unit_id}"
            )
        if isinstance(parsed, ModbusExceptionResponse):
            expected_function = int(request["modbus_function"])
            if parsed.function_code != expected_function:
                raise ProtocolError(
                    f"Modbus 异常功能码不匹配：期望 0x{expected_function:02X}，"
                    f"收到 0x{parsed.function_code:02X}"
                )
            text = MODBUS_EXCEPTION_TEXT.get(parsed.exception_code, "未知异常")
            raise DeviceRejectedError(
                f"设备返回 Modbus 异常 0x{parsed.exception_code:02X}（{text}）"
            )
        operation = str(request["operation"])
        if operation == "query":
            if not isinstance(parsed, ModbusReadCoilsResponse):
                raise ProtocolError("查询请求收到的不是 Modbus 01 读线圈响应")
            return {
                "states": parsed.coils[: self.channel_count],
                "raw": parsed.raw,
                "warnings": [],
            }
        if operation == "set":
            if not isinstance(parsed, ModbusWriteSingleResponse):
                raise ProtocolError("单路控制收到的不是 Modbus 05 写线圈响应")
            expected_address = int(request["coil_base"]) + int(request["channel"]) - 1
            expected_state = bool(request["target_state"])
            if parsed.address != expected_address or parsed.state != expected_state:
                raise ProtocolError(
                    "Modbus 05 回显与请求不一致："
                    f"期望地址 {expected_address} / 状态 {expected_state}，"
                    f"收到地址 {parsed.address} / 状态 {parsed.state}"
                )
            return {"states": None, "raw": parsed.raw, "warnings": []}
        if operation == "set_all":
            if not isinstance(parsed, ModbusWriteMultipleResponse):
                raise ProtocolError("批量控制收到的不是 Modbus 0F 写多线圈响应")
            expected_address = int(request["coil_base"])
            expected_quantity = int(request["modbus_quantity"])
            if parsed.address != expected_address or parsed.quantity != expected_quantity:
                raise ProtocolError(
                    "Modbus 0F 回显与请求不一致："
                    f"期望地址 {expected_address} / 数量 {expected_quantity}，"
                    f"收到地址 {parsed.address} / 数量 {parsed.quantity}"
                )
            return {"states": None, "raw": parsed.raw, "warnings": []}
        raise ProtocolError(f"不支持的 Modbus TCP 操作：{operation}")

    @staticmethod
    def parse_user_payload(text: str, payload_format: str) -> bytes:
        if payload_format == "hex":
            try:
                payload = parse_hex(text)
            except (TypeError, ValueError) as exc:
                raise ProtocolError(f"HEX 输入无效：{exc}") from exc
        elif payload_format == "text":
            payload = text.encode("utf-8")
        else:
            raise ProtocolError(f"未知发送格式：{payload_format}")
        if not payload:
            raise ProtocolError("发送内容不能为空")
        if len(payload) > 65535:
            raise ProtocolError("单次发送不能超过 65535 字节")
        return payload
