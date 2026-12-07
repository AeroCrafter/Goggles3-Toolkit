"""Defect E (live smoke 02.12, rule E): never judge the goggles by what the PC's shell cannot see.

Under enforcing the PC's root shell (u:r:su:s0) cannot see processes of other domains: pidof finds no
dji_glasses at all once the watchdog has set the protection back. The stop then takes the watchdog's own
verdict from its log (its LAST act) instead of printing the recovery block after a 10 s wait.
Fake adb only."""
import re
from pathlib import Path

import pytest

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deploy_guard import vendor_adb

WD_SH = Path(__file__).resolve().parents[1] / 'goggles-mods' / 'dist' / 'natartos_watchdog.sh'
BLIND = {'svc': 'running', 'loop': [], 'ours': [], 'stock': []}
LOG_RX = r'^tail -n \d+ /data/local/tmp/natartos_watchdog\.log'

GOOD_ACT = ['07:40:01 watching (pid 4242): no keep-alive 45 s (90 s before the first), no client 60 s',
            '07:41:10 first keep-alive after 3 s',
            '07:45:00 acting: stop request from the PC',
            '07:45:00 receiver stopped',
            '07:45:02 the goggles run their own dji_glasses again',
            '07:45:02 /vendor is read-only',
            '07:45:02 SELinux state at 0x8C3E0000 set back to enforcing',
            '07:45:02 done: the goggles are back in their own state']
BAD_ACT = ['07:50:00 acting: stop request from the PC',
           '07:50:00 receiver stopped',
           "07:50:10 WARNING: the goggles' own dji_glasses did not come back; power the goggles off and on",
           '07:50:10 /vendor is read-only',
           '07:50:10 done: the goggles are back in their own state']


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    sleeps = []
    monkeypatch.setattr(dg.time, 'sleep', lambda s: sleeps.append(s))
    return sleeps


def adb_with(ui=BLIND, log_lines=(), getenforce=None):
    adb = FakeAdb(ui=dict(ui))
    adb.handlers.append((LOG_RX, lambda m: ''.join(ln + '\n' for ln in log_lines)))
    if getenforce is not None:
        adb.handlers.append((r'^getenforce', lambda m: getenforce))
    return adb


def run(adb):
    lines, said = [], []
    ok = dg.restore_stock_ui(adb, log=lines.append, warn=said.append)
    return ok, '\n'.join(lines), '\n'.join(said)


# -- blind: enforcing, service running, nothing visible -----------------------------------------
def test_blind_good_verdict_calm_line_no_recovery_no_wait(clean):
    adb = adb_with(log_lines=GOOD_ACT)
    ok, out, said = run(adb)
    assert ok is True
    assert dg.BLIND_OK in out and 'confirmed' in out
    assert 'RECOVERY' not in out + said and 'did not bring' not in out and said == ''
    assert clean == []                                   # decided at the first read, no sleep at all
    assert sum(c.startswith('echo svc=') for c in adb.calls) == 1
    assert 'start dji_glasses' not in adb.calls and not any(c.startswith('kill') for c in adb.calls)


def test_blind_when_getenforce_is_denied(clean):
    adb = adb_with(log_lines=GOOD_ACT, getenforce="getenforce: Couldn't get enforcing status: Permission denied\n")
    ok, out, said = run(adb)
    assert ok is True and dg.BLIND_OK in out and said == '' and clean == []


def test_blind_watchdog_warning_gives_recovery(clean):
    adb = adb_with(log_lines=GOOD_ACT[:3] + BAD_ACT[1:])
    ok, out, said = run(adb)
    assert ok is False
    assert dg.BLIND_BAD in said and 'RECOVERY-TEXT power-cycle' in said
    assert dg.BLIND_OK not in out and clean == []


def test_blind_no_verdict_calm_line_no_recovery(clean):
    adb = adb_with(log_lines=[])
    ok, out, said = run(adb)
    assert ok is False
    assert dg.BLIND_UNKNOWN in out and said == dg.BLIND_UNKNOWN
    assert 'RECOVERY' not in out + said and 'did not bring' not in out and clean == []


