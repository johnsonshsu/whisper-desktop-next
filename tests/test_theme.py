# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import pytest
from PySide6.QtGui import QColor

from desktop.capture_page import INDICATOR_COLORS
from desktop.theme import DEFAULT_THEME, THEMES


def contrast(a, b):
    """WCAG 對比值，1～21。"""
    def luminance(color):
        channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                    for c in QColor(color).getRgbF()[:3]]
        return sum(w * c for w, c in zip((0.2126, 0.7152, 0.0722), channels))

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_basic_themes_are_pure_black_and_white():
    light, dark = THEMES["light"], THEMES["dark"]
    assert (light.window, light.text) == ("#ffffff", "#000000")
    assert (dark.window, dark.text) == ("#000000", "#ffffff")
    assert DEFAULT_THEME in THEMES


@pytest.mark.parametrize("key", THEMES)
def test_text_is_readable(key):
    theme = THEMES[key]
    for background in (theme.window, theme.base):
        assert contrast(theme.text, background) >= 7
        assert contrast(theme.muted, background) >= 4.5
        for color in INDICATOR_COLORS:
            assert contrast(color, background) >= 3
    assert contrast(theme.text, theme.button) >= 4.5
    assert contrast(theme.accent_text, theme.accent) >= 4.5
    if key.startswith("soft"):  # 柔和主題的對比要低於純黑白
        assert contrast(theme.text, theme.window) <= 12
