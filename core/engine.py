# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""語音辨識引擎：選擇 CUDA 或 CPU、載入模型、執行辨識。"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from importlib.util import find_spec
from pathlib import Path

import numpy as np

from . import SAMPLE_RATE
from .formats import Segment

# 引導中文輸出繁體。Whisper 的中文標籤不分繁簡，只能以提示詞影響，無法保證。
CHINESE_PROMPT = "以下是繁體中文的句子，使用台灣用語。"


def _preload_cublas() -> None:
    """先載入隨附的 cuBLAS，CTranslate2 之後就能以檔名找到它。"""
    if getattr(sys, "frozen", False):  # 打包後的執行檔
        bases = [str(Path(sys._MEIPASS) / "nvidia")]
    else:
        spec = find_spec("nvidia")
        bases = list(spec.submodule_search_locations or []) if spec else []
    for base in bases:
        folder = Path(base) / "cublas" / "bin"
        for name in ("cublasLt64_12.dll", "cublas64_12.dll"):
            if (folder / name).is_file():
                ctypes.WinDLL(str(folder / name))


def language_names() -> dict[str, str]:
    """Whisper 支援的語言代碼與顯示名稱。"""
    from faster_whisper.tokenizer import _LANGUAGE_CODES

    return {code: LANGUAGE_LABELS.get(code, code) for code in _LANGUAGE_CODES}


class Engine:
    """包裝 WhisperModel。同一時間只執行一個辨識工作。"""

    def __init__(self, model_path: Path, force_cpu: bool = False):
        import ctranslate2
        from faster_whisper import WhisperModel

        self._lock = threading.Lock()
        self.fallback_reason = ""
        self.device = "cpu"
        if not force_cpu:
            try:
                if ctranslate2.get_cuda_device_count() > 0:
                    _preload_cublas()
                    self._model = WhisperModel(
                        str(model_path), device="cuda", compute_type="float16"
                    )
                    self._warm_up()  # cuBLAS 缺少時，到實際運算才會出錯
                    self.device = "cuda"
                    return
            except (RuntimeError, OSError, ValueError) as error:
                self.fallback_reason = str(error)
        # 預設只用 4 個執行緒。實測 24 核心時 16 個最快，全部用滿反而變慢
        threads = min(16, max(4, (os.cpu_count() or 4) * 2 // 3))
        self._model = WhisperModel(
            str(model_path), device="cpu", compute_type="int8", cpu_threads=threads
        )
        self._warm_up()

    def _warm_up(self) -> None:
        """先走過即時辨識的每條路徑；GPU 第一次執行會慢上數秒，不應發生在第一句話。"""
        noise = np.random.default_rng(0).normal(0, 0.01, SAMPLE_RATE).astype(np.float32)
        self.detect_language(noise)
        self.recognize(noise, "zh", False, final=False)
        self.recognize(noise, "zh", False, final=True)

    def detect_language(self, audio: np.ndarray) -> tuple[str, float]:
        with self._lock:
            language, probability, _ = self._model.detect_language(audio)
        return language, probability

    def iter_file(self, audio: np.ndarray, language: str, translate: bool):
        """逐段產生整份音訊的辨識結果。"""
        with self._lock:
            segments, _ = self._model.transcribe(
                audio,
                language=language,
                task="translate" if translate else "transcribe",
                initial_prompt=_prompt(language, translate),
            )
            for s in segments:
                yield Segment(s.start, s.end, s.text)

    def recognize(
        self, audio: np.ndarray, language: str, translate: bool, final: bool
    ) -> str:
        """辨識一小段語音，供即時字幕使用。"""
        prompt = _prompt(language, translate)
        with self._lock:
            segments, _ = self._model.transcribe(
                audio,
                language=language,
                task="translate" if translate else "transcribe",
                initial_prompt=prompt,
                beam_size=5 if final else 1,
                # 暫定字幕不重試，讓運算時間可預期
                temperature=(0.0, 0.2, 0.4) if final else 0.0,
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            text = "".join(s.text for s in segments).strip()
        # 聲音太短或不清楚時，模型可能直接複誦提示詞
        if prompt and _plain(text) and _plain(text) in _plain(prompt):
            return ""
        # 話還沒說完時，模型仍習慣補上句號
        return text if final else text.rstrip("。.")


def _plain(text: str) -> str:
    return "".join(c for c in text if c.isalnum())


def _prompt(language: str, translate: bool) -> str | None:
    return CHINESE_PROMPT if language == "zh" and not translate else None


LANGUAGE_LABELS = {
    "zh": "中文", "en": "英文", "ja": "日文", "ko": "韓文", "yue": "粵語",
    "fr": "法文", "de": "德文", "es": "西班牙文", "pt": "葡萄牙文", "it": "義大利文",
    "ru": "俄文", "vi": "越南文", "th": "泰文", "id": "印尼文", "ms": "馬來文",
    "tl": "他加祿文", "nl": "荷蘭文", "pl": "波蘭文", "tr": "土耳其文", "ar": "阿拉伯文",
    "hi": "印地文", "uk": "烏克蘭文", "sv": "瑞典文", "da": "丹麥文", "no": "挪威文",
    "nn": "新挪威文", "fi": "芬蘭文", "is": "冰島文", "cs": "捷克文", "sk": "斯洛伐克文",
    "sl": "斯洛維尼亞文", "hu": "匈牙利文", "ro": "羅馬尼亞文", "bg": "保加利亞文",
    "el": "希臘文", "he": "希伯來文", "fa": "波斯文", "ur": "烏爾都文", "bn": "孟加拉文",
    "ta": "坦米爾文", "te": "泰盧固文", "ml": "馬拉雅拉姆文", "kn": "坎那達文",
    "mr": "馬拉提文", "gu": "古吉拉特文", "pa": "旁遮普文", "ne": "尼泊爾文",
    "si": "僧伽羅文", "my": "緬甸文", "km": "高棉文", "lo": "寮文", "mn": "蒙古文",
    "bo": "藏文", "hr": "克羅埃西亞文", "sr": "塞爾維亞文", "bs": "波士尼亞文",
    "mk": "馬其頓文", "sq": "阿爾巴尼亞文", "lt": "立陶宛文", "lv": "拉脫維亞文",
    "et": "愛沙尼亞文", "be": "白俄羅斯文", "ca": "加泰隆尼亞文", "gl": "加利西亞文",
    "eu": "巴斯克文", "cy": "威爾斯文", "br": "布列塔尼文", "ga": "愛爾蘭文",
    "af": "南非荷蘭文", "sw": "史瓦希里文", "am": "阿姆哈拉文", "so": "索馬利文",
    "ha": "豪薩文", "yo": "約魯巴文", "sn": "紹納文", "ln": "林加拉文",
    "mg": "馬拉加斯文", "mi": "毛利文", "haw": "夏威夷文", "jw": "爪哇文",
    "su": "巽他文", "la": "拉丁文", "sa": "梵文", "yi": "意第緒文", "lb": "盧森堡文",
    "fo": "法羅文", "oc": "奧克文", "mt": "馬爾他文", "hy": "亞美尼亞文",
    "ka": "喬治亞文", "az": "亞塞拜然文", "kk": "哈薩克文", "uz": "烏茲別克文",
    "tg": "塔吉克文", "tk": "土庫曼文", "tt": "韃靼文", "ba": "巴什基爾文",
    "ps": "普什圖文", "sd": "信德文", "as": "阿薩姆文", "ht": "海地克里奧文",
}
