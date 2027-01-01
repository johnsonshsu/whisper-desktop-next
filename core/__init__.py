# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""核心邏輯，不依賴任何介面框架。

功能與輸出格式參考 Const-me/Whisper 的 Examples/WhisperDesktop（MPL-2.0）：
https://github.com/Const-me/Whisper
"""

VERSION = "1.0"  # 發布新版時，installer/setup.iss 的 AppVersion 也要一起更新
SAMPLE_RATE = 16000
