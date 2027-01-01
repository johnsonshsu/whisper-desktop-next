# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import sys

from core.models import MODEL_FILES, MODELS, download, find_local

TURBO = MODELS["large-v3-turbo"]


def fill(folder, names=MODEL_FILES):
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_text("x")


def test_existing_model_is_not_downloaded(tmp_path, monkeypatch):
    fill(tmp_path / TURBO.key)
    # 若嘗試匯入下載套件就會失敗，藉此確認沒有連線
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)
    assert download(TURBO, tmp_path) == tmp_path / TURBO.key


def test_other_folder_names_are_found(tmp_path):
    snapshot = (
        tmp_path / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" / "snapshots" / "abc"
    )
    fill(snapshot)
    assert find_local(TURBO, tmp_path) == snapshot


def test_incomplete_model_is_not_used(tmp_path):
    fill(tmp_path / TURBO.key, [n for n in MODEL_FILES if n != "model.bin"])
    assert find_local(TURBO, tmp_path) is None
