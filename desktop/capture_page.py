# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""麥克風擷取與即時字幕分頁。"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from core import outputs
from core.audio import Microphone, WavWriter, list_devices
from core.engine import Engine
from core.formats import CaptureWriter, Segment, format_line
from core.live import Callbacks, LiveSession, Status
from core.models import ModelInfo
from core.outputs import Kind

from .widgets import LanguageBox, TranslateBox, check_translate, confirm_overwrite


# 語音活動、辨識中、運算落後、未啟用；在每種佈景主題的背景上都看得清楚
INDICATOR_COLORS = GREEN, BLUE, AMBER, GRAY = "#2c984b", "#2f7fd6", "#b97800", "#808080"


class Indicator(QLabel):
    """狀態燈，對應原版的 voice activity、transcribing、stalled。"""

    def __init__(self, text: str, color: str):
        super().__init__()
        self._text, self._color = text, color
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        color = self._color if active else GRAY
        symbol = "●" if active else "○"
        self.setText(f'<span style="color:{color}">{symbol}</span> {self._text}')


class CapturePage(QWidget):
    busy_changed = Signal(bool)
    # 辨識在背景執行緒進行，透過訊號回到介面執行緒
    _partial = Signal(str)
    _final = Signal(object)
    _status = Signal(object)
    _finished = Signal(str)

    def __init__(self):
        super().__init__()
        self._engine: Engine | None = None
        self._session: LiveSession | None = None
        self._translate_supported = False
        self._root = Path()
        self._saved: list[Path] = []

        self.device = QComboBox()
        self.refresh_button = QPushButton("重新整理")
        self.language = LanguageBox()
        self.translate = TranslateBox()
        self.save = QCheckBox("存成文字檔")
        self.append = QCheckBox("附加到既有檔案")
        self.append.setChecked(True)
        self.timestamps = QCheckBox("包含時間戳記")
        self.record = QCheckBox("儲存錄音")
        self.output = QLineEdit()
        self.output_button = QPushButton("瀏覽…")
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setPlaceholderText("確定字幕會顯示在這裡")
        self.partial = QLabel()
        self.partial.setWordWrap(True)
        self.partial.setTextFormat(Qt.TextFormat.PlainText)
        self.partial.setMinimumHeight(64)
        self.partial.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.partial.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        font = self.partial.font()
        font.setPixelSize(18)
        self.partial.setFont(font)
        self.voice = Indicator("語音活動", GREEN)
        self.transcribing = Indicator("辨識中", BLUE)
        self.behind = Indicator("運算落後", AMBER)
        self.saved = QLabel()
        self.saved.setTextFormat(Qt.TextFormat.PlainText)
        self.run_button = QPushButton("開始擷取")
        self.run_button.setEnabled(False)

        device_row = QHBoxLayout()
        device_row.addWidget(self.device, 1)
        device_row.addWidget(self.refresh_button)
        language_row = QHBoxLayout()
        language_row.addWidget(self.language)
        language_row.addWidget(self.translate)
        language_row.addStretch(1)
        save_row = QHBoxLayout()
        for widget in (self.save, self.append, self.timestamps, self.record):
            save_row.addWidget(widget)
        save_row.addStretch(1)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output)
        output_row.addWidget(self.output_button)
        form = QFormLayout()
        form.addRow("錄音裝置", device_row)
        form.addRow("語言", language_row)
        form.addRow("存檔", save_row)
        form.addRow("輸出檔案", output_row)
        bottom = QHBoxLayout()
        for widget in (self.voice, self.transcribing, self.behind):
            bottom.addWidget(widget)
        bottom.addStretch(1)
        bottom.addWidget(self.saved)
        bottom.addWidget(self.run_button)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.text, 1)
        layout.addWidget(QLabel("暫定字幕"))
        layout.addWidget(self.partial)
        layout.addLayout(bottom)

        self.refresh_button.clicked.connect(lambda: self._load_devices(refresh=True))
        self.save.toggled.connect(self._update_enabled)
        self.output_button.clicked.connect(self._browse_output)
        self.run_button.clicked.connect(self._toggle)
        self._partial.connect(self.partial.setText)
        self._final.connect(self._on_final)
        self._status.connect(self._on_status)
        self._finished.connect(self._on_finished)
        self._load_devices()
        self._update_enabled()

    @property
    def busy(self) -> bool:
        return self._session is not None

    def set_output_dir(self, root: Path) -> None:
        self._root = root
        self.output.setPlaceholderText(f"留空時自動命名，存到 {root / Kind.TEXT.folder}")
        self.record.setToolTip(f"以 WAV 格式存到 {root / Kind.AUDIO.folder}")

    def set_engine(self, engine: Engine | None, info: ModelInfo | None) -> None:
        self._engine = engine
        self.run_button.setEnabled(engine is not None)
        if info is not None:
            self.translate.set_model(info)
            self._translate_supported = info.supports_translate

    def stop_and_wait(self) -> None:
        if self._session is not None:
            self._session.request_stop()
            self._session.join()

    def _load_devices(self, refresh: bool = False) -> None:
        selected = self.device.currentText()
        self.device.clear()
        for device in list_devices(refresh):
            self.device.addItem(device.name, device)
        self.device.setCurrentIndex(max(0, self.device.findText(selected)))
        if refresh and self.device.count() == 0:
            QMessageBox.warning(self, "錄音裝置", "找不到錄音裝置。請接上麥克風後再重新整理。")

    def _update_enabled(self) -> None:
        idle = not self.busy
        for widget in (self.device, self.refresh_button, self.language, self.save, self.record):
            widget.setEnabled(idle)
        self.translate.setEnabled(idle and self._translate_supported)
        for widget in (self.append, self.timestamps, self.output, self.output_button):
            widget.setEnabled(idle and self.save.isChecked())

    def _browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "選擇輸出檔案", self.output.text(), "文字檔 (*.txt)",
            options=QFileDialog.Option.DontConfirmOverwrite,  # 開始擷取時才詢問
        )
        if path:
            target = Path(path)
            self.output.setText(str(target if target.suffix else target.with_suffix(".txt")))

    def _toggle(self) -> None:
        if self._session is not None:
            self._session.request_stop()
            self.run_button.setEnabled(False)
            self.run_button.setText("正在停止…")
            return

        device = self.device.currentData()
        if device is None:
            QMessageBox.warning(self, "無法擷取", "請選擇錄音裝置。")
            return
        language, translate = self.language.currentData(), self.translate.isChecked()
        if not check_translate(self, language, translate):
            return
        writer = recorder = None
        self._saved = []
        name = outputs.capture_name(dt.datetime.now())
        if self.save.isChecked() or self.record.isChecked():
            try:
                outputs.prepare(self._root)
            except OSError as error:
                QMessageBox.critical(self, "無法建立成品資料夾", str(error))
                return
        if self.save.isChecked():
            typed = self.output.text().strip()
            path = Path(typed) if typed else self._root / Kind.TEXT.folder / f"{name}.txt"
            if path.is_dir():
                QMessageBox.warning(self, "無法擷取", "輸出檔案不能是資料夾。")
                return
            append = self.append.isChecked()
            if not append and path.exists() and not confirm_overwrite(self, path):
                return
            try:
                writer = CaptureWriter(path, append, self.timestamps.isChecked())
            except OSError as error:
                QMessageBox.critical(self, "無法建立輸出檔案", str(error))
                return
            self._saved.append(path)
        if self.record.isChecked():
            path = self._root / Kind.AUDIO.folder / f"{name}.wav"
            try:
                recorder = WavWriter(path)
            except OSError as error:
                if writer is not None:
                    writer.close()
                QMessageBox.critical(self, "無法建立錄音檔", str(error))
                return
            self._saved.append(path)

        self.text.clear()
        self.saved.clear()
        self._session = LiveSession(
            self._engine, Microphone(device), language, translate,
            Callbacks(
                self._partial.emit, self._final.emit, self._status.emit, self._finished.emit
            ),
            writer,
            recorder=recorder,
        )
        self._update_enabled()
        self.run_button.setText("停止")
        self.busy_changed.emit(True)
        self._session.start()

    def _on_final(self, segment: Segment) -> None:
        self.partial.clear()
        if segment.text:
            self.text.appendPlainText(format_line(segment, self.timestamps.isChecked()))

    def _on_status(self, status: Status) -> None:
        self.voice.set_active(status.voice)
        self.transcribing.set_active(status.transcribing)
        self.behind.set_active(status.behind)

    def _on_finished(self, error: str) -> None:
        self._session = None
        self.partial.clear()
        self._on_status(Status())
        self._update_enabled()
        self.run_button.setEnabled(True)
        self.run_button.setText("開始擷取")
        if self._saved:
            self.saved.setText("已存檔：" + "、".join(path.name for path in self._saved))
            self.saved.setToolTip("\n".join(str(path) for path in self._saved))
        self.busy_changed.emit(False)
        if error:
            QMessageBox.critical(self, "擷取失敗", error)
