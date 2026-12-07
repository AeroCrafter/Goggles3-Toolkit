"""Review 26 adversary of lane fix-stop-at-selinux (not part of the lane; pass the file explicitly to pytest).
These PASS on BASE 70e0bda and FAIL on the lane: each is a device-safety or truth regression of the WRITE_HOLD /
STOPPED_BEFORE_SELINUX change. No launcher, no window, no goggles, no adb: the harness of test_gui_stop_at_selinux.

A (guarded order = open-folder goggles, the 1.5.0 order: this session's watchdog watches since take_guard, before
   [1/6]). The window's stop sends the dead-man request FIRST (Session._stop step 1, `active()` is True from the
   hold's first line, selinux_wrote=True) and only then calls interrupt, which the hold defers. The watchdog acts on
   the stop file on its next tick: restore_selinux reads the 4 bytes, writes only on the permissive word, exits
   'done'. When it reads before the PC's deferred write lands (the stop came during _owed()'s write_restore call or
   before the devmem command), it writes nothing and exits; the PC's write then lands; the hold raises; deploy's
   unwind runs stop_receiver: stop_by_watchdog sees 'done', restore_enforcing reads permissive with wd_pending False
   and only reads (rule A): RECOVERY, permissive with no watchdog until power-off. On BASE the injected Ctrl+C
   landed when that adb call returned, before the write: nothing was written.
B  same order, the stop during the read-back: the watchdog sets enforcing before the PC samples the byte, the PC
   reads 1, declares a mismatch, writes 'blocked' to the watchdog state and tells the person to power-cycle goggles
   that read enforcing. On BASE the Ctrl+C landed after the write and the read-back never ran.
C  closed order, goggles already permissive at the start with an address that fails rule 4 (unrestorable):
   permissive_first pushes and STARTS this session's watchdog (and deploy may remount /vendor rw, chmod 777) while
   selinux_wrote stays False, so a Ctrl+C / window stop there now logs "nothing was changed on the goggles"."""
import threading
import time

import pytest

import deploy_goggles3 as dg
from gui import stream
from test_gui_clean_stop import make
from test_gui_stop_at_selinux import EXITS, NOTHING_CHANGED, RecWindow, _patch_device, _wait, fake_launcher


class ByteAdb:
    """A fake adb with the one SELinux byte (1 = enforcing) and this session's watchdog."""

    def __init__(self, record, block_on=None, block_read_back=False, raise_on=None):
        self.record, self.block_on, self.block_read_back, self.raise_on = record, block_on, block_read_back, raise_on
        self.mem, self.watchdog = 1, 'watching'
        self.inside, self.release = threading.Event(), threading.Event()

    def _block(self):
        self.inside.set()
        while not self.release.is_set():
            time.sleep(0.01)

    def shell(self, cmd, timeout=None):
        if 'remount,rw' in cmd:
            self.record.append('remount_rw')
        if self.raise_on and self.raise_on in cmd:
            raise KeyboardInterrupt
        if self.block_on and self.block_on in cmd:
            self.record.append('blocked_in:' + self.block_on)
            self._block()
        if 'devmem' in cmd and ' 8 0x00' in cmd:
            self.record.append('write')
            self.mem = 0
        return ''


def _guarded(monkeypatch, record, adb):
    _patch_device(monkeypatch, record, adb, block_search=False)
    monkeypatch.setattr(dg, 'take_guard', lambda *a, **k: 'guarded')     # open folder: the watchdog watches already

    def devmem_read(adb_, addr, width):
        if width == 8:
            record.append('read_back')
            if adb.block_read_back:
                adb._block()
            return 0 if adb.mem == 0 else 1
        return dg.SELINUX_ENFORCING if adb.mem else dg.SELINUX_PERMISSIVE

    def watchdog_acts(adb_, timeout=None):
        """WD_STOP_REQUEST: the watchdog acts on its next tick (here at once): restore_selinux writes only on the
        permissive word, then act() ends with exit 0 ('done')."""
        record.append('request_stop')
        if adb.watchdog == 'watching':
            if adb.mem == 0:
                adb.mem = 1
            adb.watchdog = 'done'

    def stop_receiver(adb_, log=print, warn=None, **k):
        """stop_receiver of the guarded order: a living watchdog does the stop; then restore_enforcing only reads
        (rule A; wd_pending is False in this order): permissive still = RECOVERY, nothing written."""
        record.append('restore')
        if adb.watchdog == 'watching' and adb.mem == 0:
            adb.mem = 1
        adb.watchdog = 'ended'
        if adb.mem == 0:
            log('RECOVERY: the watchdog on the goggles did not set it back; the PC writes nothing.')
        dg.SESSION['selinux_wrote'] = False
        return 'ended'

    monkeypatch.setattr(dg, '_devmem_read', devmem_read)
    monkeypatch.setattr(dg, 'request_stop', watchdog_acts)
    monkeypatch.setattr(dg, 'stop_receiver', stop_receiver)


