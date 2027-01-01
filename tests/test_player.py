# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""以假的音效裝置測試播放，不會真的發出聲音。"""

import threading

import numpy as np

from core import player
from core.audio import WavWriter


class FakeStream:
    def __init__(self, gate=None, **options):
        self.frames, self.aborted, self.gate = 0, False, gate

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def write(self, block):
        self.frames += len(block)
        if self.gate is not None:
            self.gate.wait(5)

    def abort(self):
        self.aborted = True


def make_wav(path, seconds):
    writer = WavWriter(path)
    for _ in range(round(seconds * 10)):
        writer.write(np.zeros(1600, np.float32))
    writer.close()


def use(monkeypatch, stream):
    monkeypatch.setattr(player.sd, "OutputStream", lambda **options: stream)


def test_plays_whole_file(monkeypatch, tmp_path):
    make_wav(tmp_path / "a.wav", 2)
    stream, positions, finished = FakeStream(), [], []
    use(monkeypatch, stream)
    p = player.Player(tmp_path / "a.wav", lambda *v: positions.append(v), finished.append)
    p.start()
    p._thread.join(10)
    assert finished == [""]
    assert abs(stream.frames - 2 * player.PLAY_RATE) < 200
    assert abs(positions[-1][0] - 2) < 0.01 and abs(positions[-1][1] - 2) < 0.01


def test_stop_ends_early(monkeypatch, tmp_path):
    make_wav(tmp_path / "a.wav", 5)
    gate, started = threading.Event(), threading.Event()
    stream, finished = FakeStream(gate), []
    use(monkeypatch, stream)
    p = player.Player(tmp_path / "a.wav", lambda *v: None, finished.append)
    original = stream.write
    stream.write = lambda block: (started.set(), original(block))
    p.start()
    assert started.wait(5)
    p._stop.set()
    gate.set()
    p.stop()
    assert stream.aborted and finished == [""]
    assert stream.frames < player.PLAY_RATE


def test_broken_file_is_reported(monkeypatch, tmp_path):
    path = tmp_path / "壞檔.wav"
    path.write_bytes(b"not audio")
    use(monkeypatch, FakeStream())
    finished = []
    p = player.Player(path, lambda *v: None, finished.append)
    p.start()
    p._thread.join(10)
    assert "無法播放" in finished[0]
