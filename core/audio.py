# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""麥克風裝置列舉、錄音與存檔。"""

from __future__ import annotations

import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

from . import SAMPLE_RATE

FRAME_SAMPLES = 512  # 32 毫秒，Silero VAD 在 16 kHz 時固定使用的長度

FrameCallback = Callable[[np.ndarray, float], None]


@dataclass(frozen=True)
class CaptureDevice:
    index: int
    name: str


def list_devices(refresh: bool = False) -> list[CaptureDevice]:
    """列出 WASAPI 錄音裝置，系統預設裝置排第一。

    refresh 會重新初始化 PortAudio 以找到新接上的裝置，錄音中不可使用。
    """
    if refresh:
        sd._terminate()
        sd._initialize()
    for api in sd.query_hostapis():
        if api["name"] == "Windows WASAPI":
            default = api["default_input_device"]
            found = [
                CaptureDevice(i, sd.query_devices(i)["name"])
                for i in api["devices"]
                if sd.query_devices(i)["max_input_channels"] > 0
            ]
            return sorted(found, key=lambda d: d.index != default)
    return []


class WavWriter:
    """把錄音存成 16 位元單聲道 WAV；標頭會持續更新，程式意外結束時檔案仍可播放。"""

    def __init__(self, path: Path):
        self._file = open(path, "xb")  # 檔名含時間，不會覆寫既有檔案
        self._wave = wave.open(self._file, "wb")
        self._wave.setnchannels(1)
        self._wave.setsampwidth(2)
        self._wave.setframerate(SAMPLE_RATE)

    def write(self, frame: np.ndarray) -> None:
        samples = np.clip(frame * 32768, -32768, 32767).astype("<i2")
        self._wave.writeframes(samples.tobytes())

    def close(self) -> None:
        self._wave.close()
        self._file.close()


class Microphone:
    """以 16 kHz 單聲道錄音，每 32 毫秒呼叫一次 on_frame(聲音, 收到的時間)。"""

    def __init__(self, device: CaptureDevice):
        self._device = device
        self._stream: sd.InputStream | None = None

    def start(self, on_frame: FrameCallback) -> None:
        def callback(data, frames, time_info, status):
            on_frame(data[:, 0].copy(), time.perf_counter())

        self._stream = sd.InputStream(
            device=self._device.index,
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=FRAME_SAMPLES,
            latency="low",
            callback=callback,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
