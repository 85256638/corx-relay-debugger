from __future__ import annotations

import unittest

from corx_relay_tool.protocol import (
    ascii_to_bytes,
    bytes_to_ascii,
    format_hex,
    parse_hex,
)


class FormattingTests(unittest.TestCase):
    def test_parse_common_hex_forms(self) -> None:
        expected = b"\xCC\xDD\xA1\x01"

        self.assertEqual(parse_hex("CC DD A1 01"), expected)
        self.assertEqual(parse_hex("0xCC,0xDD,0xA1,0x01"), expected)
        self.assertEqual(parse_hex(r"\xCC\xDD\xA1\x01"), expected)

    def test_invalid_or_odd_hex_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_hex("ABC")
        with self.assertRaises(ValueError):
            parse_hex("CC DD GG")

    def test_format_hex(self) -> None:
        self.assertEqual(format_hex(b"\x00\xA1\xFF"), "00 A1 FF")
        self.assertEqual(
            format_hex(b"\x00\xA1\xFF", separator=":", uppercase=False),
            "00:a1:ff",
        )
        with self.assertRaises(TypeError):
            format_hex(3)  # type: ignore[arg-type]

    def test_ascii_round_trip_and_strictness(self) -> None:
        self.assertEqual(ascii_to_bytes("OK!"), b"OK!")
        self.assertEqual(bytes_to_ascii(b"OK!"), "OK!")
        with self.assertRaises(UnicodeEncodeError):
            ascii_to_bytes("继电器")


if __name__ == "__main__":
    unittest.main()
