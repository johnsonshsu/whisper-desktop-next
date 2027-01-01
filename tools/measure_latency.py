# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""實測即時辨識延遲：以真實播放速度把音訊檔送進與麥克風相同的流程。

用法：python -m tools.measure_latency 音訊檔 [--model large-v3-turbo] [--cpu]
      [--language zh] [--show]
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

import numpy as np

from core import SAMPLE_RATE
from core.audio import FRAME_SAMPLES
from core.engine import Engine
from core.formats import format_line
from core.live import Callbacks, LiveSession
from core.models import MODELS, find_local


class FileSource:
    """依真實時間逐格送出聲音，時間點與麥克風相同：一格錄滿後才送出。"""

    def __init__(self, audio: np.ndarray):
        tail = np.zeros(SAMPLE_RATE, dtype=np.float32)
        audio = np.concatenate([audio, tail])
        count = len(audio) // FRAME_SAMPLES
        self._frames = audio[: count * FRAME_SAMPLES].reshape(count, FRAME_SAMPLES)
        self.done = threading.Event()
        self._stop = False

    def start(self, on_frame) -> None:
        threading.Thread(target=self._feed, args=(on_frame,), daemon=True).start()

    def _feed(self, on_frame) -> None:
        begin = time.perf_counter()
        for i, frame in enumerate(self._frames, 1):
            delay = begin + i * FRAME_SAMPLES / SAMPLE_RATE - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            if self._stop:
                return
            on_frame(frame, time.perf_counter())
        self.done.set()

    def stop(self) -> None:
        self._stop = True


def summary(name: str, values: list[float]) -> str:
    if not values:
        return f"{name}：無資料"
    p50, p95 = np.percentile(values, [50, 95]) * 1000
    return (
        f"{name}：中位數 {p50:.0f} ms，P95 {p95:.0f} ms，"
        f"最大 {max(values) * 1000:.0f} ms（{len(values)} 次）"
    )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path, nargs="+")
    parser.add_argument("--model", choices=MODELS, default="large-v3-turbo")
    parser.add_argument("--language")
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--translate", action="store_true")
    parser.add_argument("--show", action="store_true", help="顯示字幕內容")
    args = parser.parse_args()

    from faster_whisper.audio import decode_audio

    path = find_local(MODELS[args.model])
    if path is None:
        sys.exit(f"找不到模型 {args.model}，請先下載。")
    audio = np.concatenate([decode_audio(str(p)) for p in args.audio])
    started = time.perf_counter()
    engine = Engine(path, force_cpu=args.cpu)
    print(f"模型 {args.model}，{engine.device}，載入 {time.perf_counter() - started:.1f} 秒")
    if engine.fallback_reason:
        print("無法使用 CUDA：", engine.fallback_reason)

    source = FileSource(audio)
    show = print if args.show else (lambda *_: None)
    errors: list[str] = []
    session = LiveSession(
        engine, source, args.language, args.translate,
        Callbacks(
            lambda text: show("  暫定", text),
            lambda segment: show("確定", format_line(segment, True)),
            lambda status: None,
            errors.append,
        ),
    )
    session.start()
    while not source.done.wait(0.2) and not errors:
        pass
    session.request_stop()
    session.join()
    if errors and errors[0]:
        sys.exit("錯誤：" + errors[0])

    s = session.stats
    print(f"音訊長度 {len(audio) / SAMPLE_RATE:.1f} 秒")
    print(summary("開始說話到第一個暫定字幕", s.first_partial))
    print(summary("暫定字幕落後聲音", s.partial_lag))
    print(summary("說完到確定字幕（含停頓判斷）", s.final))
    print(summary("單次暫定運算", s.partial_cost))
    print(summary("單次確定運算", s.final_cost))
    print(f"略過的暫定辨識：{s.partial_skipped} 次")


if __name__ == "__main__":
    main()
