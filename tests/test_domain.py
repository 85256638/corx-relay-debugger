from __future__ import annotations

import unittest

from corx_relay_tool.domain import RelayState


class RelayStateTests(unittest.TestCase):
    def test_channel_order_is_one_based_and_lsb_first(self) -> None:
        state = RelayState(mask=0b1101, channel_count=4)

        self.assertEqual(state.channels, (True, False, True, True))
        self.assertEqual(state.active_channels, (1, 3, 4))
        self.assertTrue(state.is_on(1))
        self.assertFalse(state.is_on(2))

    def test_from_channels_round_trip(self) -> None:
        state = RelayState.from_channels([False, True, False, True])

        self.assertEqual(state.mask, 0b1010)
        self.assertEqual(state.channel_count, 4)

    def test_mask_outside_channel_count_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            RelayState(mask=0x10, channel_count=4)


if __name__ == "__main__":
    unittest.main()
