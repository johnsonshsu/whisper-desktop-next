# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""佈景主題。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle


@dataclass(frozen=True)
class Theme:
    label: str
    dark: bool
    window: str
    base: str  # 輸入欄位與列表的背景
    button: str
    text: str
    muted: str  # 提示文字與暫定字幕
    disabled: str
    border: str
    accent: str
    accent_text: str


THEMES: dict[str, Theme] = {
    "light": Theme(
        "白底黑字", False, window="#ffffff", base="#ffffff", button="#f2f2f2", text="#000000",
        muted="#5f5f5f", disabled="#8c8c8c", border="#b8b8b8",
        accent="#0067c0", accent_text="#ffffff",
    ),
    "dark": Theme(
        "黑底白字", True, window="#000000", base="#000000", button="#262626", text="#ffffff",
        muted="#a8a8a8", disabled="#7a7a7a", border="#5a5a5a",
        accent="#4cc2ff", accent_text="#000000",
    ),
    "soft-gray": Theme(
        "柔和深灰", True, window="#2b2d31", base="#232529", button="#3a3d43", text="#d6d8dc",
        muted="#a3a7af", disabled="#7d8189", border="#50545c",
        accent="#7fa8d6", accent_text="#1b1d20",
    ),
    "soft-blue": Theme(
        "柔和藍灰", True, window="#26303b", base="#1f2831", button="#34414f", text="#d2dae2",
        muted="#9dabb9", disabled="#778593", border="#4a5968",
        accent="#7dbac4", accent_text="#16202a",
    ),
    "soft-beige": Theme(
        "柔和米色", False, window="#f4eede", base="#faf6ea", button="#e8dfc9", text="#4a4238",
        muted="#736958", disabled="#9a907e", border="#c9bda2",
        accent="#8a6232", accent_text="#ffffff",
    ),
}
DEFAULT_THEME = "light"


class _Style(QProxyStyle):
    """Fusion 樣式，會完整依照調色盤繪製，各主題的外觀才會一致。

    Fusion 的框線由背景色變暗而來，在深色背景上看不見，因此替核取方塊與進度列補畫外框。
    """

    def __init__(self):
        super().__init__("Fusion")

    def _outline(self, option, painter) -> None:
        painter.save()
        painter.setPen(option.palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        painter.restore()

    def drawPrimitive(self, element, option, painter, widget=None) -> None:
        super().drawPrimitive(element, option, painter, widget)
        if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            self._outline(option, painter)

    def drawControl(self, element, option, painter, widget=None) -> None:
        super().drawControl(element, option, painter, widget)
        if element == QStyle.ControlElement.CE_ProgressBarGroove:
            self._outline(option, painter)


_style: _Style | None = None


def apply_theme(key: str | None) -> None:
    """套用到整個程式；無法辨識的名稱使用預設主題。"""
    theme = THEMES.get(key, THEMES[DEFAULT_THEME])
    app = QApplication.instance()
    global _style
    if _style is None:
        _style = _Style()
        app.setStyle(_style)
    app.styleHints().setColorScheme(  # 標題列也跟著變成深色或淺色
        Qt.ColorScheme.Dark if theme.dark else Qt.ColorScheme.Light
    )

    role, group = QPalette.ColorRole, QPalette.ColorGroup
    palette = QPalette(QColor(theme.button), QColor(theme.window))
    for color, roles in (
        (theme.window, (role.Window,)),
        (theme.base, (role.Base, role.AlternateBase)),
        (theme.button, (role.Button, role.ToolTipBase)),
        (theme.text, (role.WindowText, role.Text, role.ButtonText, role.ToolTipText)),
        (theme.muted, (role.PlaceholderText,)),
        (theme.accent, (role.Highlight, role.Accent, role.Link)),
        (theme.accent_text, (role.HighlightedText,)),
        (theme.border, (role.Mid,)),
    ):
        for item in roles:
            palette.setColor(item, QColor(color))
    for item in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
        palette.setColor(group.Disabled, item, QColor(theme.disabled))
    app.setPalette(palette)
    # 其餘元件的框線可以直接用樣式表指定
    app.setStyleSheet(
        "QPlainTextEdit, QTableWidget, QLineEdit, QTabWidget::pane, QToolTip"
        f" {{ border: 1px solid {theme.border}; }}"
        f"QLineEdit {{ padding: 3px; }}"
        f"QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {theme.accent}; }}"
        f"QTableWidget {{ gridline-color: {theme.border}; }}"
        f"QHeaderView::section {{ background: {theme.button}; color: {theme.text};"
        f" border: none; border-right: 1px solid {theme.border};"
        f" border-bottom: 1px solid {theme.border}; padding: 4px; }}"
    )
