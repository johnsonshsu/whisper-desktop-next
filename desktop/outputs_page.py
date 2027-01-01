# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""成品分頁：列出、預覽與下載成品。"""

from __future__ import annotations

import datetime as dt
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QRect, QStandardPaths, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import outputs
from core.formats import format_time
from core.outputs import Kind, OutputFile
from core.player import Player


class ImageView(QWidget):
    """依視窗大小縮小顯示圖像，不放大超過原尺寸。"""

    def __init__(self):
        super().__init__()
        self._image = QImage()

    def set_image(self, image: QImage) -> None:
        self._image = image
        self.update()

    def paintEvent(self, event) -> None:
        if self._image.isNull():
            return
        size = self._image.size()
        if size.width() > self.width() or size.height() > self.height():
            size.scale(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(0, 0, size.width(), size.height())
        target.moveCenter(self.rect().center())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, self._image)


class OutputsPage(QWidget):
    # 播放在背景執行緒進行；第一個參數用來分辨是哪一次播放
    _position = Signal(int, float, float)
    _finished = Signal(int, str)

    def __init__(self):
        super().__init__()
        self._root = Path()
        self._files: list[OutputFile] = []
        self._shown: OutputFile | None = None
        self._player: Player | None = None
        self._play_id = 0
        self._can_play = True

        self.kind = QComboBox()
        self.kind.addItem("全部", None)
        for kind in Kind:
            self.kind.addItem(kind.label, kind)
        self.refresh_button = QPushButton("重新整理")
        self.download_button = QPushButton("下載（另存新檔）…")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["檔名", "類型", "大小", "時間"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # Windows 11 樣式的儲存格留白較大，依內容自動調整會截斷文字，因此自行計算寬度
        for column, sample in ((1, "圖像"), (2, "9999.9 MB"), (3, "2027-12-30 23:59")):
            self.table.setColumnWidth(
                column, self.table.fontMetrics().horizontalAdvance(sample) + 28
            )

        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.text = QPlainTextEdit(readOnly=True)
        self.image = ImageView()
        self.play_button = QPushButton("播放")
        self.play_progress = QProgressBar()
        self.play_progress.setRange(0, 1000)
        self.play_progress.setTextVisible(False)
        self.play_time = QLabel()
        self.audio = QWidget()
        audio_row = QHBoxLayout()
        audio_row.addWidget(self.play_button)
        audio_row.addWidget(self.play_progress, 1)
        audio_row.addWidget(self.play_time)
        audio_layout = QVBoxLayout(self.audio)
        audio_layout.addStretch(1)
        audio_layout.addLayout(audio_row)
        audio_layout.addStretch(1)
        self.preview = QStackedWidget()
        for widget in (self.message, self.text, self.image, self.audio):
            self.preview.addWidget(widget)
        self.note = QLabel("檔案較大，只顯示開頭部分；下載後可查看完整內容。")
        self.note.hide()

        top = QHBoxLayout()
        top.addWidget(QLabel("類型"))
        top.addWidget(self.kind)
        top.addWidget(self.refresh_button)
        top.addStretch(1)
        top.addWidget(self.download_button)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.preview, 1)
        right_layout.addWidget(self.note)
        splitter = QSplitter()
        splitter.addWidget(self.table)
        splitter.addWidget(right)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([520, 360])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)

        self.kind.currentIndexChanged.connect(self.refresh)
        self.refresh_button.clicked.connect(self.refresh)
        self.download_button.clicked.connect(self._download)
        self.table.itemSelectionChanged.connect(self._on_selected)
        self.play_button.clicked.connect(self._toggle_play)
        self._position.connect(self._on_position)
        self._finished.connect(self._on_finished)
        self._show(None)

    def set_output_dir(self, root: Path) -> None:
        self._root = root
        self.refresh()

    def set_can_play(self, allowed: bool) -> None:
        """麥克風擷取期間不播放，避免聲音被錄進去。"""
        self._can_play = allowed
        self._update_play_button()

    def refresh(self) -> None:
        """重新讀取列表，並保留目前選取的檔案。"""
        selected = self._shown.path if self._shown else None
        try:
            self._files = outputs.list_files(self._root, self.kind.currentData())
        except OSError as error:
            self._files = []
            QMessageBox.warning(self, "無法讀取成品資料夾", str(error))
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(self._files))
        for row, file in enumerate(self._files):
            time = dt.datetime.fromtimestamp(file.modified).strftime("%Y-%m-%d %H:%M")
            values = (file.path.name, file.kind.label, outputs.format_size(file.size), time)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setToolTip(str(file.path))
                self.table.setItem(row, column, item)
            if file.path == selected:
                self.table.selectRow(row)
        self.table.blockSignals(False)
        self._on_selected()

    def _on_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        file = self._files[rows[0].row()] if rows else None
        if file is None or file != self._shown:
            self._show(file)

    def _show(self, file: OutputFile | None) -> None:
        self.stop_playing()
        self._shown = file
        self.download_button.setEnabled(file is not None)
        self.note.hide()
        self.text.clear()
        self.image.set_image(QImage())
        if file is None:
            self._show_message("請選擇要預覽的檔案" if self._files else "還沒有成品")
        elif file.kind is Kind.TEXT:
            try:
                content, cut = outputs.read_text(file.path)
            except OSError as error:
                self._show_message(f"無法預覽這個檔案。\n{error}")
                return
            self.text.setPlainText(content)
            self.note.setVisible(cut)
            self.preview.setCurrentWidget(self.text)
        elif file.kind is Kind.IMAGE:
            reader = QImageReader(str(file.path))
            reader.setDecideFormatFromContent(True)
            reader.setAutoTransform(True)
            image = reader.read()
            if image.isNull():
                self._show_message("無法預覽這個檔案，格式可能不支援或檔案已損壞。")
                return
            self.image.set_image(image)
            self.preview.setCurrentWidget(self.image)
        else:
            self.play_progress.setValue(0)
            self.play_time.clear()
            self._update_play_button()
            self.preview.setCurrentWidget(self.audio)

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self.preview.setCurrentWidget(self.message)

    # ---- 播放 ----

    def _update_play_button(self) -> None:
        self.play_button.setText("停止" if self._player else "播放")
        self.play_button.setEnabled(self._can_play)
        self.play_button.setToolTip("" if self._can_play else "麥克風擷取期間無法播放")

    def _toggle_play(self) -> None:
        if self._player is not None:
            self.stop_playing()
            return
        self._play_id += 1
        number = self._play_id
        self._player = Player(
            self._shown.path,
            lambda done, total: self._position.emit(number, done, total),
            lambda error: self._finished.emit(number, error),
        )
        self._update_play_button()
        self._player.start()

    def stop_playing(self) -> None:
        if self._player is not None:
            self._play_id += 1  # 之後才送達的訊號屬於上一次播放，不再處理
            self._player.stop()
            self._player = None
            self.play_progress.setValue(0)
            self._update_play_button()

    def _on_position(self, number: int, done: float, total: float) -> None:
        if number == self._play_id:
            self.play_progress.setValue(round(min(done / total, 1) * 1000) if total else 0)
            # 時間只顯示到秒
            self.play_time.setText(
                format_time(done)[:8] + (f"／{format_time(total)[:8]}" if total else "")
            )

    def _on_finished(self, number: int, error: str) -> None:
        if number != self._play_id:
            return
        self.stop_playing()
        if error:
            QMessageBox.warning(self, "無法播放", error)

    # ---- 下載 ----

    def _download(self) -> None:
        source = self._shown.path
        folder = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        path, _ = QFileDialog.getSaveFileName(  # 檔案已存在時，對話框會先詢問是否覆寫
            self, "下載（另存新檔）", str(Path(folder) / source.name), f"*{source.suffix}"
        )
        if not path:
            return
        try:
            if os.path.exists(path) and os.path.samefile(source, path):
                QMessageBox.information(self, "不需要下載", "選擇的位置就是這個檔案本身。")
                return
            shutil.copy2(source, path)
        except OSError as error:
            QMessageBox.critical(self, "下載失敗", str(error))
            return
        QMessageBox.information(self, "下載完成", f"已存到：\n{Path(path)}")
