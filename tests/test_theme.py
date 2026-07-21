from __future__ import annotations

import unittest

from corx_relay_tool.ui.theme import (
    DARK_THEME,
    LIGHT_THEME,
    normalize_theme,
    palette_for,
    stylesheet_for,
)


def _relative_luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    first_luminance = _relative_luminance(first)
    second_luminance = _relative_luminance(second)
    lighter = max(first_luminance, second_luminance)
    darker = min(first_luminance, second_luminance)
    return (lighter + 0.05) / (darker + 0.05)


class ThemeTests(unittest.TestCase):
    def test_unknown_theme_falls_back_to_light(self) -> None:
        self.assertEqual(normalize_theme("dark"), DARK_THEME)
        self.assertEqual(normalize_theme("LIGHT"), LIGHT_THEME)
        self.assertEqual(normalize_theme("sepia"), LIGHT_THEME)
        self.assertEqual(normalize_theme(True), LIGHT_THEME)

    def test_palettes_have_the_same_tokens_and_complete_stylesheets(self) -> None:
        light = palette_for(LIGHT_THEME)
        dark = palette_for(DARK_THEME)
        self.assertEqual(set(light), set(dark))
        for theme in (LIGHT_THEME, DARK_THEME):
            stylesheet = stylesheet_for(theme)
            self.assertNotIn("{p[", stylesheet)
            self.assertIn("QLabel#connectionBadge", stylesheet)
            self.assertIn('commState="ok"', stylesheet)
            self.assertIn('commState="partial"', stylesheet)

    def test_essential_text_and_action_contrast_is_at_least_4_5(self) -> None:
        for theme in (LIGHT_THEME, DARK_THEME):
            palette = palette_for(theme)
            pairs = {
                "body": (palette["text"], palette["canvas"]),
                "muted": (palette["muted"], palette["canvas"]),
                "success": (palette["success"], palette["success_bg"]),
                "info": (palette["info"], palette["info_bg"]),
                "warning": (palette["warning"], palette["safety_bg"]),
                "danger": (palette["danger"], palette["error_bg"]),
                "primary button": ("#ffffff", palette["accent"]),
                "safe button": ("#ffffff", palette["success_button"]),
                "danger button": ("#ffffff", palette["danger_button"]),
            }
            for name, colors in pairs.items():
                with self.subTest(theme=theme, pair=name):
                    self.assertGreaterEqual(_contrast(*colors), 4.5)


if __name__ == "__main__":
    unittest.main()