@pytest.mark.parametrize('sel_line', [
    '07:50:10 SELinux: no restore file (this session did not switch it, or the PC already set it back): '
    'nothing written',
    '07:50:10 SELinux report (nothing written): address=0x8C3E0000 read=0x00000001, expected 0x00000000',
])
def test_blind_watchdog_warning_from_an_enforcing_act_is_no_verdict(clean, sel_line):
    """Adversary review: a session that never got to permissive (firmware not supported, the write never
    took effect). The watchdog's own check ran under enforcing, as blind as the PC: its WARNING is no
    verdict. Calm line, no recovery block."""
    adb = adb_with(log_lines=GOOD_ACT[:1] + BAD_ACT[:4] + [sel_line] + BAD_ACT[4:])
    ok, out, said = run(adb)
    assert ok is False
    assert dg.BLIND_UNKNOWN in out and said == dg.BLIND_UNKNOWN
    assert dg.BLIND_BAD not in out + said and 'RECOVERY' not in out + said and clean == []


def test_unswitched_session_stop_prints_no_recovery(clean):
    """deploy: permissive_guarded False -> stop_receiver, the watchdog acted blind under enforcing."""
    adb = vendor_adb()
    adb.watchdog = 'watching'
    act = GOOD_ACT[:1] + BAD_ACT[:4] + [
        '07:50:10 SELinux: no restore file (this session did not switch it, or the PC already set it back): '
        'nothing written'] + BAD_ACT[4:]
    adb.handlers.append((LOG_RX, lambda m: ''.join(ln + '\n' for ln in act)))
    adb.handlers.append((r'^echo svc=\$\(getprop init\.svc\.dji_glasses\)', lambda m: 'svc=running\n'))
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    out = '\n'.join(lines + said)
    assert 'this session did not change it' in out
    assert 'RECOVERY' not in out and dg.BLIND_BAD not in out, out


def test_blind_latest_watchdog_never_acted_is_no_verdict(clean):
    """An older act, then a new watchdog started and did not act: the old verdict is not this stop's."""
    adb = adb_with(log_lines=GOOD_ACT + ['07:55:00 watching (pid 5555): no keep-alive 45 s'])
    ok, out, said = run(adb)
    assert dg.BLIND_UNKNOWN in out and dg.BLIND_OK not in out and 'RECOVERY' not in said


def test_last_act_rules_over_an_older_good_act(clean):
    adb = adb_with(log_lines=GOOD_ACT + BAD_ACT)
    ok, out, said = run(adb)
    assert ok is False and dg.BLIND_BAD in said and 'RECOVERY-TEXT' in said and dg.BLIND_OK not in out


def test_older_bad_act_then_good_last_act_is_good(clean):
    adb = adb_with(log_lines=BAD_ACT + GOOD_ACT[2:])
    ok, out, said = run(adb)
    assert ok is True and dg.BLIND_OK in out and said == ''


# -- as today ---------------------------------------------------------------------------------------
def test_ours_visible_under_enforcing_as_today(clean):
    adb = adb_with(ui={'svc': 'stopped', 'loop': ['600'], 'ours': ['700'], 'stock': []}, log_lines=GOOD_ACT)
    ok, out, said = run(adb)
    assert ok is True and 'the goggles run their own dji_glasses again (nothing of ours loaded)' in out
    assert not any(re.match(LOG_RX, c) for c in adb.calls)          # the verdict is never read
    assert 'kill 700' in adb.calls and 'start dji_glasses' in adb.calls


def test_ours_visible_not_back_under_enforcing_still_recovery(clean):
    ui = {'svc': 'stopped', 'loop': [], 'ours': ['700'], 'stock': [], 'no_start': True}
    adb = adb_with(ui=ui, log_lines=GOOD_ACT)
    ok, out, said = run(adb)
    assert ok is False and 'did not bring their own screen program back' in said and 'RECOVERY-TEXT' in said
    assert not any(re.match(LOG_RX, c) for c in adb.calls)


