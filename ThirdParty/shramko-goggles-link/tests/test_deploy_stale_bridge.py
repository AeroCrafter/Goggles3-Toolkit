"""t2-s stage 2b: an earlier receiver must be gone before /vendor is opened (fake adb, no device)."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb

KILL = 'busybox pkill -9 eyepiece_bridge 2>/dev/null'
VENDOR = '/dev/block/by-name/vendor on /vendor type ext4 (ro,seclabel,relatime)\n'
DF = ('Filesystem 1K-blocks Used Available Use% Mounted on\n'
      '/dev/block/by-name/vendor 300000 250000 50000 17% /vendor\n')


class Clock:
    """Injected sleep and clock: sleep only moves the fake time forward."""
    def __init__(self):
        self.now = 1000.0

    def sleep(self, s):
        self.now += s

    def monotonic(self):
        return self.now


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    clock = Clock()
    monkeypatch.setattr(dg, 'time', types.SimpleNamespace(sleep=clock.sleep, monotonic=clock.monotonic))
    monkeypatch.setattr(dg, 'selinux_permissive', lambda adb, log=print: True)
    return clock


def goggles(dies_on):
    """Goggles with an earlier receiver (inject loop, our dji_glasses, a bridge). The bridge's pidof shows
    it until the dies_on-th read after the kill (None: never ends)."""
    state = {'mount': VENDOR, 'killed': False, 'reads': 0}

    def remount(m):
        state['mount'] = state['mount'].replace('(ro,', f'({m.group(1)},').replace('(rw,', f'({m.group(1)},')
        return ''

    def kill(m):
        state['killed'] = True
        return ''

    def bridge(m):
        if state['killed']:
            state['reads'] += 1
            if dies_on is not None and state['reads'] >= dies_on:
                return 'pid=\n'
        return 'pid=777\n'

    handlers = [
        (r'^mount -o remount,(r[ow]) /vendor', remount),
        (r'^mount$', lambda m: state['mount']),
        (r'^df -k /vendor', lambda m: DF),
        (r'^busybox pkill -9 eyepiece_bridge', kill),
        (r'^echo pid=\$\(pidof eyepiece_bridge\)$', bridge),
        (r'\*LD_PRELOAD=\*natartos_loader\.so\*\) echo loader=', lambda m: 'loader=901\n'),
        (r'cat /proc/net/tcp', lambda m: '  0: 0100007F:A5B4 00000000:0000 0A\n'),
    ]
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'}, handlers=handlers,
                  ui={'svc': 'running', 'loop': ['500'], 'ours': ['501'], 'stock': []})
    return adb, state


def run(adb):
    lines = []
    try:
        dg.deploy(adb, log=lines.append)
    except SystemExit as e:
        return e, lines
    return None, lines


@pytest.mark.parametrize('dies_on', [1, 3])
def test_bridge_ends_then_normal_start(dies_on):
    adb, state = goggles(dies_on)
    err, lines = run(adb)
    assert err is None, err
    assert state['reads'] >= dies_on
    calls = adb.calls
    kill = calls.index(KILL)
    rw = calls.index('mount -o remount,rw /vendor')
    checks = [i for i, c in enumerate(calls) if c == dg.BRIDGE_PID_CMD and kill < i < rw]
    assert len(checks) == dies_on                     # read until gone, then on at once
    assert any(c.startswith('push') for c in calls[rw:])
    assert any('earlier receiver has ended' in s for s in lines)


def test_bridge_never_ends_refused_before_remount(clean):
    adb, state = goggles(None)
    start = clean.now
    err, lines = run(adb)
    assert isinstance(err, SystemExit) and str(err) == dg.STALE_LEFT
    calls = adb.calls
    kill = calls.index(KILL)
    after = calls[kill + 1:]
    assert not any('remount,rw' in c for c in calls)
    assert not any(c.startswith('push') for c in after)
    assert not any('/vendor' in c and ('mkdir' in c or 'touch' in c or 'chmod' in c) for c in calls)
    # the check is bounded (about 3 s) and only reads
    first_unwind = next(i for i, c in enumerate(calls) if i > kill and 'natartos_watchdog.stop' in c)
    window = calls[kill + 1:first_unwind]
    checks = [c for c in window if c == dg.BRIDGE_PID_CMD]
    assert 2 <= len(checks) <= int(dg.STALE_WAIT_S / dg.STALE_STEP_S) + 1
    assert clean.now - start < 60
    # the existing unwind of deploy ran: watchdog stop request, its end, the bridge kill again, stock UI check
    tail = calls[first_unwind:]
    assert 'touch /data/local/tmp/natartos_watchdog.stop' in tail
    assert any(c.endswith('echo watchdog_stopped') for c in tail)
    assert KILL in tail
    assert 'switch the goggles off and on' in dg.STALE_LEFT.lower()
    assert 'ro.product.device' not in dg.STALE_LEFT


def test_doubtful_answer_is_not_gone(clean):
    adb = FakeAdb(handlers=[(r'^echo pid=\$\(pidof eyepiece_bridge\)$', lambda m: 'adb.exe: device offline\n')])
    assert dg._stale_receiver_gone(adb) is False
    sent = set(adb.calls)
    assert sent <= {dg.BRIDGE_PID_CMD, dg.UI_STATE}


# Review r1 (device safety 1): UI_STATE answered without its svc= line is doubt, not "no loop, no ours".
ADB_ERR = 'adb.exe: device offline\n'
UI_RE = r'^echo svc=\$\(getprop init\.svc\.dji_glasses\)'


@pytest.mark.parametrize('answer', [ADB_ERR, '', '\r\n', 'error: closed\n', 'stock=7\n'])
def test_ui_state_without_svc_line_is_not_gone(clean, answer):
    """pidof answers a clean 'pid=' but UI_STATE lacks its svc= line: doubt for the whole wait."""
    adb = FakeAdb(handlers=[(UI_RE, lambda m: answer)])
    assert dg._stale_receiver_gone(adb) is False
    assert set(adb.calls) <= {dg.BRIDGE_PID_CMD, dg.UI_STATE}


def test_complete_clean_read_is_gone(clean):
    adb = FakeAdb(handlers=[(UI_RE, lambda m: 'svc=running\nstock=7\n')])
    assert dg._stale_receiver_gone(adb) is True


def unkillable_receiver(glitch):
    """Ported from the r1 adversary: the inject loop and our dji_glasses do not die; the bridge is gone.
    glitch=True: the first UI_STATE read of the stale check gets adb's error text once (flaky cable)."""
    state = {'mount': VENDOR, 'pidof_seen': False, 'glitched': False}
    ref = {}

    def remount(m):
        state['mount'] = state['mount'].replace('(ro,', f'({m.group(1)},').replace('(rw,', f'({m.group(1)},')
        return ''

    def pidof(m):
        state['pidof_seen'] = True
        return 'pid=\n'

    def ui(m):
        if glitch and state['pidof_seen'] and not state['glitched']:
            state['glitched'] = True
            return ADB_ERR
        return ref['adb']._ui(m.string)

    handlers = [
        (r'^mount -o remount,(r[ow]) /vendor', remount),
        (r'^mount$', lambda m: state['mount']),
        (r'^df -k /vendor', lambda m: DF),
        (r'^echo pid=\$\(pidof eyepiece_bridge\)$', pidof),
        (UI_RE, ui),
        (r'^kill( -9)? [\d ]+', lambda m: ''),
        (r'\*LD_PRELOAD=\*natartos_loader\.so\*\) echo loader=', lambda m: 'loader=901\n'),
        (r'cat /proc/net/tcp', lambda m: '  0: 0100007F:A5B4 00000000:0000 0A\n'),
    ]
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'}, handlers=handlers,
                  ui={'svc': 'running', 'loop': ['500'], 'ours': ['501'], 'stock': []})
    ref['adb'] = adb
    return adb, state


@pytest.mark.parametrize('glitch', [False, True])
def test_adb_glitch_never_opens_vendor_beside_the_receiver(clean, glitch):
    adb, state = unkillable_receiver(glitch)
    err, _ = run(adb)
    assert state['glitched'] == glitch
    assert isinstance(err, SystemExit) and str(err) == dg.STALE_LEFT
    assert not any('remount,rw' in c for c in adb.calls)
