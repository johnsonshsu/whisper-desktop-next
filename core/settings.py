# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""使用者設定，存放在執行檔旁的 settings.json。"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .models import MODELS_ROOT


def app_dir() -> Path:
    """執行檔所在的資料夾；從原始碼執行時為專案根目錄。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def settings_file() -> Path:
    return app_dir() / "settings.json"


def default_output_dir() -> Path:
    return app_dir() / "output"


@dataclass(frozen=True)
class Settings:
    models_dir: Path
    output_dir: Path
    theme: str | None = None  # None 代表使用預設的佈景主題


def defaults() -> Settings:
    return Settings(MODELS_ROOT, default_output_dir())


def load(path: Path) -> Settings:
    """讀取設定；檔案不存在時使用預設值，內容無效時發生 ValueError。"""
    base = defaults()
    if not path.is_file():
        return base
    data = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("設定檔的格式不正確。")

    def folder(key: str, default: Path) -> Path:
        value = data.get(key)
        if value is None:
            return default
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError(f"設定檔中的 {key} 不是完整的資料夾路徑。")
        return Path(value)

    theme = data.get("theme")
    if theme is not None and not isinstance(theme, str):
        raise ValueError("設定檔中的 theme 不是文字。")
    return Settings(
        folder("models_dir", base.models_dir), folder("output_dir", base.output_dir), theme
    )


def save(path: Path, settings: Settings) -> None:
    """只寫入與預設值不同的項目，程式資料夾搬移後預設位置仍然正確。"""
    base = defaults()
    data = {
        key: str(getattr(settings, key))
        for key in ("models_dir", "output_dir", "theme")
        if getattr(settings, key) != getattr(base, key)
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
