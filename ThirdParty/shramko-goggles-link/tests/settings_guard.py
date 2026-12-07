"""Guard for test modules: a test that reads or writes the user's real settings file fails (train 1.6.3 F1, F5).

The settings file is eyepiece-pc/settings.py's settings_path(): Windows %APPDATA%\\ShramkoGogglesLink, macOS
~/Library/Application Support/ShramkoGogglesLink, Linux $XDG_CONFIG_HOME or ~/.config/shramko-goggles-link. A test that
redirected only APPDATA stayed in tmp on Windows but wrote the real ~/.config file on the hosted Ubuntu runner, so the
guard checks every use of the default path under the Windows and Linux rules on any PC (macOS's rule reads the home
folder, which Windows takes from USERPROFILE: not simulated here; `temp_settings` covers it by patching the folder).

Use in a test module:
    from settings_guard import real_settings_untouched, real_settings_watch  # noqa: F401
`temp_settings(folder)` sends every settings path of the product into `folder` on every OS (also for module fixtures).
"""
import contextlib
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

import pytest

from gui import i18n

SETTINGS = i18n._settings()                   # the module the product (window, autotune) reads and writes with
_DIR = SETTINGS.settings_dir                  # the product's own rule, unpatched
RULES = ('win32', 'linux')


class _Sys:
    """sys with another platform, for one call of the product's rule."""
    def __init__(self, platform):
        self.platform = platform

    def __getattr__(self, name):
        return getattr(sys, name)


def _dir_on(platform):
    with mock.patch.object(SETTINGS, 'sys', _Sys(platform)):
        return _DIR()


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


REAL = SETTINGS.settings_path()               # the user's real file on this OS, before any test patches anything
REAL_DIRS = {p: _norm(_dir_on(p)) for p in RULES}


def is_real(path):
    return _norm(Path(path) if path else SETTINGS.settings_path()) == _norm(REAL)


@contextlib.contextmanager
def temp_settings(folder):
    """Every settings path of the product inside `folder` on every OS (the folder rule and the env it reads)."""
    folder = Path(folder)
    with mock.patch.object(SETTINGS, 'settings_dir', lambda: folder), \
            mock.patch.dict(os.environ, {'APPDATA': str(folder), 'XDG_CONFIG_HOME': str(folder)}):
        yield folder


@pytest.fixture(scope='module', autouse=True)
def real_settings_watch():
    """For the whole module (module fixtures too): uses of the real file are recorded and never reach it."""
    touched = []
    load, save = SETTINGS.load, SETTINGS.save
    spare = Path(tempfile.mkdtemp(prefix='ggl-guard-'))

    def watched_dir():
        leaks = [p for p in RULES if _norm(_dir_on(p)) == REAL_DIRS[p]]
        if leaks:
            touched.append(('default path, real on %s' % '+'.join(leaks), str(REAL)))
            return spare                          # the real folder is never used
        return _DIR()

    def guarded_load(path=None, log=None):
        if is_real(path):
            touched.append(('load', str(REAL)))
            return SETTINGS.defaults()
        return load(path, log)

    def guarded_save(data, path=None):
        if is_real(path):
            touched.append(('save', str(REAL)))
            return False
        return save(data, path)
    with mock.patch.object(SETTINGS, 'settings_dir', watched_dir), mock.patch.object(SETTINGS, 'load', guarded_load), \
            mock.patch.object(SETTINGS, 'save', guarded_save):
        yield touched


@pytest.fixture(autouse=True)
def real_settings_untouched(real_settings_watch):
    """Fails the test (or the module fixture set up for it) that used the real settings file."""
    real = REAL                                   # the file at setup (a test may show the guard a decoy as REAL)
    before = real.stat().st_mtime_ns if real.exists() else None
    yield real_settings_watch
    touched = list(real_settings_watch)
    real_settings_watch.clear()
    after = real.stat().st_mtime_ns if real.exists() else None
    assert not touched, 'this test used the real user settings file: %s' % touched
    assert after == before, 'the real user settings file %s changed during this test' % real
