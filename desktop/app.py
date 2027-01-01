# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""桌面程式進入點：python -m desktop"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QTabWidget, QVBoxLayout, QWidget,
)

from core import VERSION, outputs
from core import settings as store
from core.engine import Engine
from core.models import MODELS, DownloadCancelled, ModelInfo, download, find_local

from .capture_page import CapturePage
from .file_page import FilePage
from .outputs_page import OutputsPage
from .settings_dialog import SettingsDialog
from .theme import apply_theme
from .widgets import Worker


class MainWindow(QWidget):
    _download_progress = Signal(float)

    def __init__(self, settings_file: Path | None = None):
        super().__init__()
        self.setWindowTitle(f"Whisper 語音辨識 v{VERSION}")
        self.resize(900, 660)
        self._worker: Worker | None = None
        self._cancel = threading.Event()

        self.model = QComboBox()
        for info in MODELS.values():
            self.model.addItem(info.label, info)
        self.load_button = QPushButton("載入模型")
        self.status = QLabel("請先載入模型")
        self.settings_button = QPushButton("設定")
        self.progress = QProgressBar()
        self.progress.hide()
        self.file_page = FilePage()
        self.capture_page = CapturePage()
        self.outputs_page = OutputsPage()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.capture_page, "麥克風擷取")
        self.tabs.addTab(self.file_page, "檔案轉錄")
        self.tabs.addTab(self.outputs_page, "成品")

        top = QHBoxLayout()
        top.addWidget(QLabel("模型"))
        top.addWidget(self.model)
        top.addWidget(self.load_button)
        top.addWidget(self.status, 1)
        top.addWidget(self.settings_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.progress)
        layout.addWidget(self.tabs, 1)

        self.load_button.clicked.connect(self._load_or_cancel)
        self._download_progress.connect(self._show_download)
        for page in (self.file_page, self.capture_page):
            page.busy_changed.connect(self._on_busy)
        self.settings_button.clicked.connect(self._edit_settings)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self._settings_file = settings_file or store.settings_file()
        try:
            self._settings = store.load(self._settings_file)
        except (OSError, ValueError) as error:
            self._settings = store.defaults()
            QMessageBox.warning(
                self, "無法讀取設定",
                f"改用預設的資料夾。\n{self._settings_file}\n\n{error}",
            )
        try:
            outputs.prepare(self._settings.output_dir)
        except OSError as error:
            QMessageBox.warning(
                self, "無法建立成品資料夾", f"請到「設定」指定其他位置。\n\n{error}"
            )
        self.winId()  # 先建立系統視窗再套用主題，標題列的深淺色才會正確
        self._apply_settings()

    def _apply_settings(self) -> None:
        apply_theme(self._settings.theme)
        for page in (self.file_page, self.capture_page, self.outputs_page):
            page.set_output_dir(self._settings.output_dir)

    def _edit_settings(self) -> None:
        dialog = SettingsDialog(self, self._settings)
        if not dialog.exec():
            return
        try:
            store.save(self._settings_file, dialog.result_settings)
        except OSError as error:
            apply_theme(self._settings.theme)
            QMessageBox.critical(self, "無法儲存設定", str(error))
            return
        self._settings = dialog.result_settings
        self._apply_settings()

    def _on_tab_changed(self) -> None:
        if self.tabs.currentWidget() is self.outputs_page:
            self.outputs_page.refresh()
        else:
            self.outputs_page.stop_playing()

    def _load_or_cancel(self) -> None:
        if self._worker is not None:
            self._cancel.set()
            self.load_button.setEnabled(False)
            return
        info: ModelInfo = self.model.currentData()
        models_dir = self._settings.models_dir
        needs_download = find_local(info, models_dir) is None
        if needs_download:
            answer = QMessageBox.question(
                self, "下載模型",
                f"找不到模型 {info.key}。\n\n"
                f"來源：Hugging Face（{info.repo_id}）\n"
                f"大小：{info.download_bytes / 1e9:.2f} GB\n"
                f"位置：{models_dir / info.key}\n\n要現在下載嗎？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        # 先放掉目前的模型，避免兩個模型同時佔用顯示卡記憶體
        self.file_page.set_engine(None, None)
        self.capture_page.set_engine(None, None)
        self._cancel.clear()

        def work() -> tuple[Engine, ModelInfo]:
            path = download(
                info,
                models_dir,
                on_progress=lambda done, total: self._download_progress.emit(done / total),
                should_cancel=self._cancel.is_set,
            )
            return Engine(path), info

        self.model.setEnabled(False)
        self.settings_button.setEnabled(False)
        self.load_button.setText("取消下載" if needs_download else "載入中…")
        self.load_button.setEnabled(needs_download)
        self.status.setText("正在下載模型…" if needs_download else "正在載入模型…")
        self.progress.setRange(0, 1000 if needs_download else 0)
        self.progress.show()
        self._worker = Worker(work, self)
        self._worker.succeeded.connect(self._on_loaded)
        self._worker.failed.connect(self._on_load_failed)
        self._worker.start()

    def _show_download(self, value: float) -> None:
        if value < 1:
            self.progress.setValue(round(value * 1000))
        else:  # 下載完成，接著載入模型，此時無法取消
            self.progress.setRange(0, 0)
            self.status.setText("正在載入模型…")
            self.load_button.setEnabled(False)

    def _end_loading(self) -> None:
        self._worker.wait()
        self._worker = None
        self.progress.hide()
        self.model.setEnabled(True)
        self.settings_button.setEnabled(True)
        self.load_button.setEnabled(True)
        self.load_button.setText("載入模型")

    def _on_loaded(self, result: tuple[Engine, ModelInfo]) -> None:
        self._end_loading()
        engine, info = result
        self.file_page.set_engine(engine, info)
        self.capture_page.set_engine(engine, info)
        device = "NVIDIA GPU（CUDA）" if engine.device == "cuda" else "CPU"
        self.status.setText(f"已載入 {info.key}，使用 {device}")
        if engine.fallback_reason:
            QMessageBox.warning(
                self, "改用 CPU", f"無法使用 CUDA，已改用 CPU：\n{engine.fallback_reason}"
            )

    def _on_load_failed(self, error: Exception) -> None:
        self._end_loading()
        if isinstance(error, DownloadCancelled):
            self.status.setText("已取消下載")
            return
        self.status.setText("模型載入失敗")
        QMessageBox.critical(self, "模型載入失敗", str(error))

    def _on_busy(self, busy: bool) -> None:
        """辨識期間不可更換模型，也不可同時執行另一個分頁的工作。"""
        self.model.setEnabled(not busy)
        self.load_button.setEnabled(not busy)
        self.settings_button.setEnabled(not busy)
        active = self.sender()
        other = self.file_page if active is self.capture_page else self.capture_page
        self.tabs.setTabEnabled(self.tabs.indexOf(other), not busy)
        if active is self.capture_page:
            self.outputs_page.set_can_play(not busy)
        if not busy and self.tabs.currentWidget() is self.outputs_page:
            self.outputs_page.refresh()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.file_page.busy or self.capture_page.busy or self._worker is not None:
            answer = QMessageBox.question(
                self, "確認結束", "工作仍在進行中，確定要結束嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._cancel.set()
        self.outputs_page.stop_playing()
        self.file_page.stop_and_wait()
        self.capture_page.stop_and_wait()
        if self._worker is not None:
            self._worker.wait()
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()
