# Whisper 語音辨識（桌面版）

把影音檔轉成文字或字幕，也能把麥克風的聲音即時轉成字幕的 Windows 桌面程式。

本專案以 Python 重新實作 [Const-me/Whisper](https://github.com/Const-me/Whisper) 的
`Examples/WhisperDesktop`，辨識引擎改用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)，
並重新設計即時辨識流程以縮短延遲。

## 功能

- **模型：** large-v3 與 large-v3-turbo
- **語言：** 自動偵測，或手動指定 100 種語言
- **檔案轉錄：** 顯示進度、可中途停止、可翻譯成英文
- **輸出格式：** 純文字、含時間戳記文字、SRT、WebVTT
- **麥克風擷取：** 選擇裝置、即時字幕、存檔、附加到既有檔案、時間戳記、儲存錄音
- **成品：** 依文字、音訊、圖像分類存放，可瀏覽列表、預覽內容與下載
- **設定：** 指定模型資料夾與成品資料夾、切換佈景主題
- **運算裝置：** 有 NVIDIA GPU 時使用 CUDA，否則自動改用 CPU

## 安裝

### 使用安裝檔

從 [Releases](../../releases/latest) 下載並執行 `WhisperDesktopNext-Setup.exe`（約 566 MB，安裝後約 1.1 GB）。適用 64 位元 Windows 10 或 11，
不需要 Python，也不需要系統管理員權限。預設安裝到 `D:\ai\apps\WhisperDesktopNext`，可在安裝時更改。

- 安裝檔沒有數位簽章，第一次執行時 Windows 可能顯示「Windows 已保護您的電腦」。
- 安裝檔不含模型。模型預設放在 `D:\models\faster-whisper`；電腦沒有 D 槽時，請先到程式的「設定」指定其他位置。
- 從 Windows「設定 → 應用程式」解除安裝；不會刪除模型、成品與設定檔。

### 從原始碼執行

需要 64 位元 Windows 10 或 11，以及 **Python 3.12**。Python 3.15 目前無法使用，因為
`onnxruntime` 還沒有對應的版本。

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

安裝約需下載 825 MB，其中 568 MB 是 NVIDIA cuBLAS。沒有 NVIDIA GPU 時，可先刪除
`requirements.txt` 中的 `nvidia-cublas-cu12`。不需要另外安裝 CUDA Toolkit、cuDNN 或 FFmpeg。

## 啟動

```powershell
.venv\Scripts\python.exe -m desktop
```

不想看到主控台視窗時，把 `python.exe` 換成 `pythonw.exe`。

## 使用方式

### 載入模型

選擇模型後按「載入模型」。模型預設放在 `D:\models\faster-whisper`，已存在時直接載入，不會重複下載；
找不到時會先詢問再下載。

| 模型 | 下載大小 | 適合用途 |
|---|---|---|
| large-v3-turbo | 1.62 GB | 即時字幕、快速轉錄 |
| large-v3 | 3.09 GB | 重視準確度、翻譯成英文 |

turbo 沒有針對翻譯任務訓練，因此選用 turbo 時會停用「翻譯成英文」。

### 設定

按右上角的「設定」可以指定兩個資料夾並切換佈景主題。資料夾旁的「開啟」會以檔案總管顯示：

| 項目 | 預設位置 |
|---|---|
| 模型資料夾 | `D:\models\faster-whisper`，下方會列出各模型是否已存在 |
| 成品資料夾 | 執行檔所在資料夾下的 `output`；從原始碼執行時為專案根目錄下的 `output` |

更改位置不會搬移或刪除既有的檔案。

佈景主題有白底黑字（預設）、黑底白字，以及對比較柔和的深灰、藍灰與米色。選擇後會立即預覽，
按「儲存」才會保留，按「取消」則還原。

設定存放在執行檔旁的 `settings.json`。

### 麥克風擷取

1. 選擇錄音裝置與語言。已知語言時建議手動指定，可避免短句誤判並減少運算。
2. 需要存檔時勾選「存成文字檔」。「輸出檔案」留空時，會以日期時間命名並存到成品資料夾；也可以自行指定檔案。
   「附加到既有檔案」會保留原內容；取消勾選時，會先詢問才覆寫既有檔案。
   勾選「儲存錄音」會另外把聲音存成 WAV（16 kHz 單聲道，每小時約 115 MB）。
3. 按「開始擷取」。下方顯示說話中的**暫定字幕**，內容會持續修正；停頓後，**確定字幕**會加到上方。
   只有確定字幕會存檔。

狀態燈：「語音活動」表示偵測到說話；「辨識中」表示正在運算；「運算落後」表示確定字幕正在排隊。

### 檔案轉錄

選擇來源檔案、語言與輸出格式後按「開始轉錄」。中途停止時會保留並儲存已完成的部分。
「儲存位置」可選成品資料夾（預設）、來源檔案的資料夾，或自行指定。

### 成品

| 子資料夾 | 內容 |
|---|---|
| `text` | 純文字、SRT、WebVTT |
| `audio` | 麥克風錄音 |
| `image` | 圖像。語音辨識不會產生圖像，這裡供自行放入的圖片使用 |

