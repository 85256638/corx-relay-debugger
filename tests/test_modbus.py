from __future__ import annotations

import unittest

from corx_relay_tool.domain import (
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
)
from corx_relay_tool.protocol import FrameFormatError, ModbusCodec, parse_hex


class ModbusBuilderGoldenVectorTests(unittest.TestCase):
    def test_read_four_coils(self) -> None:
        expected = parse_hex("00 01 00 00 00 06 01 01 00 00 00 04")
        self.assertEqual(
            ModbusCodec.build_read_coils(1, 1, address=0, quantity=4),
            expected,
        )

    def test_read_rejects_a_range_past_ffff(self) -> None:
        with self.assertRaises(ValueError):
            ModbusCodec.build_read_coils(1, 1, address=0xFFFF, quantity=2)

    def test_write_single_off_matches_vendor_exe_vector(self) -> None:
        # Recovered from the vendor EXE. Address 000B is preserved as evidence,
        # not asserted to be the CX-5104E's first relay address.
        expected = parse_hex("00 00 00 00 00 06 01 05 00 0B 00 00")
        self.assertEqual(
            ModbusCodec.build_write_single(0, 1, address=0x000B, state=False),
            expected,
        )

    def test_write_single_on_uses_ff00(self) -> None:
        expected = parse_hex("00 02 00 00 00 06 01 05 00 00 FF 00")
        self.assertEqual(
            ModbusCodec.build_write_single(2, 1, address=0, state=True),
            expected,
        )

    def test_write_multiple_packs_coils_lsb_first(self) -> None:
        expected = parse_hex("00 03 00 00 00 08 01 0F 00 00 00 04 01 0D")
        self.assertEqual(
            ModbusCodec.build_write_multiple(
                3, 1, address=0, states=[True, False, True, True]
            ),
            expected,
        )

    def test_write_multiple_rejects_empty_or_non_bool_values(self) -> None:
        with self.assertRaises(ValueError):
            ModbusCodec.build_write_multiple(1, 1, 0, [])
        with self.assertRaises(TypeError):
            ModbusCodec.build_write_multiple(1, 1, 0, [1, 0])


class ModbusParserGoldenVectorTests(unittest.TestCase):
    def test_parse_read_coils_and_trim_padding(self) -> None:
        frame = parse_hex("00 01 00 00 00 04 01 01 01 0D")

        response = ModbusCodec.parse_response(frame, quantity=4)

        self.assertIsInstance(response, ModbusReadCoilsResponse)
        self.assertEqual(response.transaction_id, 1)
        self.assertEqual(response.unit_id, 1)
        self.assertEqual(response.coils, (True, False, True, True))
        self.assertEqual(response.mask, 0x0D)

    def test_parse_write_single_echo(self) -> None:
        frame = parse_hex("00 00 00 00 00 06 01 05 00 0B 00 00")

        response = ModbusCodec.parse_response(frame)

        self.assertIsInstance(response, ModbusWriteSingleResponse)
        self.assertEqual(response.address, 0x000B)
        self.assertFalse(response.state)

    def test_parse_write_multiple_echo(self) -> None:
        frame = parse_hex("00 03 00 00 00 06 01 0F 00 00 00 04")

        response = ModbusCodec.parse_response(frame)

        self.assertIsInstance(response, ModbusWriteMultipleResponse)
        self.assertEqual(response.address, 0)
        self.assertEqual(response.quantity, 4)

    def test_parse_exception_response(self) -> None:
        frame = parse_hex("00 01 00 00 00 03 01 81 02")

        response = ModbusCodec.parse_response(frame)

        self.assertIsInstance(response, ModbusExceptionResponse)
        self.assertEqual(response.function_code, 0x01)
        self.assertEqual(response.exception_code, 0x02)

    def test_mbap_length_mismatch_is_rejected(self) -> None:
        frame = parse_hex("00 01 00 00 00 05 01 01 01 0D")
        with self.assertRaises(FrameFormatError):
            ModbusCodec.parse_response(frame)

    def test_read_byte_count_mismatch_is_rejected(self) -> None:
        frame = parse_hex("00 01 00 00 00 04 01 01 02 0D")
        with self.assertRaises(FrameFormatError):
            ModbusCodec.parse_response(frame)

    def test_read_byte_count_must_exactly_match_requested_quantity(self) -> None:
        frame = parse_hex("00 01 00 00 00 05 01 01 02 0D 00")
        with self.assertRaises(FrameFormatError):
            ModbusCodec.parse_response(frame, quantity=4)

    def test_read_unused_padding_bits_must_be_zero(self) -> None:
        frame = parse_hex("00 01 00 00 00 04 01 01 01 FD")
        with self.assertRaises(FrameFormatError):
            ModbusCodec.parse_response(frame, quantity=4)


if __name__ == "__main__":
    unittest.main()
