# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""音訊檔與影片檔的轉錄流程。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from av.error import FFmpegError
from faster_whisper.audio import decode_audio

from . import SAMPLE_RATE
from .engine import Engine
from .formats import Segment


@dataclass(frozen=True)
class TranscribeResult:
    segments: list[Segment]
    language: str
    media_seconds: float
    elapsed_seconds: float
    stopped: bool


def transcribe_file(
    engine: Engine,
    path: Path,
    language: str | None,
    translate: bool,
    on_progress: Callable[[float], None],
    on_segment: Callable[[Segment], None],
    should_stop: Callable[[], bool],
) -> TranscribeResult:
    """轉錄整個檔案。language 為 None 時自動偵測；停止時保留已完成的部分。"""
    started = time.perf_counter()
    try:
        audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
    except IndexError as error:
        raise ValueError("這個檔案沒有音軌。") from error
    except FFmpegError as error:
        raise ValueError(f"無法讀取這個檔案，格式可能不支援或檔案已損壞。\n{path}") from error
    duration = len(audio) / SAMPLE_RATE
    if duration == 0:
        raise ValueError("這個檔案沒有聲音內容。")

    if language is None and not should_stop():
        language, _ = engine.detect_language(audio)

    segments: list[Segment] = []
    stopped = should_stop()
    if not stopped:
        for segment in engine.iter_file(audio, language, translate):
            segments.append(segment)
            on_segment(segment)
            on_progress(min(segment.end / duration, 1.0))
            if should_stop():
                stopped = True
                break
    if not stopped:
        on_progress(1.0)
    return TranscribeResult(
        segments, language or "", duration, time.perf_counter() - started, stopped
    )
