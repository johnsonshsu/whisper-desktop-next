# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""設定視窗：指定模型與成品資料夾、切換佈景主題。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from core import outputs
from core.models import MODELS, find_local
from core.settings import Settings, defaults

from .theme import DEFAULT_THEME, THEMES, apply_theme


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, settings: Settings):
        super().__init__(parent)
        self.setWindowTitle("設定")
        self.setMinimumWidth(640)
        self.result_settings = settings
        base = defaults()

        self.models_dir = QLineEdit(str(settings.models_dir))
        self.output_dir = QLineEdit(str(settings.output_dir))
        self.model_status = QLabel()
        self.model_status.setTextFormat(Qt.TextFormat.PlainText)
        output_note = QLabel(
            "依類型存放在 "
            + "、".join(f"{kind.folder}（{kind.label}）" for kind in outputs.Kind)
            + f"子資料夾。\n預設：{base.output_dir}"
        )
        output_note.setTextFormat(Qt.TextFormat.PlainText)
        move_note = QLabel("更改位置不會搬移或刪除既有的檔案。")

        grid = QGridLayout()
        for row, (label, edit, note) in enumerate((
            ("模型資料夾", self.models_dir, self.model_status),
            ("成品資料夾", self.output_dir, output_note),
        )):
            browse, show = QPushButton("瀏覽…"), QPushButton("開啟")
            browse.clicked.connect(lambda _=False, e=edit, t=label: self._browse(e, t))
            show.clicked.connect(lambda _=False, e=edit: self._open(e))
            grid.addWidget(QLabel(label), row * 2, 0)
            grid.addWidget(edit, row * 2, 1)
            grid.addWidget(browse, row * 2, 2)
            grid.addWidget(show, row * 2, 3)
            grid.addWidget(note, row * 2 + 1, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        self.theme = QComboBox()
        for key, theme in THEMES.items():
            self.theme.addItem(theme.label, key)
        self.theme.setCurrentIndex(
            max(0, self.theme.findData(settings.theme or DEFAULT_THEME))
        )
        grid.addWidget(QLabel("佈景主題"), 4, 0)
        grid.addWidget(self.theme, 4, 1, Qt.AlignmentFlag.AlignLeft)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("儲存")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(move_note)
        layout.addWidget(self.buttons)

        self.models_dir.editingFinished.connect(self._update_status)
        # 選擇後立即預覽，按「取消」會還原
        self.theme.currentIndexChanged.connect(lambda: apply_theme(self.theme.currentData()))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self._models_note = f"預設：{base.models_dir}"
        self._update_status()

    def _update_status(self) -> None:
        root = Path(self.models_dir.text().strip())
        lines = []
        for info in MODELS.values():
            found = find_local(info, root) if root.is_absolute() else None
            lines.append(f"{info.key}：{f'已存在（{found}）' if found else '尚未下載'}")
        self.model_status.setText("\n".join([*lines, self._models_note]))

    def _browse(self, edit: QLineEdit, title: str) -> None:
        path = QFileDialog.getExistingDirectory(self, f"選擇{title}", edit.text())
        if path:
            edit.setText(str(Path(path)))
            self._update_status()

    def _open(self, edit: QLineEdit) -> None:
        path = Path(edit.text().strip())
        if not path.is_absolute() or not path.is_dir():
            QMessageBox.information(self, "無法開啟", "這個資料夾還不存在。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def accept(self) -> None:
        models, output = (
            Path(edit.text().strip()) for edit in (self.models_dir, self.output_dir)
        )
        for label, path in (("模型資料夾", models), ("成品資料夾", output)):
            if not path.is_absolute() or not Path(path.anchor).is_dir():
                QMessageBox.warning(
                    self, "無法儲存設定", f"{label}必須是完整路徑，且磁碟機必須存在。"
                )
                return
        try:
            outputs.prepare(output)
        except OSError as error:
            QMessageBox.warning(self, "無法儲存設定", f"無法建立成品資料夾：\n{error}")
            return
        theme = self.theme.currentData()
        self.result_settings = Settings(
            models, output, None if theme == DEFAULT_THEME else theme
        )
        super().accept()

    def reject(self) -> None:
        apply_theme(self.result_settings.theme)
        super().reject()
