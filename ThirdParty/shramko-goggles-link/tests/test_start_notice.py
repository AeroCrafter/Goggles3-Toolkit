"""Lane t1-f (R40): the start notice is printed on every start, asks nothing, is logged; texts stay calm.

No device, no USB, no adb: every step after the notice is replaced by a recorder.
"""
import builtins
import hashlib
import io
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import shramko_goggles_link as sl  # noqa: E402


class ReachedServiceMode(Exception):
    pass


class NoStdin(io.StringIO):
    def readline(self, *a):
        raise AssertionError('the start path read the keyboard')

    read = readline


def _forbidden_input(*a, **k):
    raise AssertionError('input() called on the way from start to picture')


def run_main_until_service_mode(monkeypatch, tmp_path, argv=()):
    """main() with a clean APPDATA; stops at the first device step (reach_service_mode)."""
    import deploy_goggles3 as deploy
    out = []
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', *argv])
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
    monkeypatch.setattr(builtins, 'input', _forbidden_input)
    monkeypatch.setattr(sys, 'stdin', NoStdin())
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    # lead 22: the real update check thread used the owner's %LOCALAPPDATA% and GETs the feed after the test
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    calls = []

    def reach(adb, first=True):
        calls.append('service mode')
        raise ReachedServiceMode

    monkeypatch.setattr(sl, 'reach_service_mode', reach)
    monkeypatch.setattr(deploy, 'Adb', lambda *a, **k: object())
    monkeypatch.setattr(deploy, 'find_adb', lambda *a, **k: 'adb-simulated')
    with pytest.raises(ReachedServiceMode):
        sl.main()
    return out, calls


def test_start_path_never_calls_input(monkeypatch, tmp_path):
    out, calls = run_main_until_service_mode(monkeypatch, tmp_path)
    assert calls == ['service mode']
    shown = '\n'.join(out)
    assert sl.start_notice_text() in shown
    assert shown.index(sl.start_notice_text()) == 0          # the notice comes first


def test_old_consent_file_left_alone_and_not_needed(monkeypatch, tmp_path):
    old = tmp_path / 'ShramkoGogglesLink' / 'consent.json'
    old.parent.mkdir(parents=True)
    old.write_text('{"accepted": false, "text_sha256": "old"}', encoding='utf-8')
    before = old.read_bytes()
    _out, calls = run_main_until_service_mode(monkeypatch, tmp_path)
    assert calls == ['service mode'] and old.read_bytes() == before
    assert sorted(p.name for p in old.parent.iterdir()) == ['consent.json']


def test_notice_short_with_terms_and_details_url():
    text = sl.start_notice_text()
    lines = text.splitlines()
    assert 1 <= len(lines) <= 6                       # lines 5-6: the daily update check (contract 6)
    assert lines[0].startswith(f'Shramko Goggles Link {sl.__version__}.')
    assert any('provided as is' in ln and 'own risk' in ln for ln in lines)
    assert sl.DETAILS == sl.PAGE + 'safety/'
    assert sl.DETAILS == 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/'
    assert lines[3].endswith(sl.DETAILS)
    assert lines[-1] == 'To switch this off, start it with --no-update-check.'
    assert '{' not in text and 'yes' not in text.lower().split()


def test_help_carries_the_terms_and_details_url():
    text = sl.usage()
    assert 'provided as is' in text and 'own risk' in text and 'AGPL-3.0' in text
    assert sl.DETAILS in text


def test_log_line_has_version_and_hash(monkeypatch):
    fh = io.StringIO()
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    digest = sl.show_start_notice()
    want = hashlib.sha256(sl.start_notice_text().encode('utf-8')).hexdigest()
    assert digest == want
    logged = fh.getvalue().splitlines()
    assert logged == [f'start notice shown: version {sl.__version__}, text sha256 {want}']


# --- calm texts: the banned phrases of the tone brief (decision 5 and "Voice") -----------------

SCANNED = ['orchestrator/notices.py', 'orchestrator/device_profiles.py', 'shramko_goggles_link.py',
           'README.md', 'docs/warnings.md', 'docs/FAQ.md']
BANNED = ['no root', 'fully reversible', 'no permanent modification', '100% safe', 'cannot harm',
          'read before you']
LATENCY_NUMBER = re.compile(r'\d+(\.\d+)?\s*(ms|milliseconds?)\b|latency[^.\n]{0,30}\d', re.I)
SHOUTING = re.compile(r'\bWARNING\b|\bDANGER\b|⚠')
FUTURE_DATE = re.compile(r'\b(1\.[4-9]|[2-9]\.\d+)(\.\d+)?\b[^.\n]{0,40}\b(20\d\d|january|february|march|april|'
                         r'may|june|july|august|september|october|november|december)\b', re.I)


@pytest.mark.parametrize('rel', SCANNED)
def test_no_banned_phrases(rel):
    text = (ROOT / rel).read_text(encoding='utf-8')
    low = text.lower()
    found = [b for b in BANNED if b in low]
    found += [m.group(0) for rx in (LATENCY_NUMBER, SHOUTING, FUTURE_DATE) for m in rx.finditer(text)]
    assert not found, (rel, found)


def test_scan_catches_a_planted_phrase(tmp_path):
    planted = 'It is FULLY reversible and has 20 ms latency. WARNING'
    low = planted.lower()
    assert any(b in low for b in BANNED)
    assert LATENCY_NUMBER.search(planted) and SHOUTING.search(planted)
    assert FUTURE_DATE.search('Version 1.4 comes in March 2027.')
    assert os.path.isfile(ROOT / 'docs' / 'warnings.md')