def _start_guarded(monkeypatch, **kw):
    record = []
    adb = ByteAdb(record, **kw)
    _guarded(monkeypatch, record, adb)
    sl, logs = fake_launcher(record, adb)
    core = stream.LauncherCore(guard='held-by-window', launcher=sl)
    _, session, program, reasons, bus = make(core, join_s=0.2)
    session._start_wait_s = 0.1
    program.window = RecWindow(record)
    assert session.run_session('picture', [])['ok'] is True
    assert adb.inside.wait(5), 'the session never reached the blocking call'
    return record, logs, adb, program


@pytest.mark.parametrize('route', sorted(EXITS))
def test_A_a_stop_whose_dead_man_request_went_out_before_the_write_never_leaves_permissive(monkeypatch, route):
    record, logs, adb, program = _start_guarded(monkeypatch, block_on='natartos_watchdog.restore')   # in _owed()
    try:
        EXITS[route](program)
        assert _wait(lambda: 'request_stop' in record, 5), 'the stop sent no dead-man request'
        time.sleep(0.3)                     # the stop's interrupt comes right after the request
        adb.release.set()
        assert _wait(lambda: 'exit_hook' in record, 10), 'the exit did not finish'
        assert adb.mem == 1, ('permissive left with no watchdog until power-off: the PC wrote after the dead-man '
                              'request had already made the watchdog act; record %r' % record)
    finally:
        adb.release.set()


def test_B_a_stop_during_the_read_back_gives_no_false_mismatch(monkeypatch):
    record, logs, adb, program = _start_guarded(monkeypatch, block_read_back=True)
    try:
        EXITS['window'](program)
        assert _wait(lambda: 'request_stop' in record, 5), 'the stop sent no dead-man request'
        time.sleep(0.3)
        adb.release.set()
        assert _wait(lambda: 'exit_hook' in record, 10), 'the exit did not finish'
        assert adb.mem == 1
        assert not any('read-back mismatch' in line for line in logs), (
            'goggles that read enforcing were declared a failed write (blocked, power-cycle text): %r' % logs)
        assert dg.SESSION['blocked'] is False
    finally:
        adb.release.set()


@pytest.mark.parametrize('stop_at', ['after_watchdog_start', 'after_vendor_rw'])
def test_C_nothing_changed_is_never_said_after_this_session_changed_the_goggles(monkeypatch, stop_at):
    record = []
    adb = ByteAdb(record, raise_on='mkdir -p' if stop_at == 'after_vendor_rw' else None)
    _patch_device(monkeypatch, record, adb, block_search=False)
    dg.SESSION['closed_tmp'] = True
    monkeypatch.setattr(dg, '_selinux_is_permissive', lambda adb_: True)   # an earlier run was killed

    def adopt(adb_, log, firmware=None):    # as _adopt_permissive when the address fails rule 4
        dg.SESSION['unrestorable'] = True
        return False

    def cgroup(*a, **k):
        if stop_at == 'after_watchdog_start':
            raise KeyboardInterrupt         # console Ctrl+C or the window's stop

    monkeypatch.setattr(dg, '_adopt_permissive', adopt)
    monkeypatch.setattr(dg, 'push_verified', lambda *a, **k: record.append('watchdog_pushed'))
    monkeypatch.setattr(dg, 'start_watchdog', lambda *a, **k: record.append('watchdog_started') or True)
    monkeypatch.setattr(dg, 'watchdog_cgroup', cgroup)
    monkeypatch.setattr(dg, 'ui_state', lambda adb_: {'loop': False, 'ours': False})
    monkeypatch.setattr(dg, 'vendor_readonly', lambda *a, **k: record.append('vendor_ro'))
    logs = []
    with pytest.raises(KeyboardInterrupt):
        dg.deploy(adb, log=logs.append)
    assert 'watchdog_started' in record, record
    assert not any(NOTHING_CHANGED in line for line in logs), (
        'said "nothing was changed on the goggles" after %r' % [r for r in record if r != 'search'])
