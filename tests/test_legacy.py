from __future__ import annotations

import unittest

from corx_relay_tool.domain import (
    LegacyAck,
    LegacyActiveUpload,
    LegacyRelayStatus,
    RelayState,
)
from corx_relay_tool.protocol import (
    LEGACY_PROFILE_PROVISIONAL,
    ChecksumError,
    FrameFormatError,
    LegacyCodec,
    parse_hex,
)


class LegacyBuilderGoldenVectorTests(unittest.TestCase):
    """Golden frames visible in the Word manual and vendor Windows EXE."""

    def test_profile_is_explicitly_provisional(self) -> None:
        self.assertTrue(LEGACY_PROFILE_PROVISIONAL)
        self.assertTrue(LegacyCodec.PROFILE_PROVISIONAL)

    def test_channel_1_on_matches_word_and_exe_vector(self) -> None:
        expected = parse_hex("CC DD A1 01 00 01 00 01 A4 48")
        self.assertEqual(LegacyCodec.build_set(1, True), expected)

    def test_channel_1_off_matches_exe_vector(self) -> None:
        expected = parse_hex("CC DD A1 01 00 00 00 01 A3 46")
        self.assertEqual(LegacyCodec.build_set(1, False), expected)

    def test_channel_4_vectors_preserve_lsb_first_channel_order(self) -> None:
        self.assertEqual(
            LegacyCodec.build_set(4, True),
            parse_hex("CC DD A1 01 00 08 00 08 B2 64"),
        )
        self.assertEqual(
            LegacyCodec.build_set(4, False),
            parse_hex("CC DD A1 01 00 00 00 08 AA 54"),
        )

    def test_all_single_channel_vectors_recovered_from_exe(self) -> None:
        expected = {
            (1, True): "CC DD A1 01 00 01 00 01 A4 48",
            (1, False): "CC DD A1 01 00 00 00 01 A3 46",
            (2, True): "CC DD A1 01 00 02 00 02 A6 4C",
            (2, False): "CC DD A1 01 00 00 00 02 A4 48",
            (3, True): "CC DD A1 01 00 04 00 04 AA 54",
            (3, False): "CC DD A1 01 00 00 00 04 A6 4C",
            (4, True): "CC DD A1 01 00 08 00 08 B2 64",
            (4, False): "CC DD A1 01 00 00 00 08 AA 54",
        }
        for (channel, state), vector in expected.items():
            with self.subTest(channel=channel, state=state):
                self.assertEqual(
                    LegacyCodec.build_set(channel, state), parse_hex(vector)
                )

    def test_all_four_channels(self) -> None:
        self.assertEqual(
            LegacyCodec.build_set(None, True),
            parse_hex("CC DD A1 01 00 0F 00 0F C0 80"),
        )
        self.assertEqual(
            LegacyCodec.build_set(None, False),
            parse_hex("CC DD A1 01 00 00 00 0F B1 62"),
        )

    def test_independent_control_and_enable_masks(self) -> None:
        self.assertEqual(
            LegacyCodec.build_set_mask(0x0009, 0x000F),
            parse_hex("CC DD A1 01 00 09 00 0F BA 74"),
        )

    def test_b0_status_query_matches_word_and_exe_vector(self) -> None:
        expected = parse_hex("CC DD B0 01 00 00 0D BE 7C")
        self.assertEqual(LegacyCodec.build_query(), expected)

    def test_channel_validation(self) -> None:
        with self.assertRaises(ValueError):
            LegacyCodec.build_set(0, True)
        with self.assertRaises(ValueError):
            LegacyCodec.build_set(5, True)
        with self.assertRaises(ValueError):
            LegacyCodec.build_set_mask(0x10, 0x10)