「成品」分頁會列出這些檔案，可依類型篩選。選取檔案後，右側會顯示文字或圖像，音訊則可以播放；
麥克風擷取期間不能播放。「下載（另存新檔）」會複製一份到指定的位置。

## 即時辨識如何縮短延遲

原版設定 `minDuration = 7`、`maxDuration = 11`，要累積數秒聲音才辨識一次，其 README 說明延遲約
5～10 秒。本專案改為：

1. 每 32 毫秒以 Silero VAD 判斷是否有人說話。
2. 說話中約每 0.4 秒辨識目前的語句，更新暫定字幕。
3. 停頓 0.5 秒後辨識整句，輸出確定字幕。
4. 連續說話達 12 秒仍未停頓時，在最後 4 秒中音量最低處切段。

運算跟不上時：

- 暫定工作只保留最新一筆，過時的直接略過；單次辨識超過 2 秒時停用暫定字幕。
- 確定字幕優先處理且不會略過；排隊時會合併成一次運算，以便追上進度。

相關數值在 [core/live.py](core/live.py) 與 [core/vad.py](core/vad.py) 開頭。縮短 `end_silence`
能更快得到確定字幕，但句子較容易被切斷。

## 延遲實測

測試電腦：RTX 5090 筆電版 24 GB、Core Ultra 9 290HX Plus。表中為中位數／P95，單位為毫秒。

| 模型與裝置 | 開始說話 → 第一個暫定字幕 | 暫定字幕落後聲音 | 說完 → 確定字幕 | 略過的暫定辨識 |
|---|---|---|---|---|
| large-v3-turbo，GPU | 553／561 | 167／191 | 631／692 | 0 次 |
| large-v3，GPU | 607／659 | 259／336 | 760／1081 | 0 次 |
| large-v3-turbo，CPU | 3263（僅 1 次） | 3085（僅 2 次） | 3567／5561 | 61 次 |
| large-v3，CPU | 3790（僅 1 次） | 3406（僅 1 次） | 4604／5100 | 62 次 |

- 「說完 → 確定字幕」已包含 0.5 秒的停頓判斷。
- GPU 測試使用 57 秒中英文語音共 11 句，自動偵測語言；CPU 測試使用 35 秒中文語音共 6 句，指定中文。
- CPU 每次辨識約需 3～5 秒，會自動停用暫定字幕，只適合輸出確定字幕，不適合即時字幕。
- 連續說話不停頓時，確定字幕要等到切段才會輸出；23 秒的測試中最久為 2.3 秒，期間暫定字幕仍持續更新。
- 測試音訊由 Windows 語音合成產生，依實際播放速度送入與麥克風相同的流程。結果不含麥克風驅動程式
  與畫面更新的延遲；真人說話、背景噪音或其他程式同時使用 GPU 時，數據會不同。

自行量測：

```powershell
.venv\Scripts\python.exe -m tools.measure_latency 音訊檔.wav --show
```

加上 `--model large-v3` 可更換模型，`--cpu` 可強制使用 CPU。

## 已知限制

- Whisper 的中文不分繁體與簡體。程式以提示詞引導輸出繁體，但無法保證每次都有效。
- 暫定字幕是根據不完整的語句推測，內容可能有誤，請以確定字幕為準。
- 取消下載模型後，下次會重新下載尚未完成的檔案。

## 專案結構

```
core/      核心邏輯，不依賴介面框架
desktop/   PySide6 介面
tests/     單元測試
tools/     延遲量測、命令列下載模型
packaging/ PyInstaller 執行檔設定
installer/ Inno Setup 安裝程式設定
```

執行測試：

```powershell
.venv\Scripts\python.exe -m pytest
```

## 製作安裝檔

需要 [Inno Setup 7](https://jrsoftware.org/isinfo.php)，並先完成「從原始碼執行」的安裝步驟。

```powershell
.venv\Scripts\python.exe -m pip install -r packaging\requirements.txt
```

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm packaging\app.spec
```

```powershell
& "C:\Program Files\Inno Setup 7\ISCC.exe" "installer\setup.iss"
```

Inno Setup 若安裝在其他位置，請調整 `ISCC.exe` 的路徑。成品是 `dist\WhisperDesktopNext-Setup.exe`。

## 授權與來源

本專案採用 [Mozilla Public License 2.0](LICENSE)，與原專案相同。

- 原專案：[Const-me/Whisper](https://github.com/Const-me/Whisper)，作者 const.me，MPL-2.0。
  本專案參考 `1ce7399` 版的 `Examples/WhisperDesktop` 與 `Whisper/Whisper/ContextImpl.capture.cpp`，
  沿用其功能、輸出格式與操作檢查，並以 Python 重新撰寫。
- faster-whisper、CTranslate2、Silero VAD 與兩個模型皆為 MIT 授權。
- PySide6 採用 LGPL-3.0；NVIDIA cuBLAS 依 NVIDIA 的授權條款使用。
- 安裝檔包含上述元件，各套件的授權全文位於安裝資料夾的 `_internal\licenses`。依 MPL-2.0 散布安裝檔時，
  請一併告知對方如何取得本專案的原始碼。
