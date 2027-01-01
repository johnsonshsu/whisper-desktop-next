# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""播放音訊檔，供成品預覽使用。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import av
import sounddevice as sd
from av.error import FFmpegError

PLAY_RATE = 48_000
BLOCK_FRAMES = PLAY_RATE // 10  # 每次送出 0.1 秒，按下停止後能立即反應


class Player:
    """在背景執行緒邊解碼邊播放，不必先把整個檔案讀進記憶體。

    on_position 收到（已播放秒數, 總秒數）；on_finished 收到錯誤訊息，正常結束時是空字串。
    """

    def __init__(
        self,
        path: Path,
        on_position: Callable[[float, float], None],
        on_finished: Callable[[str], None],
    ):
        self._path = path
        self._on_position = on_position
        self._on_finished = on_finished
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="player", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """停止播放並等待音效裝置關閉。"""
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        error = ""
        try:
            self._play()
        except FFmpegError:
            error = "無法播放這個檔案，格式可能不支援或檔案已損壞。"
        except Exception as problem:  # 執行緒邊界：轉成訊息交給介面
            error = str(problem) or type(problem).__name__
        self._on_finished(error)

    def _play(self) -> None:
        with av.open(str(self._path)) as container:
            if not container.streams.audio:
                raise ValueError("這個檔案沒有音軌。")
            total = (container.duration or 0) / av.time_base
            resampler = av.AudioResampler("s16", "stereo", PLAY_RATE, BLOCK_FRAMES)
            played = 0
            with sd.OutputStream(samplerate=PLAY_RATE, channels=2, dtype="int16") as stream:
                for block in self._blocks(container, resampler):
                    if self._stop.is_set():
                        stream.abort()
                        return
                    stream.write(block)
                    played += len(block)
                    self._on_position(played / PLAY_RATE, total)

    @staticmethod
    def _blocks(container, resampler):
        for frame in container.decode(audio=0):
            for block in resampler.resample(frame):
                yield block.to_ndarray().reshape(-1, 2)
        for block in resampler.resample(None):
            yield block.to_ndarray().reshape(-1, 2)
