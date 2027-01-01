# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""介面共用的元件。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QMessageBox, QWidget

from core.engine import language_names
from core.models import ModelInfo


class Worker(QThread):
    """在背景執行一個函式；成功送出 succeeded，發生例外送出 failed。"""

    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, work: Callable[[], object], parent: QWidget):
        super().__init__(parent)
        self._work = work

    def run(self) -> None:
        try:
            result = self._work()
        except Exception as error:  # 執行緒邊界：交給介面顯示
            self.failed.emit(error)
        else:
            self.succeeded.emit(result)


class LanguageBox(QComboBox):
    """語言選單，第一項為自動偵測；常用語言排在前面。"""

    def __init__(self):
        super().__init__()
        self.addItem("自動偵測", None)
        names = language_names()
        common = [c for c in ("zh", "en", "ja", "ko", "yue") if c in names]
        for code in common + sorted(c for c in names if c not in common):
            self.addItem(f"{names[code]}（{code}）", code)
        self.setMaxVisibleItems(20)


class TranslateBox(QCheckBox):
    """翻譯成英文；模型不支援時停用。"""

    def __init__(self):
        super().__init__("翻譯成英文")

    def set_model(self, info: ModelInfo) -> None:
        self.setEnabled(info.supports_translate)
        if info.supports_translate:
            self.setText("翻譯成英文")
        else:
            self.setChecked(False)
            self.setText("翻譯成英文（需使用 large-v3）")


def check_translate(parent: QWidget, language: str | None, translate: bool) -> bool:
    """來源已是英文時不能翻譯，與原版的檢查相同。"""
    if translate and language == "en":
        QMessageBox.information(
            parent, "無法翻譯", "翻譯功能會把語音翻成英文，來源語言已是英文時不適用。"
        )
        return False
    return True


def confirm_overwrite(parent: QWidget, path) -> bool:
    answer = QMessageBox.question(
        parent, "確認覆寫", f"檔案已存在：\n{path}\n\n要覆寫這個檔案嗎？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes
