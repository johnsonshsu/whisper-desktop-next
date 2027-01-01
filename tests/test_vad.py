# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import numpy as np
import pytest

from core.audio import FRAME_SAMPLES
from core.vad import FRAME_SECONDS, SegmentConfig, Segmenter


def run(segmenter, pattern):
    """pattern 為（秒數, 語音機率, 音量）的清單。"""
    results, t = [], 0
    for seconds, probability, level in pattern:
        for _ in range(round(seconds / FRAME_SECONDS)):
            frame = np.full(FRAME_SAMPLES, level, dtype=np.float32)
            result = segmenter.feed(frame, probability, t * FRAME_SECONDS)
            t += 1
            if result is not None:
                results.append(result)
    return results


def test_pause_ends_utterance():
    results = run(Segmenter(), [(1, 0, 0), (2, 0.9, 0.1), (1, 0, 0), (1, 0.9, 0.1), (1, 0, 0)])
    assert [u.id for u in results] == [1, 2]
    first = results[0]
    assert first.start == pytest.approx(0.7, abs=0.1)  # 含 0.3 秒前導聲音
    assert first.end == pytest.approx(3.0, abs=0.1)
    assert not first.forced


def test_short_pause_does_not_split():
    results = run(Segmenter(), [(1, 0.9, 0.1), (0.3, 0, 0), (1, 0.9, 0.1), (1, 0, 0)])
    assert len(results) == 1


def test_short_noise_is_ignored():
    segmenter = Segmenter()
    assert run(segmenter, [(1, 0, 0), (0.1, 0.9, 0.5), (1, 0, 0)]) == []
    assert not segmenter.speaking


def test_long_speech_splits_at_quiet_point_without_losing_audio():
    segmenter = Segmenter(SegmentConfig(max_seconds=12))
    results = run(segmenter, [(10, 0.9, 0.5), (0.3, 0.9, 0.01), (4, 0.9, 0.5), (1, 0, 0)])
    assert [u.forced for u in results] == [True, False]
    assert len(results[0].audio) / 16000 == pytest.approx(10.15, abs=0.2)
    assert results[1].start == pytest.approx(len(results[0].audio) / 16000)
    total = sum(len(u.audio) for u in results) / 16000
    assert total == pytest.approx(14.8, abs=0.1)


def test_flush_returns_unfinished_speech():
    segmenter = Segmenter()
    run(segmenter, [(1, 0.9, 0.1)])
    assert segmenter.flush() is not None
    assert segmenter.flush() is None
