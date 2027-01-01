# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""辨識結果的文字格式與存檔。

時間格式、UTF-8 BOM、CRLF 換行與擷取檔標頭都沿用原版
TranscribeDlg.cpp 與 CaptureDlg.cpp 的做法。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Iterable

BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class Segment:
    start: float  # 秒
    end: float
    text: str


class OutputFormat(Enum):
    NONE = ("不存檔", "")
    TEXT = ("純文字", ".txt")
    TEXT_TIMESTAMPS = ("含時間戳記文字", ".txt")
    SRT = ("SubRip 字幕（SRT）", ".srt")
    VTT = ("WebVTT 字幕", ".vtt")

    def __init__(self, label: str, extension: str):
        self.label = label
        self.extension = extension


def format_time(seconds: float, comma: bool = False) -> str:
    """格式化為 hh:mm:ss.mmm；SRT 規定毫秒前使用逗號。"""
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{',' if comma else '.'}{ms:03d}"


def format_line(segment: Segment, timestamps: bool) -> str:
    text = segment.text.strip()
    if not timestamps:
        return text
    return f"[{format_time(segment.start)} --> {format_time(segment.end)}]  {text}"


def render(segments: Iterable[Segment], fmt: OutputFormat) -> str:
    if fmt in (OutputFormat.TEXT, OutputFormat.TEXT_TIMESTAMPS):
        stamped = fmt is OutputFormat.TEXT_TIMESTAMPS
        return "".join(format_line(s, stamped) + "\r\n" for s in segments)
    if fmt is OutputFormat.SRT:
        return "".join(
            f"{i}\r\n{format_time(s.start, True)} --> {format_time(s.end, True)}\r\n"
            f"{s.text.strip()}\r\n\r\n"
            for i, s in enumerate(segments, 1)
        )
    if fmt is OutputFormat.VTT:
        return "WEBVTT\r\n\r\n" + "".join(
            f"{format_time(s.start)} --> {format_time(s.end)}\r\n{s.text.strip()}\r\n\r\n"
            for s in segments
        )
    return ""


def save(path: Path, segments: Iterable[Segment], fmt: OutputFormat) -> None:
    path.write_bytes(BOM + render(segments, fmt).encode("utf-8"))


class CaptureWriter:
    """麥克風擷取的文字檔；每寫一行就立即寫入磁碟。"""

    def __init__(self, path: Path, append: bool, timestamps: bool):
        self._timestamps = timestamps
        self._file: BinaryIO = open(path, "ab" if append else "wb")
        if self._file.tell() == 0:
            self._file.write(BOM)
        if timestamps:
            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._file.write(f"==== 擷取時間 {now} ====\r\n".encode("utf-8"))
        self._file.flush()

    def write(self, segment: Segment) -> None:
        self._file.write((format_line(segment, self._timestamps) + "\r\n").encode("utf-8"))
        self._file.flush()

    def close(self) -> None:
        self._file.close()
