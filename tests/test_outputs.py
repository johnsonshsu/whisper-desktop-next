# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import datetime as dt
import os

from core import outputs
from core.outputs import Kind


def put(root, kind, name, content=b"x", modified=1000):
    path = root / kind.folder / name
    path.write_bytes(content)
    os.utime(path, (modified, modified))
    return path


def test_prepare_creates_folders_and_keeps_files(tmp_path):
    root = tmp_path / "output"
    outputs.prepare(root)
    kept = put(root, Kind.TEXT, "a.txt")
    outputs.prepare(root)
    assert sorted(p.name for p in root.iterdir()) == ["audio", "image", "text"]
    assert kept.read_bytes() == b"x"


def test_list_is_newest_first_and_filtered(tmp_path):
    outputs.prepare(tmp_path)
    put(tmp_path, Kind.TEXT, "舊.srt", modified=1000)
    put(tmp_path, Kind.AUDIO, "新.wav", b"12345", modified=3000)
    put(tmp_path, Kind.IMAGE, "中.png", modified=2000)
    (tmp_path / "text" / "子資料夾").mkdir()
    assert [f.path.name for f in outputs.list_files(tmp_path)] == ["新.wav", "中.png", "舊.srt"]
    (audio,) = outputs.list_files(tmp_path, Kind.AUDIO)
    assert (audio.kind, audio.size) == (Kind.AUDIO, 5)


def test_missing_folder_is_empty(tmp_path):
    assert outputs.list_files(tmp_path / "不存在") == []


def test_read_text_limits_large_files(tmp_path, monkeypatch):
    path = tmp_path / "a.txt"
    path.write_bytes("\ufeff第一行\r\n".encode())
    assert outputs.read_text(path) == ("第一行\r\n", False)
    monkeypatch.setattr(outputs, "PREVIEW_BYTES", 6)
    assert outputs.read_text(path) == ("第", True)


def test_names_and_sizes():
    assert outputs.capture_name(dt.datetime(2027, 1, 2, 3, 4, 5)) == "擷取_2027-01-02_030405"
    assert [outputs.format_size(n) for n in (5, 2048, 3 * 1024**2)] == ["5 B", "2.0 KB", "3.0 MB"]
