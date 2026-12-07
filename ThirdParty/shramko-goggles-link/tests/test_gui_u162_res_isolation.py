"""Train 1.6.3 F1: the `appdata` fixture of tests/test_gui_u162_res.py keeps every settings path in tmp_path on
Windows, Linux and macOS (1.6.2 redirected only APPDATA, so Linux wrote the real ~/.config/shramko-goggles-link/
settings.json and a second run failed 4 tests; TN000, PR #160 thread, 06.12). No goggles, no adb, no USB."""
import sys
from pathlib import Path

import pytest
from test_gui_u162_res import appdata  # noqa: F401  (the fixture under test)

from gui import i18n


@pytest.mark.parametrize('platform', ['linux', 'darwin', 'win32'])
def test_appdata_fixture_sends_the_settings_file_to_tmp(platform, appdata, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sys, 'platform', platform)
    p = i18n.settings_path()
    assert Path(appdata) in p.parents, (platform, str(p))
