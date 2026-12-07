"""Fix D8 (live 21c): after a session whose browser the dead-man step ended by a kill, the next --web360 start showed
Chrome's "Restore pages? Chrome didn't shut down correctly" box over the 360 picture.

The next start is clean in OUR profile only: before the launch the profile's last exit is marked clean
(`profile.exit_type` "Normal" in `<profile>/Default/Preferences`), and the launch command carries
`--hide-crash-restore-bubble`. A Preferences file that is missing, cut or not JSON never stops the launch.

Headless only, temporary profiles under U:/Temp (never the user's profile); the real browser of this PC when there is
one (Chrome, else Edge), else the browser tests skip. The box itself is seen only on a real screen (live run)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
from web360 import browser as wb  # noqa: E402

_EXE = wb.find_browser()
# Chrome and Edge both when installed: the same Preferences key and switch are checked on each
_EXES = [e for e in dict.fromkeys(
    [_EXE] + [os.path.join(os.environ.get(r) or '', *p) for r in ('PROGRAMFILES', 'PROGRAMFILES(X86)')
              for p in (('Google', 'Chrome', 'Application', 'chrome.exe'),
                        ('Microsoft', 'Edge', 'Application', 'msedge.exe'))]) if e and os.path.isfile(e)]
_FAKE = os.path.join(ROOT, 'tests', 'web360_fixture', 'fake_browser.py')


@pytest.fixture
def tmpdir_u():
    root = 'U:/Temp/goggles-video/web360-tests' if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    d = tempfile.mkdtemp(prefix='d8-', dir=root)
    yield d
    for prof in [os.path.join(d, n) for n in os.listdir(d)]:
        for pid in wb.process_ids_with_profile(prof):
            wb.Browser._kill_tree(pid)
    shutil.rmtree(d, ignore_errors=True)


def _prefs(prof):
    with open(os.path.join(prof, 'Default', 'Preferences'), encoding='utf-8') as f:
        return json.load(f)


def _spy_popen(monkeypatch, prof, seen):
    """Record the launch command and the profile's Preferences at the moment the browser process is created."""
    real = subprocess.Popen

    def spy(args, *a, **k):
        if isinstance(args, (list, tuple)) and any(str(x).startswith('--user-data-dir=') for x in args):
            try:
                p = _prefs(prof)
                p = p.get('profile', {}) if isinstance(p, dict) else {'not a dict': p}
            except (OSError, ValueError) as e:
                p = {'unreadable': str(e)}
            seen.append((list(args), p))
        return real(args, *a, **k)
    monkeypatch.setattr(wb.subprocess, 'Popen', spy)


@pytest.mark.skipif(not _EXES, reason='no Chrome or Edge found')
@pytest.mark.parametrize('exe', _EXES or [None], ids=lambda e: os.path.basename(e or 'none'))
def test_kill_ended_session_then_next_start_is_clean(tmpdir_u, monkeypatch, exe):
    prof = os.path.join(tmpdir_u, 'web360-profile')
    b = wb.Browser.launch(prof, headless=True, exe=exe)
    try:
        # the browser marks a running profile "Crashed" until a clean exit: wait until it has written that
        end = time.monotonic() + 20
        state = None
        while time.monotonic() < end:
            try:
                state = _prefs(prof).get('profile', {}).get('exit_type')
            except (OSError, ValueError):
                state = None
            if state == 'Crashed':
                break
            time.sleep(0.2)
        assert state == 'Crashed', state
        b.end_now()                                 # the product's dead-man kill path
        b.proc.wait(15)
    finally:
        b.close()
    time.sleep(0.5)
    assert _prefs(prof)['profile']['exit_type'] == 'Crashed'     # what made the box appear on the next start
    seen = []
    _spy_popen(monkeypatch, prof, seen)
    b2 = wb.Browser.launch(prof, headless=True, exe=exe)
    try:
        assert b2.port and getattr(b2, 'profile_note', None) is None
    finally:
        b2.close()
    args, p = seen[0]
    print('\nexe', os.path.basename(exe), 'at launch exit_type', p.get('exit_type'), 'exited_cleanly',
          p.get('exited_cleanly'), 'switch', '--hide-crash-restore-bubble' in args)
    assert p.get('exit_type') == 'Normal' and p.get('exited_cleanly') is True, p
    assert '--hide-crash-restore-bubble' in args, args
    assert any(a == '--user-data-dir=' + os.path.abspath(prof) for a in args)


@pytest.mark.skipif(os.name != 'nt', reason='the fake browser wrapper is a .cmd (Windows)')
@pytest.mark.parametrize('content', [None, b'{"profile":{"exit_type":"Cra', b'not json \x00\xff', b'[1,2]'])
def test_bad_or_missing_preferences_never_stop_the_launch(tmpdir_u, monkeypatch, content):
    cmd = os.path.join(tmpdir_u, 'fakebrowser.cmd')
    with open(cmd, 'w', encoding='ascii') as f:
        f.write('@"%s" -X utf8 "%s" %%*\r\n' % (sys.executable, _FAKE))
    prof = os.path.join(tmpdir_u, 'web360-profile')
    path = os.path.join(prof, 'Default', 'Preferences')
    if content is not None:
        os.makedirs(os.path.dirname(path))
        with open(path, 'wb') as f:
            f.write(content)
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'normal')
    seen = []
    _spy_popen(monkeypatch, prof, seen)
    b = wb.Browser.launch(prof, headless=True, exe=cmd, start_timeout=30)
    try:
        assert b.port and '--hide-crash-restore-bubble' in seen[0][0], seen
        note = getattr(b, 'profile_note', None)
        if content is None:
            assert note is None and not os.path.exists(path)     # nothing invented in a fresh profile
        else:
            assert note and len(note.splitlines()) == 1, note   # the reason, one line; the launch went on
            with open(path, 'rb') as f:
                assert f.read() == content          # a file we cannot read is left as it was
    finally:
        b.close()


def test_mark_clean_exit_keeps_other_settings(tmpdir_u):
    prof = os.path.join(tmpdir_u, 'p')
    os.makedirs(os.path.join(prof, 'Default'))
    with open(os.path.join(prof, 'Default', 'Preferences'), 'w', encoding='utf-8') as f:
        json.dump({'profile': {'exit_type': 'Crashed', 'exited_cleanly': False, 'name': 'x'}, 'zoom': {'a': 1}}, f)
    assert wb.mark_clean_exit(prof) is None
    p = _prefs(prof)
    assert p == {'profile': {'exit_type': 'Normal', 'exited_cleanly': True, 'name': 'x'}, 'zoom': {'a': 1}}
    assert not os.path.exists(os.path.join(prof, 'Default', 'Preferences.ggl-tmp'))