def test_permissive_nothing_visible_as_today_recovery_after_wait(clean):
    adb = adb_with(log_lines=GOOD_ACT, getenforce='Permissive\n')
    ok, out, said = run(adb)
    assert ok is False
    assert 'did not bring their own screen program back (service running, ours 0, theirs 0)' in said
    assert 'RECOVERY-TEXT' in said and dg.BLIND_OK not in out
    assert len(clean) == 10 and not any(re.match(LOG_RX, c) for c in adb.calls)


def test_service_not_running_nothing_visible_as_today(clean):
    ui = {'svc': 'stopped', 'loop': [], 'ours': [], 'stock': [], 'no_start': True}
    adb = adb_with(ui=ui, log_lines=GOOD_ACT)
    ok, out, said = run(adb)
    assert ok is False and 'RECOVERY-TEXT' in said and len(clean) == 10
    assert not any(re.match(LOG_RX, c) for c in adb.calls)


# -- the whole quit path as in the smoke (C.runlog.txt lines 136-149) -------------------------------
def test_quit_after_watchdog_stop_blind_prints_no_recovery(clean):
    adb = vendor_adb()
    adb.watchdog = 'watching'
    adb.handlers.append((LOG_RX, lambda m: ''.join(ln + '\n' for ln in GOOD_ACT)))
    adb.handlers.append((r'^echo svc=\$\(getprop init\.svc\.dji_glasses\)', lambda m: 'svc=running\n'))
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    out = '\n'.join(lines)
    assert 'the watchdog on the goggles stopped the receiver and set their own state back' in out
    assert dg.BLIND_OK in out
    assert 'did not bring' not in out and 'RECOVERY-TEXT' not in out and said == []


# -- pins: the PC's markers are the watchdog's own lines ---------------------------------------------
def _log_lines():
    return re.findall(r'^\s*log "(.*)"', WD_SH.read_text(encoding='utf-8'), re.M)


def test_markers_match_the_watchdog_script():
    logged = _log_lines()
    assert [ln for ln in logged if dg.WD_MARK_ACT in ln] == ['acting: $1']
    assert [ln for ln in logged if ln.startswith(dg.WD_MARK_START)] == [ln for ln in logged if 'watching (pid' in ln]
    assert len([ln for ln in logged if ln.startswith(dg.WD_MARK_START)]) == 1
    assert [ln for ln in logged if dg.WD_MARK_STOCK_OK in ln] == [dg.WD_MARK_STOCK_OK]
    bad = [ln for ln in logged if dg.WD_MARK_STOCK_BAD in ln]
    assert len(bad) == 1 and bad[0].startswith(dg.WD_MARK_STOCK_BAD)
    assert len([ln for ln in logged if ln.startswith(dg.WD_MARK_SEL_NONE)]) == 1
    assert len([ln for ln in logged if ln.startswith(dg.WD_MARK_SEL_REPORT)]) == 2
    text =WD_SH.read_text(encoding='utf-8')
    assert 'LOG=$T/natartos_watchdog.log' in text and 'T=${WD_TMP:-/data/local/tmp}' in text
    assert dg.WD_LOG == '/data/local/tmp/natartos_watchdog.log'


def test_verdict_lines_come_after_the_act_line_in_the_script():
    """restore_stock_ui (with its OK and WARNING lines) runs inside act(), after its 'acting:' line."""
    text = WD_SH.read_text(encoding='utf-8')
    act = re.search(r'^act\(\) \{(.*?)^\}', text, re.M | re.S).group(1)
    assert act.index('log "acting: $1"') < act.index('restore_stock_ui')
    body = re.search(r'^restore_stock_ui\(\) \{(.*?)^\}', text, re.M | re.S).group(1)
    assert dg.WD_MARK_STOCK_OK in body and dg.WD_MARK_STOCK_BAD in body
