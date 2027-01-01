# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""以假的引擎與 VAD 測試排程：確定字幕不遺漏、過時的暫定工作會略過。"""

import threading
import time
import wave

import numpy as np
import pytest

from core import live
from core.audio import FRAME_SAMPLES, WavWriter
from core.formats import CaptureWriter
from core.vad import FRAME_SECONDS


class FakeEngine:
    def __init__(self, cost, fail=False):
        self.cost, self.fail = cost, fail
        self.calls = []

    def detect_language(self, audio):
        return "zh", 0.9

    def recognize(self, audio, language, translate, final):
        if self.fail:
            raise RuntimeError("模擬錯誤")
        time.sleep(self.cost)
        self.calls.append((final, len(audio)))
        return f"{'確定' if final else '暫定'}{len(self.calls)}"


class FakeSource:
    """以 speed 倍速送出聲音；音量大於 0 代表語音。"""

    def __init__(self, pattern, speed):
        self.levels = [v for s, v in pattern for _ in range(round(s / FRAME_SECONDS))]
        self.speed, self.stopped = speed, False
        self.done = threading.Event()

    def start(self, on_frame):
        def feed():
            begin = time.perf_counter()
            for i, level in enumerate(self.levels):
                delay = begin + i * FRAME_SECONDS / self.speed - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                on_frame(np.full(FRAME_SAMPLES, level, np.float32), time.perf_counter())
            self.done.set()

        threading.Thread(target=feed, daemon=True).start()

    def stop(self):
        self.stopped = True


def run(monkeypatch, engine, pattern, speed=1.0, writer=None, recorder=None):
    monkeypatch.setattr(live, "StreamingVad", lambda: lambda frame: float(frame[0] > 0))
    partials, finals, statuses, finished = [], [], [], []
    source = FakeSource(pattern, speed)
    session = live.LiveSession(
        engine, source, None, False,
        live.Callbacks(partials.append, finals.append, statuses.append, finished.append),
        writer,
        recorder=recorder,
    )
    session.start()
    source.done.wait(20)
    time.sleep(0.15)
    session.request_stop()
    session.join(20)
    assert source.stopped and len(finished) == 1
    return session, partials, finals, statuses, finished[0]


SPEECH = [(0.3, 0), (1.5, 0.1), (0.8, 0), (1.0, 0.1), (0.8, 0)]


def test_fast_engine_gives_partials_then_finals(monkeypatch, tmp_path):
    path = tmp_path / "out.txt"
    writer = CaptureWriter(path, append=True, timestamps=False)
    session, partials, finals, statuses, error = run(
        monkeypatch, FakeEngine(0.01), SPEECH, writer=writer
    )
    assert error == ""
    assert len(finals) == 2 and len(partials) >= 4
    assert path.read_text("utf-8-sig").splitlines() == [s.text for s in finals]
    assert max(session.stats.final) < 0.8
    assert any(s.voice for s in statuses) and not statuses[-1].voice


def test_recording_keeps_all_audio(monkeypatch, tmp_path):
    path = tmp_path / "out.wav"
    run(monkeypatch, FakeEngine(0), SPEECH, speed=10, recorder=WavWriter(path))
    with wave.open(str(path)) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 16000)
        assert file.getnframes() / 16000 == pytest.approx(4.4, abs=0.1)
        samples = np.frombuffer(file.readframes(file.getnframes()), "<i2")
    assert samples.max() == pytest.approx(3277, abs=1)
    with pytest.raises(FileExistsError):  # 不會覆寫既有錄音
        WavWriter(path)


def test_recording_failure_still_finishes(monkeypatch):
    class FullDisk:
        def write(self, frame):
            raise OSError("磁碟空間不足")

        close = lambda self: self.write(None)

    *_, error = run(monkeypatch, FakeEngine(0), SPEECH[:2], speed=10, recorder=FullDisk())
    assert error == "磁碟空間不足"


def test_slow_engine_skips_partials_but_keeps_finals(monkeypatch):
    engine = FakeEngine(0.7)
    session, _, finals, _, error = run(monkeypatch, engine, SPEECH * 2)
    assert error == ""
    assert session.stats.partial_skipped > 0
    final_samples = sum(n for final, n in engine.calls if final)
    # 每句含 0.3 秒前導與 0.5 秒停頓，四句合計約 8.2 秒，一句都不能少
    assert final_samples / 16000 == pytest.approx(8.2, abs=0.5)
    assert finals[-1].end == pytest.approx(7.9, abs=0.4)
    # 剩下的延遲最多是一次進行中的運算加上自己的運算，不會隨時間增加
    assert max(session.stats.final) < 0.5 + 0.7 * 3


def test_backlogged_finals_are_merged(monkeypatch):
    engine = FakeEngine(0.5)
    _, _, finals, _, _ = run(monkeypatch, engine, SPEECH * 3, speed=10)
    assert len(finals) < 6
    assert sum(n for final, n in engine.calls if final) / 16000 == pytest.approx(12.3, abs=0.6)


def test_engine_error_is_reported(monkeypatch):
    *_, error = run(monkeypatch, FakeEngine(0, fail=True), SPEECH[:2])
    assert error == "模擬錯誤"


def test_silent_device_is_reported(monkeypatch):
    monkeypatch.setattr(live, "NO_AUDIO_SECONDS", 0.1)
    source = FakeSource([], 1)
    finished = []
    session = live.LiveSession(
        FakeEngine(0), source, "zh", False,
        live.Callbacks(print, print, lambda s: None, finished.append),
    )
    session.start()
    session.join(5)
    assert "麥克風沒有送出聲音" in finished[0]
