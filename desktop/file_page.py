# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""檔案轉錄分頁。"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from core import outputs
from core.engine import Engine, LANGUAGE_LABELS
from core.formats import OutputFormat, Segment, format_line, format_time, save
from core.models import ModelInfo
from core.outputs import Kind
from core.transcribe import TranscribeResult, transcribe_file

from .widgets import LanguageBox, TranslateBox, Worker, check_translate, confirm_overwrite

MEDIA_FILTER = (
    "影音檔 (*.wav *.wave *.mp3 *.wma *.mp4 *.mpeg4 *.mkv *.m4a *.flac *.ogg *.webm *.mov);;"
    "所有檔案 (*)"
)


TO_OUTPUTS, TO_SOURCE, TO_CUSTOM = "成品資料夾", "來源檔案的資料夾", "自行指定"


class FilePage(QWidget):
    busy_changed = Signal(bool)
    _progress = Signal(float)
    _segment = Signal(object)

    def __init__(self):
        super().__init__()
        self._engine: Engine | None = None
        self._worker: Worker | None = None
        self._translate_supported = False
        self._root = Path()
        self._stop = threading.Event()
        self._saving_to: Path | None = None

        self.input = QLineEdit()
        self.input_button = QPushButton("瀏覽…")
        self.language = LanguageBox()
        self.translate = TranslateBox()
        self.format = QComboBox()
        for fmt in OutputFormat:
            self.format.addItem(fmt.label, fmt)
        self.format.setCurrentIndex(1)
        self.location = QComboBox()
        self.location.addItems([TO_OUTPUTS, TO_SOURCE, TO_CUSTOM])
        self.output = QLineEdit()
        self.output_button = QPushButton("瀏覽…")
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setPlaceholderText("轉錄結果會顯示在這裡")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("%p%")
        self.run_button = QPushButton("開始轉錄")
        self.run_button.setEnabled(False)

        form = QFormLayout()
        form.addRow("來源檔案", _row(self.input, self.input_button))
        form.addRow("語言", _row(self.language, self.translate, stretch=True))
        form.addRow("輸出格式", _row(self.format, stretch=True))
        form.addRow("儲存位置", _row(self.location, stretch=True))
        form.addRow("輸出檔案", _row(self.output, self.output_button))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.text, 1)
        layout.addLayout(_row(self.progress, self.run_button))

        self._inputs = (
            self.input, self.input_button, self.language, self.format,
            self.location, self.output, self.output_button,
        )
        self.input_button.clicked.connect(self._browse_input)
        self.output_button.clicked.connect(self._browse_output)
        self.input.textChanged.connect(self._update_output)
        self.format.currentIndexChanged.connect(self._update_output)
        self.location.currentIndexChanged.connect(self._update_output)
        self.run_button.clicked.connect(self._toggle)
        self._progress.connect(lambda value: self.progress.setValue(round(value * 1000)))
        self._segment.connect(lambda s: self.text.appendPlainText(format_line(s, True)))
        self._update_output()

    def set_output_dir(self, root: Path) -> None:
        self._root = root
        self._update_output()

    def set_engine(self, engine: Engine | None, info: ModelInfo | None) -> None:
        self._engine = engine
        self.run_button.setEnabled(engine is not None)
        if info is not None:
            self.translate.set_model(info)
            self._translate_supported = info.supports_translate

    @property
    def busy(self) -> bool:
        return self._worker is not None

    def stop_and_wait(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.wait()

    def _browse_input(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇要轉錄的檔案", self.input.text(), MEDIA_FILTER
        )
        if path:
            self.input.setText(str(Path(path)))

    def _browse_output(self) -> None:
        extension = self.format.currentData().extension
        path, _ = QFileDialog.getSaveFileName(
            self, "選擇輸出檔案", self.output.text(), f"*{extension}",
            options=QFileDialog.Option.DontConfirmOverwrite,  # 開始轉錄時統一詢問
        )
        if path:
            target = Path(path)
            self.output.setText(str(target if target.suffix else target.with_suffix(extension)))

    def _update_output(self) -> None:
        fmt: OutputFormat = self.format.currentData()
        saving = fmt is not OutputFormat.NONE
        location = self.location.currentText()
        self.location.setEnabled(saving)
        self.output.setEnabled(saving and location == TO_CUSTOM)
        self.output_button.setEnabled(saving and location == TO_CUSTOM)
        source = self.input.text().strip()
        if saving and location != TO_CUSTOM and source and Path(source).name:
            target = Path(source).with_suffix(fmt.extension)
            if location == TO_OUTPUTS:
                target = self._root / Kind.TEXT.folder / target.name
            self.output.setText(str(target))

    def _toggle(self) -> None:
        if self.busy:
            self._stop.set()
            self.run_button.setEnabled(False)
            self.run_button.setText("正在停止…")
            return

        source = Path(self.input.text().strip())
        if not self.input.text().strip() or not source.is_file():
            QMessageBox.warning(self, "無法轉錄", "請選擇存在的來源檔案。")
            return
        language, translate = self.language.currentData(), self.translate.isChecked()
        if not check_translate(self, language, translate):
            return
        fmt: OutputFormat = self.format.currentData()
        output = Path(self.output.text().strip())
        if fmt is not OutputFormat.NONE:
            if self.location.currentText() == TO_OUTPUTS:
                try:
                    outputs.prepare(self._root)
                except OSError as error:
                    QMessageBox.critical(self, "無法建立成品資料夾", str(error))
                    return
            if not self.output.text().strip() or not output.parent.is_dir():
                QMessageBox.warning(self, "無法轉錄", "請指定輸出檔案，且資料夾必須存在。")
                return
            if output.exists():
                if output.is_dir() or output.samefile(source):
                    QMessageBox.warning(self, "無法轉錄", "輸出檔案不能是資料夾或來源檔案。")
                    return
                if not confirm_overwrite(self, output):
                    return

        engine = self._engine

        def work() -> TranscribeResult:
            result = transcribe_file(
                engine, source, language, translate,
                self._progress.emit, self._segment.emit, self._stop.is_set,
            )
            # 還沒有任何結果就停止時不存檔，以免用空白內容蓋掉舊檔
            if fmt is not OutputFormat.NONE and (result.segments or not result.stopped):
                save(output, result.segments, fmt)
            return result

        self._saving_to = None if fmt is OutputFormat.NONE else output
        self._stop.clear()
        self.text.clear()
        self.progress.setValue(0)
        self._worker = Worker(work, self)
        self._worker.succeeded.connect(self._on_success)
        self._worker.failed.connect(self._on_failure)
        self._set_running(True)
        self._worker.start()

    def _set_running(self, running: bool) -> None:
        for widget in self._inputs:
            widget.setEnabled(not running)
        self.translate.setEnabled(not running and self._translate_supported)
        self.run_button.setEnabled(True)
        self.run_button.setText("停止" if running else "開始轉錄")
        if not running:
            self._worker.wait()
            self._worker = None
            self._update_output()
        self.busy_changed.emit(running)

    def _on_success(self, result: TranscribeResult) -> None:
        self._set_running(False)
        saved = ""
        if self._saving_to is not None and (result.segments or not result.stopped):
            saved = f"\n\n已存檔：\n{self._saving_to}"
        if result.stopped:
            QMessageBox.information(
                self, "轉錄已停止",
                "已保留停止前完成的部分。" + saved
                if result.segments else "停止前還沒有任何結果。",
            )
            return
        speed = result.media_seconds / max(result.elapsed_seconds, 0.001)
        QMessageBox.information(
            self, "轉錄完成",
            f"語言：{LANGUAGE_LABELS.get(result.language, result.language or '未偵測')}\n"
            f"音訊長度：{format_time(result.media_seconds)}\n"
            f"處理時間：{format_time(result.elapsed_seconds)}\n"
            f"相對速度：{speed:.1f} 倍{saved}",
        )

    def _on_failure(self, error: Exception) -> None:
        self._set_running(False)
        QMessageBox.critical(self, "轉錄失敗", str(error))


def _row(*widgets: QWidget, stretch: bool = False) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    if stretch:
        row.addStretch(1)
    return row
