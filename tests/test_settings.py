# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import json
import sys
from pathlib import Path

import pytest

from core import VERSION, settings
from core.settings import Settings


def test_missing_file_gives_defaults(tmp_path):
    loaded = settings.load(tmp_path / "settings.json")
    assert loaded == settings.defaults()
    assert loaded.output_dir == settings.app_dir() / "output"


def test_output_is_beside_the_packaged_exe(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "WhisperDesktopNext.exe"))
    assert settings.default_output_dir() == tmp_path / "output"
    assert settings.settings_file() == tmp_path / "settings.json"


def test_round_trip_stores_only_changes(tmp_path):
    path = tmp_path / "settings.json"
    changed = Settings(tmp_path / "模型", settings.default_output_dir(), "dark")
    settings.save(path, changed)
    assert list(json.loads(path.read_text("utf-8"))) == ["models_dir", "theme"]
    assert settings.load(path) == changed


@pytest.mark.parametrize("content", ["{壞掉", "[]", '{"output_dir": 3}', '{"output_dir": "a"}', '{"theme": 1}'])
def test_invalid_file_is_reported(tmp_path, content):
    path: Path = tmp_path / "settings.json"
    path.write_text(content, "utf-8")
    with pytest.raises(ValueError):
        settings.load(path)


def test_installer_has_the_same_version():
    script = Path(__file__).parent.parent / "installer" / "setup.iss"
    assert f'#define AppVersion "{VERSION}"' in script.read_text("utf-8-sig")
