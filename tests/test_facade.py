from __future__ import annotations

import unittest

from corx_relay_tool.protocol import parse_hex
from corx_relay_tool.services.protocol_facade import ProtocolFacade, ProtocolError


class ProtocolFacadeRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facade = ProtocolFacade(channel_count=4, modbus_wire_coils=8)

    def build(self, mode: str, operation: str, **overrides):
        values = {
            "mode": mode,
            "operation": operation,
            "channel": None,
            "state": None,
            "unit_id": 1,
            "coil_base": 0,
            "transaction_id": 0,
            "raw_payload": None,
            "expect_response": True,
        }
        values.update(overrides)
        return self.facade.build_request(**values)

    def test_legacy_single_and_four_channel_all_frames(self) -> None:
        request = self.build("legacy_tcp", "set", channel=1, state=True)
        self.assertEqual(request["payload"], parse_hex("CC DD A1 01 00 01 00 01 A4 48"))
        request = self.build("legacy_udp", "set_all", state=False)
        self.assertEqual(request["payload"], parse_hex("CC DD A1 01 00 00 00 0F B1 62"))

    def test_modbus_vectors_match_vendor_utility(self) -> None:
        request = self.build("modbus_tcp", "query")
        self.assertEqual(
            request["payload"], parse_hex("00 00 00 00 00 06 01 01 00 00 00 08")
        )
        request = self.build("modbus_tcp", "set", channel=4, state=True)
        self.assertEqual(
            request["payload"], parse_hex("00 00 00 00 00 06 01 05 00 03 FF 00")
        )
        request = self.build("modbus_tcp", "set_all", state=True)
        self.assertEqual(
            request["payload"], parse_hex("00 00 00 00 00 08 01 0F 00 00 00 08 01 FF")
        )

    def test_raw_mode_rejects_semantic_control(self) -> None:
        with self.assertRaises(ProtocolError):
            self.build("raw_tcp", "set", channel=1, state=True)

    def test_user_payload_hex_and_utf8(self) -> None:
        self.assertEqual(self.facade.parse_user_payload("CC DD", "hex"), b"\xCC\xDD")
        self.assertEqual(self.facade.parse_user_payload("测试", "text"), "测试".encode())
        with self.assertRaises(ProtocolError):
            self.facade.parse_user_payload("C", "hex")


class ProtocolFacadeResponseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facade = ProtocolFacade(channel_count=4, modbus_wire_coils=8)

    def test_legacy_status_updates_four_channels(self) -> None:
        request = {"operation": "query"}
        response = parse_hex("AA BB B0 01 00 0D 0D CB 96")
        parsed = self.facade.parse_response(
            mode="legacy_tcp", request=request, response=response
        )
        self.assertEqual(parsed["states"], (True, False, True, True))
        self.assertEqual(parsed["verification"], "verified")
        self.assertEqual(parsed["notices"], [])

    def test_legacy_status_omitted_checksum_mode_is_explicit(self) -> None:
        request = {"operation": "query"}
        response = parse_hex("AA BB B0 01 00 05 0D 00 00")
        parsed = self.facade.parse_response(
            mode="legacy_tcp", request=request, response=response
        )
        self.assertEqual(parsed["states"], (True, False, True, False))
        self.assertEqual(parsed["verification"], "checksum_omitted")
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual(len(parsed["notices"]), 1)
        self.assertEqual(parsed["notice_codes"], ["legacy_b0_checksum_omitted"])
        self.assertIn("收到 00 00", parsed["notices"][0])
        self.assertIn("C3 86", parsed["notices"][0])

    def test_legacy_field_aa_tail_uses_first_byte_compatibility_mode(self) -> None:
        request = {"operation": "query", "legacy_address": 1}
        response = parse_hex("AA BB B0 01 00 0F 0D CD AA")
        parsed = self.facade.parse_response(
            mode="legacy_tcp", request=request, response=response
        )
        self.assertEqual(parsed["states"], (True, True, True, True))
        self.assertEqual(parsed["verification"], "checksum_first_byte")
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual(parsed["notice_codes"], ["legacy_b0_checksum_aa_tail"])
        self.assertIn("首校验字节 CD", parsed["notices"][0])
        self.assertIn("尾字节 AA", parsed["notices"][0])
        self.assertIn("CD 9A", parsed["notices"][0])

    def test_legacy_nonzero_bad_checksum_is_rejected(self) -> None:
        request = {"operation": "query"}
        with self.assertRaisesRegex(ProtocolError, "checksum mismatch"):
            self.facade.parse_response(
                mode="legacy_tcp",
                request=request,
                response=parse_hex("AA BB B0 01 00 05 0D C2 AA"),
            )

    def test_legacy_status_address_must_match_request(self) -> None:
        request = {"operation": "query", "legacy_address": 1}
        with self.assertRaisesRegex(ProtocolError, "address mismatch"):
            self.facade.parse_response(
                mode="legacy_tcp",
                request=request,
                response=parse_hex("AA BB B0 02 00 05 0D C4 88"),
            )

    def test_legacy_omitted_checksum_does_not_bypass_mask_validation(self) -> None:
        request = {"operation": "query"}
        with self.assertRaisesRegex(ProtocolError, "exceeds 4 channels"):
            self.facade.parse_response(
                mode="legacy_tcp",
                request=request,
                response=parse_hex("AA BB B0 01 00 10 0D 00 00"),
            )

    def test_modbus_read_coils_uses_first_four_visible_bits(self) -> None:
        request = {
            "operation": "query",
            "transaction_id": 7,
            "unit_id": 1,
        }
        response = parse_hex("00 07 00 00 00 04 01 01 01 8D")
        parsed = self.facade.parse_response(
            mode="modbus_tcp", request=request, response=response
        )
        self.assertEqual(parsed["states"], (True, False, True, True))

    def test_modbus_exception_is_human_readable(self) -> None:
        request = {
            "operation": "query",
            "transaction_id": 1,
            "unit_id": 1,
            "modbus_function": 0x01,
        }
        response = parse_hex("00 01 00 00 00 03 01 81 02")
        with self.assertRaisesRegex(ProtocolError, "非法数据地址"):
            self.facade.parse_response(
                mode="modbus_tcp", request=request, response=response
            )

    def test_modbus_response_function_must_match_operation(self) -> None:
        request = {
            "operation": "query",
            "transaction_id": 1,
            "unit_id": 1,
            "modbus_function": 0x01,
        }
        write_echo = parse_hex("00 01 00 00 00 06 01 05 00 00 FF 00")
        with self.assertRaisesRegex(ProtocolError, "不是 Modbus 01"):
            self.facade.parse_response(
                mode="modbus_tcp", request=request, response=write_echo
            )

    def test_modbus_write_echo_must_match_address_and_state(self) -> None:
        request = {
            "operation": "set",
            "transaction_id": 2,
            "unit_id": 1,
            "modbus_function": 0x05,
            "coil_base": 0,
            "channel": 2,
            "target_state": True,
        }
        wrong_echo = parse_hex("00 02 00 00 00 06 01 05 00 02 FF 00")
        with self.assertRaisesRegex(ProtocolError, "回显与请求不一致"):
            self.facade.parse_response(
                mode="modbus_tcp", request=request, response=wrong_echo
            )


if __name__ == "__main__":
    unittest.main()
