# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""語音活動偵測，以及把連續聲音切成語句。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import SAMPLE_RATE
from .audio import FRAME_SAMPLES

FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
_CONTEXT = 64


class StreamingVad:
    """逐格執行 faster-whisper 內附的 Silero VAD，並在各格之間保留狀態。"""

    def __init__(self):
        import onnxruntime
        from faster_whisper.utils import get_assets_path

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(
            str(Path(get_assets_path()) / "silero_vad_v6.onnx"),
            providers=["CPUExecutionProvider"],
            sess_options=options,
        )
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(_CONTEXT, dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        """回傳這一格是語音的機率（0～1）。"""
        data = np.concatenate([self._context, frame])[None, :]
        output, self._h, self._c = self._session.run(
            None, {"input": data, "h": self._h, "c": self._c}
        )
        self._context = frame[-_CONTEXT:]
        return float(output.reshape(-1)[0])


@dataclass(frozen=True)
class SegmentConfig:
    start_threshold: float = 0.5  # 高於此機率視為開始說話
    end_threshold: float = 0.35  # 低於此機率才算靜音，避免在臨界值附近抖動
    min_speech: float = 0.2  # 語音短於此秒數視為雜音
    pre_roll: float = 0.3  # 保留開始說話之前的聲音，避免切掉字首
    end_silence: float = 0.5  # 停頓多久就輸出確定字幕
    max_seconds: float = 12.0  # 一直沒有停頓時強制切段
    split_search: float = 4.0  # 強制切段時，在最後幾秒內尋找音量最低處


@dataclass(frozen=True)
class Utterance:
    """一段語音。時間欄位 *_time 是電腦收到聲音的時刻，用來計算延遲。"""

    id: int
    audio: np.ndarray
    start: float  # 從開始擷取起算的秒數
    end: float
    onset_time: float
    last_voice_time: float
    last_frame_time: float
    forced: bool = False  # 因為太長而強制切段


class Segmenter:
    """依 VAD 機率找出語句的開始與結束。不做辨識，也不使用執行緒。"""

    def __init__(self, config: SegmentConfig = SegmentConfig()):
        self.config = config
        self._pre: deque[tuple[np.ndarray, float]] = deque(
            maxlen=max(1, round(config.pre_roll / FRAME_SECONDS))
        )
        self._frames: list[tuple[np.ndarray, float]] = []
        self._position = 0  # 已收到的格數
        self._id = 0
        self._speaking = False
        self._voiced = 0
        self._last_voice = 0  # 最後一格語音在 _frames 中的位置
        self._onset_time = 0.0

    @property
    def speaking(self) -> bool:
        """已確認是語音，而不是短促的雜音。"""
        return self._speaking and self.voiced_seconds >= self.config.min_speech

    @property
    def voiced_seconds(self) -> float:
        """目前語句中語音的累計長度。"""
        return self._voiced * FRAME_SECONDS

    def feed(self, frame: np.ndarray, probability: float, time: float) -> Utterance | None:
        """送入一格聲音；語句結束時回傳該語句。"""
        self._position += 1
        if not self._speaking:
            self._pre.append((frame, time))
            if probability >= self.config.start_threshold:
                self._speaking = True
                self._id += 1
                self._frames = list(self._pre)
                self._pre.clear()
                self._voiced = 1
                self._last_voice = len(self._frames) - 1
                self._onset_time = time
            return None

        self._frames.append((frame, time))
        if probability >= self.config.end_threshold:
            self._last_voice = len(self._frames) - 1
            self._voiced += 1

        silence = len(self._frames) - 1 - self._last_voice
        if silence * FRAME_SECONDS >= self.config.end_silence:
            return self.flush()
        if len(self._frames) * FRAME_SECONDS >= self.config.max_seconds:
            return self._split()
        return None

    def current(self) -> Utterance:
        """目前尚未結束的語句，供暫定辨識使用。"""
        return self._build(len(self._frames))

    def flush(self) -> Utterance | None:
        """結束目前的語句；太短時視為雜音，回傳 None。"""
        result = self._build(len(self._frames)) if self.speaking else None
        self._pre.extend(self._frames[self._last_voice + 1 :] if self._speaking else [])
        self._frames = []
        self._speaking = False
        self._voiced = 0
        return result

    def _split(self) -> Utterance:
        """在最後幾秒中最安靜的位置切開，剩餘聲音留給下一段。"""
        first = len(self._frames) - round(self.config.split_search / FRAME_SECONDS)
        energy = np.array([float(np.mean(f**2)) for f, _ in self._frames[first:]])
        smooth = np.convolve(energy, np.ones(5) / 5, mode="valid")
        cut = first + int(np.argmin(smooth)) + 2
        result = self._build(cut, forced=True)
        self._frames = self._frames[cut:]
        self._id += 1
        # 剩餘的聲音已在前一段的暫定字幕顯示過，從切段的時刻起算
        self._onset_time = self._frames[-1][1]
        self._last_voice = max(0, self._last_voice - cut)
        self._voiced = self._last_voice + 1
        return result

    def _build(self, count: int, forced: bool = False) -> Utterance:
        frames = self._frames[:count]
        start = (self._position - len(self._frames)) * FRAME_SECONDS
        last_voice = min(self._last_voice, count - 1)
        return Utterance(
            id=self._id,
            audio=np.concatenate([f for f, _ in frames]),
            start=start,
            end=start + (last_voice + 1) * FRAME_SECONDS,
            onset_time=self._onset_time,
            last_voice_time=frames[last_voice][1],
            last_frame_time=frames[-1][1],
            forced=forced,
        )
