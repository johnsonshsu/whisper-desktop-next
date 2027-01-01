# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""PyInstaller 設定：python -m PyInstaller --noconfirm packaging/app.spec"""

import importlib.metadata
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
SITE = ROOT / ".venv" / "Lib" / "site-packages"
CUBLAS = SITE / "nvidia" / "cublas" / "bin"

# 只供開發使用，不會隨程式散布
DEV_ONLY = {
    "altgraph", "iniconfig", "pefile", "pip", "pluggy", "pygments", "pyinstaller",
    "pyinstaller-hooks-contrib", "pytest", "pywin32-ctypes", "setuptools", "hf-xet",
    "nvidia-cuda-nvrtc-cu12",
}


def license_files():
    """收集各套件的授權檔，放到 licenses/套件名稱/。"""
    found = []
    for dist in importlib.metadata.distributions():
        name = dist.metadata["Name"].lower().replace("_", "-")
        if name in DEV_ONLY:
            continue
        for file in dist.files or []:
            if any(word in file.name.upper() for word in ("LICEN", "COPYING", "NOTICE")):
                found.append((str(dist.locate_file(file)), f"licenses/{name}"))
    return found


analysis = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[
        *collect_dynamic_libs("ctranslate2"),
        # 程式會從這個位置預先載入，見 core/engine.py
        *((str(CUBLAS / name), "nvidia/cublas/bin")
          for name in ("cublas64_12.dll", "cublasLt64_12.dll")),
    ],
    datas=[
        *collect_data_files("faster_whisper"),
        *license_files(),
        (str(ROOT / "LICENSE"), "."),
        (str(ROOT / "README.md"), "."),
    ],
    excludes=["tkinter", "pytest", "hf_xet", "setuptools", "pip"],
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    exclude_binaries=True,
    name="WhisperDesktopNext",
    console=False,
    upx=False,
)
COLLECT(exe, analysis.binaries, analysis.datas, name="WhisperDesktopNext", upx=False)
