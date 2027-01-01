# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import pytest

from core.formats import BOM, CaptureWriter, OutputFormat, Segment, format_time, render, save

SEGMENTS = [Segment(0.0, 1.5, " 你好"), Segment(3661.25, 3662.0, "world ")]


def test_format_time():
    assert format_time(3661.25) == "01:01:01.250"
    assert format_time(0.9996, comma=True) == "00:00:01,000"


@pytest.mark.parametrize(
    "fmt, expected",
    [
        (OutputFormat.TEXT, "你好\r\nworld\r\n"),
        (
            OutputFormat.TEXT_TIMESTAMPS,
            "[00:00:00.000 --> 00:00:01.500]  你好\r\n[01:01:01.250 --> 01:01:02.000]  world\r\n",
        ),
        (
            OutputFormat.SRT,
            "1\r\n00:00:00,000 --> 00:00:01,500\r\n你好\r\n\r\n"
            "2\r\n01:01:01,250 --> 01:01:02,000\r\nworld\r\n\r\n",
        ),
        (
            OutputFormat.VTT,
            "WEBVTT\r\n\r\n00:00:00.000 --> 00:00:01.500\r\n你好\r\n\r\n"
            "01:01:01.250 --> 01:01:02.000\r\nworld\r\n\r\n",
        ),
    ],
)
def test_render(fmt, expected):
    assert render(SEGMENTS, fmt) == expected


def test_save_has_single_bom(tmp_path):
    save(tmp_path / "a.srt", SEGMENTS, OutputFormat.SRT)
    data = (tmp_path / "a.srt").read_bytes()
    assert data.startswith(BOM) and data.count(BOM) == 1


def test_capture_append_keeps_old_content(tmp_path):
    path = tmp_path / "c.txt"
    for text in ("第一次", "第二次"):
        writer = CaptureWriter(path, append=True, timestamps=False)
        writer.write(Segment(0, 1, text))
        writer.close()
    assert path.read_bytes() == BOM + "第一次\r\n第二次\r\n".encode()


def test_capture_overwrite_with_timestamps(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text("舊內容", encoding="utf-8")
    writer = CaptureWriter(path, append=False, timestamps=True)
    writer.write(Segment(1, 2, "新內容"))
    writer.close()
    lines = path.read_text("utf-8-sig").splitlines()
    assert lines[0].startswith("==== 擷取時間 ")
    assert lines[1] == "[00:00:01.000 --> 00:00:02.000]  新內容"
