# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""即時辨識排程。

原版累積 7～11 秒聲音才辨識一次。這裡改為：
1. 以 VAD 找出語句的開始與結束。
2. 說話中定期辨識目前的語句，輸出「暫定字幕」。
3. 停頓後辨識整個語句，輸出「確定字幕」。

暫定工作只有一個位置，新的會取代舊的；確定工作依序排隊、優先處理，
不會被略過。因此運算跟不上時只會減少更新次數，不會累積過時的工作。
"""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Protocol

import numpy as np

from . import SAMPLE_RATE
from .audio import WavWriter
from .engine import Engine
from .formats import CaptureWriter, Segment
from .vad import SegmentConfig, Segmenter, StreamingVad, Utterance

PARTIAL_INTERVAL = 0.4  # 暫定字幕的更新間隔（秒）
PARTIAL_MIN_SPEECH = 0.4  # 語音太短時模型容易憑空產生文字，累積到此秒數才開始暫定辨識
PARTIAL_COST_LIMIT = 2.0  # 一次辨識超過此秒數就停用暫定字幕，避免拖慢確定字幕
MERGE_SECONDS = 25.0  # 確定工作排隊時合併的上限；Whisper 每次固定處理 30 秒
BEHIND_SECONDS = 2.0  # 確定工作等待超過此秒數，就提示運算落後
NO_AUDIO_SECONDS = 3.0
LANGUAGE_LOCK_SECONDS = 2.0  # 聲音夠長且信心足夠時，同一語句不再重新偵測語言
LANGUAGE_LOCK_PROBABILITY = 0.6


class AudioSource(Protocol):
    def start(self, on_frame: Callable[[np.ndarray, float], None]) -> None: ...
    def stop(self) -> None: ...


@dataclass(frozen=True)
class Status:
    voice: bool = False
    transcribing: bool = False
    behind: bool = False


@dataclass
class LatencyStats:
    """延遲數據（秒），起點都是電腦收到聲音的時刻。"""

    first_partial: list[float] = field(default_factory=list)  # 開始說話 → 第一個暫定字幕
    partial_lag: list[float] = field(default_factory=list)  # 最新聲音 → 含該聲音的暫定字幕
    final: list[float] = field(default_factory=list)  # 說完 → 確定字幕（含停頓判斷）
    partial_cost: list[float] = field(default_factory=list)  # 單次運算時間
    final_cost: list[float] = field(default_factory=list)
    partial_skipped: int = 0


@dataclass
class Callbacks:
    on_partial: Callable[[str], None]
    on_final: Callable[[Segment], None]
    on_status: Callable[[Status], None]
    on_finished: Callable[[str], None]  # 參數為錯誤訊息，正常結束時是空字串


class LiveSession:
    def __init__(
        self,
        engine: Engine,
        source: AudioSource,
        language: str | None,
        translate: bool,
        callbacks: Callbacks,
        writer: CaptureWriter | None = None,
        config: SegmentConfig = SegmentConfig(),
        recorder: WavWriter | None = None,
    ):
        self.stats = LatencyStats()
        self._engine = engine
        self._source = source
        self._language = language
        self._translate = translate
        self._callbacks = callbacks
        self._writer = writer
        self._recorder = recorder
        self._segmenter = Segmenter(config)
        self._frames: queue.SimpleQueue = queue.SimpleQueue()

        self._work = threading.Condition()
        self._finals: deque[Utterance] = deque()
        self._partial: Utterance | None = None
        self._no_more_work = False
        self._last_cost = 0.0

        self._stop = threading.Event()
        self._error = ""
        self._status = Status()
        self._status_lock = threading.Lock()
        self._previous_language: str | None = None
        self._locked_language: tuple[int, str] | None = None
        self._last_partial_id = 0
        self._thread = threading.Thread(target=self._run, name="live", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def request_stop(self) -> None:
        """停止錄音；已收到的聲音仍會辨識完，之後呼叫 on_finished。"""
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    # ---- 錄音與分段 ----

    def _run(self) -> None:
        recognizer = threading.Thread(target=self._recognize_loop, daemon=True)
        recognizer.start()
        try:
            self._segment_loop()
        except Exception as error:  # 執行緒邊界：轉成訊息交給介面
            self._fail(error)
        finally:
            try:
                self._source.stop()
            except Exception as error:
                self._fail(error)
            with self._work:
                self._no_more_work = True
                self._partial = None
                self._work.notify()
            recognizer.join()
            for file in (self._writer, self._recorder):
                try:
                    if file is not None:
                        file.close()
                except OSError as error:
                    self._fail(error)
            self._callbacks.on_finished(self._error)

    def _segment_loop(self) -> None:
        vad = StreamingVad()
        self._source.start(lambda frame, t: self._frames.put((frame, t)))
        last_audio = time.perf_counter()
        partial_id = 0  # 最近一次送出暫定工作的語句
        next_partial = 0.0
        while not self._stop.is_set():
            try:
                frame, t = self._frames.get(timeout=0.1)
            except queue.Empty:
                if time.perf_counter() - last_audio > NO_AUDIO_SECONDS:
                    raise RuntimeError("麥克風沒有送出聲音，請檢查裝置是否已中斷連線。")
                continue
            last_audio = time.perf_counter()
            if self._recorder is not None:
                self._recorder.write(frame)
            finished = self._segmenter.feed(frame, vad(frame), t)
            if finished is not None:
                self._post_final(finished)
            if self._segmenter.voiced_seconds >= PARTIAL_MIN_SPEECH:
                current = self._segmenter.current()
                if current.id != partial_id or t >= next_partial:
                    self._post_partial(current)
                    partial_id = current.id
                    next_partial = t + PARTIAL_INTERVAL
            self._set_status(voice=self._segmenter.speaking)

        self._set_status(voice=False)
        rest = self._segmenter.flush()
        if rest is not None:
            self._post_final(rest)

    def _post_final(self, utterance: Utterance) -> None:
        with self._work:
            if self._partial is not None:  # 同一語句即將有確定結果，暫定工作已過時
                self._partial = None
                self.stats.partial_skipped += 1
            self._finals.append(utterance)
            self._work.notify()

    def _post_partial(self, utterance: Utterance) -> None:
        with self._work:
            if self._finals or self._last_cost > PARTIAL_COST_LIMIT:
                self.stats.partial_skipped += 1
                return
            if self._partial is not None:
                self.stats.partial_skipped += 1
            self._partial = utterance
            self._work.notify()

    # ---- 辨識 ----

    def _recognize_loop(self) -> None:
        try:
            while True:
                with self._work:
                    while not (self._finals or self._partial or self._no_more_work):
                        self._work.wait()
                    if self._finals:
                        job, final = self._take_finals(), True
                    elif self._partial is not None:
                        job, final = self._partial, False
                        self._partial = None
                    else:
                        return
                behind = final and time.perf_counter() - job.last_frame_time > BEHIND_SECONDS
                self._set_status(transcribing=True, behind=behind)
                self._recognize(job, final)
                self._set_status(transcribing=False)
        except Exception as error:  # 執行緒邊界：轉成訊息交給介面
            self._fail(error)

    def _take_finals(self) -> Utterance:
        """取出等待中的確定工作；排了多個時合併，只需一次運算就能追上進度。"""
        items = [self._finals.popleft()]
        total = len(items[0].audio)
        while self._finals and total + len(self._finals[0].audio) <= MERGE_SECONDS * SAMPLE_RATE:
            items.append(self._finals.popleft())
            total += len(items[-1].audio)
        if len(items) == 1:
            return items[0]
        last = items[-1]
        return Utterance(
            id=last.id,
            audio=np.concatenate([u.audio for u in items]),
            start=items[0].start,
            end=last.end,
            onset_time=items[0].onset_time,
            last_voice_time=items[0].last_voice_time,  # 以等最久的語句計算延遲
            last_frame_time=items[0].last_frame_time,
            forced=any(u.forced for u in items),
        )

    def _recognize(self, job: Utterance, final: bool) -> None:
        started = time.perf_counter()
        language = self._language or self._detect(job)
        text = self._engine.recognize(job.audio, language, self._translate, final)
        done = time.perf_counter()
        self._last_cost = done - started

        if final:
            self.stats.final_cost.append(done - started)
            self.stats.final.append(done - job.last_voice_time)
            segment = Segment(job.start, job.end, text)
            if text and self._writer is not None:
                self._writer.write(segment)
            self._callbacks.on_final(segment)
            return

        self.stats.partial_cost.append(done - started)
        self.stats.partial_lag.append(done - job.last_frame_time)
        if text:
            if job.id != self._last_partial_id:
                self._last_partial_id = job.id
                self.stats.first_partial.append(done - job.onset_time)
            self._callbacks.on_partial(text)

    def _detect(self, job: Utterance) -> str:
        """偵測語言；信心不足時沿用前一句的語言，避免短句誤判。"""
        if self._locked_language is not None and self._locked_language[0] == job.id:
            return self._locked_language[1]
        language, probability = self._engine.detect_language(job.audio)
        if probability < LANGUAGE_LOCK_PROBABILITY:
            return self._previous_language or language
        if len(job.audio) >= LANGUAGE_LOCK_SECONDS * SAMPLE_RATE:
            self._locked_language = (job.id, language)
            self._previous_language = language
        return language

    # ---- 狀態 ----

    def _set_status(self, **changes: bool) -> None:
        with self._status_lock:
            status = Status(**{**self._status.__dict__, **changes})
            if status == self._status:
                return
            self._status = status
        self._callbacks.on_status(status)

    def _fail(self, error: Exception) -> None:
        self._error = self._error or str(error) or type(error).__name__
        self._stop.set()
