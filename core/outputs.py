# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""成品資料夾：依類型分類存放、列出與讀取預覽。"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

PREVIEW_BYTES = 1_000_000  # 文字預覽的上限，避免大型檔案拖慢介面


class Kind(Enum):
    TEXT = ("文字", "text")
    AUDIO = ("音訊", "audio")
    IMAGE = ("圖像", "image")

    def __init__(self, label: str, folder: str):
        self.label = label
        self.folder = folder


@dataclass(frozen=True)
class OutputFile:
    path: Path
    kind: Kind
    size: int
    modified: float


def prepare(root: Path) -> None:
    """建立成品資料夾與各類型的子資料夾。"""
    for kind in Kind:
        (root / kind.folder).mkdir(parents=True, exist_ok=True)


def capture_name(now: dt.datetime) -> str:
    """麥克風擷取的檔名（不含副檔名）。"""
    return f"擷取_{now:%Y-%m-%d_%H%M%S}"


def list_files(root: Path, kind: Kind | None = None) -> list[OutputFile]:
    """列出成品，最新的排在前面；kind 為 None 時包含所有類型。"""
    found = []
    for item in Kind if kind is None else (kind,):
        folder = root / item.folder
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            try:
                if path.is_file():
                    info = path.stat()
                    found.append(OutputFile(path, item, info.st_size, info.st_mtime))
            except FileNotFoundError:  # 列出期間被移走
                continue
    return sorted(found, key=lambda f: (-f.modified, f.path.name))


def read_text(path: Path) -> tuple[str, bool]:
    """回傳（內容, 是否只讀取開頭部分）。"""
    with open(path, "rb") as file:
        data = file.read(PREVIEW_BYTES + 1)
    cut = len(data) > PREVIEW_BYTES
    return data[:PREVIEW_BYTES].decode("utf-8-sig", errors="replace"), cut


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024**2:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024**2:.1f} MB"
