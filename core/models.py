# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""模型清單、尋找本機模型與下載。"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# 改用一般 HTTP 下載：進度回報較即時，也能在傳輸中途取消（取消後需重新下載該檔案）。
# 必須在匯入 huggingface_hub 之前設定。
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

MODELS_ROOT = Path(r"D:\models\faster-whisper")

MODEL_FILES = (
    "config.json",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.json",
    "model.bin",
)


@dataclass(frozen=True)
class ModelInfo:
    key: str
    label: str
    repo_id: str
    revision: str
    download_bytes: int
    # turbo 沒有針對翻譯任務訓練，要求翻譯時通常仍輸出原語言
    supports_translate: bool


MODELS: dict[str, ModelInfo] = {
    m.key: m
    for m in (
        ModelInfo(
            "large-v3-turbo",
            "large-v3-turbo（速度快，適合即時字幕）",
            "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
            "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
            1_621_665_983,
            False,
        ),
        ModelInfo(
            "large-v3",
            "large-v3（準確度高，支援翻譯成英文）",
            "Systran/faster-whisper-large-v3",
            "edaa852ec7e145841d8ffdb056a99866b5f0a478",
            3_090_835_702,
            True,
        ),
    )
}


class DownloadCancelled(Exception):
    """使用者取消下載。"""


def is_complete(folder: Path) -> bool:
    """下載中的檔案會先放在 .cache，完成後才搬到正式檔名，因此檔案存在即代表完整。"""
    return all(
        (folder / name).is_file() and (folder / name).stat().st_size > 0
        for name in MODEL_FILES
    )


def find_local(info: ModelInfo, root: Path = MODELS_ROOT) -> Path | None:
    """尋找已存在的模型，也接受其他工具常用的資料夾命名。"""
    repo_name = info.repo_id.split("/")[1]
    candidates = [root / info.key, root / repo_name]
    snapshots = root / ("models--" + info.repo_id.replace("/", "--")) / "snapshots"
    if snapshots.is_dir():
        candidates += sorted(snapshots.iterdir())
    return next((c for c in candidates if is_complete(c)), None)


def download(
    info: ModelInfo,
    root: Path = MODELS_ROOT,
    on_progress: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> Path:
    """下載模型並回傳資料夾；已存在時直接回傳，不連線。

    on_progress 收到（已下載位元組數, 總位元組數）。
    """
    existing = find_local(info, root)
    if existing is not None:
        return existing

    from huggingface_hub import hf_hub_download
    from huggingface_hub.utils import tqdm as hf_tqdm

    target = root / info.key
    target.mkdir(parents=True, exist_ok=True)
    finished = 0

    def check_cancel() -> None:
        if should_cancel is not None and should_cancel():
            raise DownloadCancelled

    class _Progress(hf_tqdm):
        """把 tqdm 進度轉給回呼函式，不輸出到主控台（視窗程式沒有 stderr）。"""

        def __init__(self, *args, **kwargs):
            kwargs["file"] = io.StringIO()
            super().__init__(*args, **kwargs)
            # 輸出不是終端機時 tqdm 會停用並停止計數，所以自行累計
            self._received = kwargs.get("initial") or 0

        def update(self, n=1):
            self._received += n
            if on_progress is not None:
                on_progress(
                    min(finished + self._received, info.download_bytes), info.download_bytes
                )
            check_cancel()
            return super().update(n)

    for name in MODEL_FILES:
        check_cancel()
        path = target / name
        if not (path.is_file() and path.stat().st_size > 0):
            hf_hub_download(
                info.repo_id,
                name,
                revision=info.revision,
                local_dir=target,
                tqdm_class=_Progress,
            )
        finished += path.stat().st_size
        if on_progress is not None:
            on_progress(min(finished, info.download_bytes), info.download_bytes)
    return target