class LegacyParserGoldenVectorTests(unittest.TestCase):
    def test_status_model_preserves_checksum_verified_constructor_api(self) -> None:
        state = RelayState(mask=0, channel_count=4)
        positional = LegacyRelayStatus(1, state, b"frame", False)
        keyword = LegacyRelayStatus(
            address=1,
            state=state,
            raw=b"frame",
            checksum_verified=False,
        )
        for response in (positional, keyword):
            self.assertFalse(response.checksum_verified)
            self.assertEqual(response.checksum_mode, "omitted")
            self.assertFalse(response.payload_checksum_verified)

    def test_status_model_rejects_invalid_or_inconsistent_checksum_mode(self) -> None:
        state = RelayState(mask=0, channel_count=4)
        with self.assertRaisesRegex(ValueError, "unsupported legacy checksum mode"):
            LegacyRelayStatus(1, state, b"frame", False, "unknown")
        with self.assertRaisesRegex(ValueError, "must be true exactly"):
            LegacyRelayStatus(1, state, b"frame", True, "first_byte_aa_tail")

    def test_ascii_ack(self) -> None:
        response = LegacyCodec.parse_response(b"OK!\r\n")

        self.assertIsInstance(response, LegacyAck)
        self.assertTrue(response.ok)
        self.assertEqual(response.raw, b"OK!\r\n")

    def test_b0_relay_status_response(self) -> None:
        # Derived directly from the documented AA BB/B0 layout and checksum.
        frame = parse_hex("AA BB B0 01 00 05 0D C3 86")

        response = LegacyCodec.parse_response(frame)

        self.assertIsInstance(response, LegacyRelayStatus)
        self.assertEqual(response.address, 1)
        self.assertEqual(response.mask, 0x05)
        self.assertEqual(response.state.channels, (True, False, True, False))
        self.assertTrue(response.checksum_verified)
        self.assertTrue(response.payload_checksum_verified)
        self.assertEqual(response.checksum_mode, "double")

    def test_b0_zero_checksum_requires_explicit_opt_in(self) -> None:
        frame = parse_hex("AA BB B0 01 00 05 0D 00 00")
        with self.assertRaises(ChecksumError):
            LegacyCodec.parse_response(frame)

        response = LegacyCodec.parse_response(
            frame,
            allow_omitted_status_checksum=True,
            expected_address=1,
        )
        self.assertIsInstance(response, LegacyRelayStatus)
        self.assertFalse(response.checksum_verified)
        self.assertFalse(response.payload_checksum_verified)
        self.assertEqual(response.checksum_mode, "omitted")
        self.assertEqual(response.state.channels, (True, False, True, False))

    def test_b0_field_aa_tail_requires_narrow_explicit_opt_in(self) -> None:
        captured = parse_hex("AA BB B0 01 00 0F 0D CD AA")
        with self.assertRaises(ChecksumError):
            LegacyCodec.parse_response(captured)

        for mask in range(0x10):
            checksum_first = (0xB0 + 0x01 + mask + 0x0D) & 0xFF
            frame = bytes(
                (0xAA, 0xBB, 0xB0, 0x01, 0x00, mask, 0x0D, checksum_first, 0xAA)
            )
            with self.subTest(mask=mask):
                response = LegacyCodec.parse_response(
                    frame,
                    allow_aa_tail_status_checksum=True,
                    expected_address=1,
                )
                self.assertEqual(response.mask, mask)
                self.assertEqual(response.checksum_mode, "first_byte_aa_tail")
                self.assertFalse(response.checksum_verified)
                self.assertTrue(response.payload_checksum_verified)

    def test_b0_aa_tail_mode_rejects_unobserved_or_invalid_variants(self) -> None:
        invalid_checksums = (
            "AA BB B0 01 00 0F 0D CC AA",
            "AA BB B0 01 00 0F 0D CD AB",
        )
        for frame in invalid_checksums:
            with self.subTest(frame=frame), self.assertRaises(ChecksumError):
                LegacyCodec.parse_response(
                    parse_hex(frame), allow_aa_tail_status_checksum=True
                )

        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 02 00 0F 0D CE AA"),
                allow_aa_tail_status_checksum=True,
                expected_address=1,
            )
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 01 00 10 0D CE AA"),
                allow_aa_tail_status_checksum=True,
                expected_address=1,
            )

    def test_b0_opt_in_still_rejects_corruption_address_and_mask(self) -> None:
        with self.assertRaises(ChecksumError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 01 00 05 0D C3 87"),
                allow_omitted_status_checksum=True,
            )
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 02 00 05 0D 00 00"),
                allow_omitted_status_checksum=True,
                expected_address=1,
            )
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 01 00 10 0D 00 00"),
                allow_omitted_status_checksum=True,
                expected_address=1,
            )

    def test_four_channel_active_upload(self) -> None:
        # EE FF C0 01 SL KL OH OL CS; CS is the sum of bytes 3..8.
        frame = parse_hex("EE FF C0 01 05 0A 01 08 D9")

        response = LegacyCodec.parse_response(frame)

        self.assertIsInstance(response, LegacyActiveUpload)
        self.assertEqual(response.address, 1)
        self.assertEqual(response.relay_mask, 0x05)
        self.assertEqual(response.input_mask, 0x0A)
        self.assertEqual(response.triggered_high.active_channels, (1,))
        self.assertEqual(response.triggered_low.active_channels, (4,))

    def test_nine_byte_active_upload_cannot_represent_16_channels(self) -> None:
        frame = parse_hex("EE FF C0 01 05 0A 01 08 D9")
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(frame, channel_count=16)

    def test_bad_checksum_is_rejected(self) -> None:
        with self.assertRaises(ChecksumError):
            LegacyCodec.parse_response(
                parse_hex("AA BB B0 01 00 05 0D C3 87")
            )
        with self.assertRaises(ChecksumError):
            LegacyCodec.parse_response(
                parse_hex("EE FF C0 01 05 0A 01 08 D8")
            )

    def test_unknown_or_truncated_frame_is_rejected(self) -> None:
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(b"NO!")
        with self.assertRaises(FrameFormatError):
            LegacyCodec.parse_response(parse_hex("AA BB B0 01"))


if __name__ == "__main__":
    unittest.main()
