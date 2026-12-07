"""Lane t1-d, PC side: closing the window / log-off / shutdown / SIGTERM sends the goggles one stop request
and exits in time; deploy starts the watchdog with the restore file; a new session, the quit and
--uninstall end it. Fake adb only."""
import threading
import time

import pytest

import deadman
import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deploy_guard import KNOWN_ADDR, armed, mem_at, permissive_wrote, run_deploy, run_uninstall, uninstall_adb


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class Exited(Exception):
    pass


def make(adb, active=True, **kw):
    lines, codes = [], []

    def exit_(code):
        codes.append(code)
        raise Exited(code)
    dm = deadman.Deadman(lambda timeout: dg.request_stop(adb, timeout=timeout), lambda: active,
                         log=lines.append, exit=exit_, **kw)
    return dm, lines, codes


@pytest.mark.parametrize('event', [deadman.CTRL_CLOSE, deadman.CTRL_LOGOFF, deadman.CTRL_SHUTDOWN, deadman.CTRL_BREAK])
def test_console_event_sends_one_stop_request_and_exits(event):
    adb = FakeAdb()
    dm, lines, codes = make(adb)
    with pytest.raises(Exited):
        dm.on_ctrl(event)
    assert adb.calls == [dg.WD_STOP_REQUEST]
    assert adb.wd_stop_requests == 1 and codes == [deadman.EXIT_CODE]
    assert any('asked the goggles' in ln for ln in lines)


def test_ctrl_c_is_left_to_the_clean_stop():
    adb = FakeAdb()
    dm, _lines, codes = make(adb)
    assert dm.on_ctrl(deadman.CTRL_C) is False
    assert adb.calls == [] and codes == []


def test_signal_sends_stop_request():
    adb = FakeAdb()
    dm, _lines, codes = make(adb)
    with pytest.raises(Exited):
        dm.on_signal(15)
    assert adb.wd_stop_requests == 1 and codes == [deadman.EXIT_CODE]


def test_nothing_running_no_request_but_exits():
    adb = FakeAdb()
    dm, lines, codes = make(adb, active=False)
    with pytest.raises(Exited):
        dm.on_ctrl(deadman.CTRL_CLOSE)
    assert adb.calls == [] and codes == [deadman.EXIT_CODE]


def test_hanging_adb_still_exits_within_budget():
    gate = threading.Event()

    class Hang(FakeAdb):
        def shell(self, cmd, check=False, timeout=60):
            gate.wait(10)
            return ''
    dm, lines, codes = make(Hang(), budget_s=1.0)
    t0 = time.monotonic()
    with pytest.raises(Exited):
        dm.on_ctrl(deadman.CTRL_CLOSE)
    took = time.monotonic() - t0
    gate.set()
    assert took < 1.5 and codes == [deadman.EXIT_CODE]
    assert any('by themselves' in ln for ln in lines)


def test_default_budget_is_under_windows_close_limit():
    assert deadman.EXIT_BUDGET_S <= 3.0 and deadman.REQUEST_TIMEOUT_S < deadman.EXIT_BUDGET_S


def test_install_registers_signals(monkeypatch):
    got = {}
    monkeypatch.setattr(deadman.signal, 'signal', lambda s, h: got.setdefault(s, h))
    monkeypatch.setattr(deadman.os, 'name', 'posix')
    adb = FakeAdb()
    dm = deadman.install(adb, active=lambda: True, log=lambda s: None, request_stop=dg.request_stop)
    assert deadman.signal.SIGTERM in got and got[deadman.signal.SIGTERM] == dm.on_signal


# -- deploy and the watchdog ------------------------------------------------------------------------

def deploy_armed(monkeypatch, wrote=True):
    adb = armed()
    if wrote:
        def perm(adb, log=print):
            dg.SESSION['selinux_addr'], dg.SESSION['selinux_wrote'] = KNOWN_ADDR, True
            return True
        monkeypatch.setattr(dg, 'selinux_permissive', perm)
    return adb


def test_deploy_stops_old_watchdog_first_and_starts_new_one_before_selinux(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.watchdog = 'watching'               # an earlier session's watchdog
    lines = []
    order = []
    real_perm = dg.selinux_permissive
    monkeypatch.setattr(dg, 'selinux_permissive', lambda a, log=print: (order.append(len(adb.calls)),
                                                                       real_perm(a, log=log))[1])
    dg.deploy(adb, log=lines.append)
    stop_i = adb.calls.index(dg.WD_STOP)
    rw_i = next(i for i, c in enumerate(adb.calls) if 'remount,rw' in c)
    start_i = next(i for i, c in enumerate(adb.calls) if 'setsid sh ' + dg.WD_REMOTE in c)
    fwd_i = adb.calls.index('forward 42420')
    assert stop_i < start_i < order[0] <= rw_i < fwd_i     # guarded before the SELinux step
    restore_i = next(i for i, c in enumerate(adb.calls) if c.endswith('> ' + dg.WD_RESTORE))
    assert order[0] <= restore_i < rw_i                       # the restore is handed over at once
    assert adb.wd_starts == 1 and adb.watchdog == 'watching'
    assert adb.wd_restore == f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    assert any('watchdog on the goggles is watching' in ln for ln in lines)


def test_deploy_pushes_and_checks_the_watchdog(monkeypatch):
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None)
    assert 'natartos_watchdog.sh' in dg.PAYLOAD and dg.verify_dist()['natartos_watchdog.sh']
    assert any(c.startswith('push ') and c.endswith(dg.WD_REMOTE + '.tmp') for c in adb.calls)
    assert any(c.startswith(f'sha256sum {dg.WD_REMOTE}.tmp') for c in adb.calls)


def test_watchdog_runs_from_data_not_from_vendor(monkeypatch):
    """Live 01.12 23:02: started from /vendor before the pushes, its script was replaced under it and the
    open deleted file kept /vendor rw. It is pushed to /data/local/tmp before it starts; /vendor never gets it."""
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None)
    assert dg.WD_REMOTE == '/data/local/tmp/natartos_watchdog.sh'
    push_i = next(i for i, c in enumerate(adb.calls) if c.startswith('push ') and c.endswith(dg.WD_REMOTE + '.tmp'))
    start_i = next(i for i, c in enumerate(adb.calls) if 'setsid sh ' + dg.WD_REMOTE in c)
    rw_i = next(i for i, c in enumerate(adb.calls) if 'remount,rw' in c)
    assert push_i < start_i < rw_i
    assert not any('/vendor/natartos/natartos_watchdog.sh' in c for c in adb.calls)
    assert 'natartos_watchdog.sh' in dg.OUR_TMP_FILES                     # --uninstall removes it


def test_deploy_without_owed_restore_writes_no_restore_file(monkeypatch):
    adb = armed()
    run_deploy(adb, monkeypatch)             # selinux_permissive stand-in: nothing written by us
    assert adb.wd_restore is None and 'rm -f ' + dg.WD_RESTORE in adb.calls
    assert adb.wd_starts == 1


def test_watchdog_not_starting_warns_on_console(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.watchdog_fails = True
    said = []
    # fix-tmp-order round 3 (live C12): 1.5.0 warned and streamed on permissive with no watchdog; now the run stops
    # before anything is installed and the PC sets SELinux back (no watchdog of the session exists)
    with pytest.raises(SystemExit) as ei:
        dg.deploy(adb, log=lambda s: None, warn=said.append)
    assert 'watchdog' in str(ei.value) and 'did not start' in str(ei.value)
    assert adb._enforcing() and not any('remount,rw' in c for c in adb.calls)


def test_quit_lets_the_watchdog_stop_then_ends_it_before_the_pc_checks():
    adb = uninstall_adb()
    adb.watchdog = 'watching'
    dg.SESSION.update(receiver_started=True)
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.wd_stop_requests == 1 and adb.watchdog == 'done'          # WD_STOP leaves the state file
    assert adb.calls.index(dg.WD_STOP_REQUEST) < adb.calls.index(dg.WD_STOP)
    assert adb.calls.index(dg.WD_STOP) < adb.calls.index('busybox pkill -9 eyepiece_bridge 2>/dev/null')
    assert dg.SESSION['receiver_started'] is False


def test_quit_without_a_watchdog_falls_back_to_the_pc_stop():
    adb = uninstall_adb()                   # no watchdog runs (old session, or it did not start)
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.wd_stop_requests == 0
    assert adb.calls.index(dg.WD_STOP) < adb.calls.index('busybox pkill -9 eyepiece_bridge 2>/dev/null')


def test_watchdog_that_does_not_finish_is_ended_and_the_pc_writes_nothing(monkeypatch):
    """Round 5, rule A: one restorer. A watchdog that does not finish is ended; the PC only reads."""
    adb = uninstall_adb()
    permissive_wrote(adb)
    adb.watchdog, adb.wd_stuck = 'watching', True
    lines = []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.wd_stop_requests == 1 and adb.devmem_writes() == [] and not adb._enforcing()
    assert dg.SESSION['blocked'] and any('RECOVERY' in ln for ln in lines)


class Gone(BaseException):
    """os._exit: nothing on the PC runs after it, no except Exception catches it."""


def close_window_now(adb, seen):
    """The launcher's handler at this moment (window closed): records what reached the goggles."""
    dm = deadman.Deadman(lambda timeout: dg.request_stop(adb, timeout=timeout),
                         lambda: deadman.session_active(dg.SESSION), log=lambda s: None,
                         exit=lambda code: (_ for _ in ()).throw(Exited(code)))
    before = (adb.watchdog, adb.wd_stop_requests)
    try:
        dm.on_ctrl(deadman.CTRL_CLOSE)
    except Exited:
        pass
    seen['before'], seen['requests'] = before, adb.wd_stop_requests - before[1]
    raise Gone(130)         # the process is gone: nothing after this runs on the PC


def guarded(seen):
    """Safe after a close: the watchdog had already finished, or a living watchdog got the request."""
    wd, _ = seen['before']
    return wd == 'done' or (wd == 'watching' and seen['requests'] == 1)


@pytest.mark.parametrize('at', [r'^cat /data/local/tmp/natartos_watchdog.state', r'^touch .*watchdog.stop$',
                                r'^busybox pkill -9 eyepiece_bridge', r'^echo svc='])
def test_close_during_the_clean_stop_keeps_the_goggles_guarded(at):
    """Adversary review blocker: Ctrl+C, then the window is closed while stop_receiver runs."""
    adb = uninstall_adb()
    permissive_wrote(adb)
    adb.watchdog = 'watching'
    dg.SESSION.update(receiver_started=True)
    seen, hit = {}, []

    def fire(m):
        if hit:
            return None
        hit.append(1)
        adb.handlers.pop(0)
        close_window_now(adb, seen)
    adb.handlers[:0] = [(at, fire)]
    with pytest.raises(Gone):
        dg.stop_receiver(adb, log=lambda s: None)
    assert guarded(seen), seen


@pytest.mark.parametrize('at', [r'^mount -o remount,rw /vendor$', r'^mkdir -p ',
                                r'^sha256sum /vendor/', r'setsid sh /vendor/natartos/inject'])
def test_close_during_deploy_after_the_selinux_write_keeps_the_goggles_guarded(at):
    """Adversary review: closed between the SELinux write and the end of deploy (real SELinux model)."""
    adb = armed()
    seen, hit = {}, []

    def fire(m):
        if hit:
            return None
        hit.append(1)
        adb.handlers.pop(0)
        close_window_now(adb, seen)
    adb.handlers[:0] = [(at, fire)]
    with pytest.raises(Gone):
        dg.deploy(adb, log=lambda s: None)
    assert guarded(seen), seen
    assert adb.wd_restore is None and adb.wd_writes == 1     # the watchdog set enforcing back, once


def test_uninstall_ends_old_watchdog_before_its_selinux_step(monkeypatch):
    """Adversary review: an earlier session's watchdog must not act on the SELinux byte during --uninstall."""
    adb = uninstall_adb()
    adb.watchdog = 'watching'
    order = []

    def perm(adb_, log=print):
        order.append((adb.wd_stop_requests, adb.wd_starts, adb.watchdog))
        return True
    err, _ = run_uninstall(adb, monkeypatch, permissive=perm)
    # round 2: the old one finished its own stop, then this session's watchdog started (take_guard)
    assert err is None and order == [(1, 1, 'watching')], order


@pytest.mark.parametrize('at', [r'^mount -o remount,rw /vendor$', r'^rm -rf /vendor/natartos$',
                                r'^cd /data/local/tmp && rm -f eyepiece', r'^sync$'])
def test_close_during_uninstall_reaches_a_watchdog_that_holds_the_restore(at):
    """Round-2 review 2: --uninstall runs under the deploy guard; a close while /vendor is rw reaches a
    living watchdog with the restore file (its pid file is not removed by the rm)."""
    adb = armed()
    seen, hit = {}, []

    def fire(m):
        if hit:
            return None
        hit.append(1)
        adb.handlers.pop(0)
        seen['restore'] = adb.wd_restore
        close_window_now(adb, seen)
    adb.handlers[:0] = [(at, fire)]
    with pytest.raises(Gone):
        dg.uninstall(adb, log=lambda s: None)
    assert guarded(seen) and seen['before'][0] == 'watching' and seen['restore'], seen
    assert adb.wd_writes == 1 and adb._enforcing()


def test_keepalive_touches_only_while_active():
    calls, on = [], [False]
    ka = deadman.KeepAlive(lambda: calls.append(1), lambda: on[0], every_s=0)
    ka.progress()
    assert ka.tick() is False and calls == []
    on[0] = True
    assert ka.tick() is True and calls == [1]
    ka2 = deadman.KeepAlive(lambda: (_ for _ in ()).throw(RuntimeError('adb gone')), lambda: True)
    ka2.progress()
    assert ka2.tick() is False                  # never raises


def test_keepalive_needs_recent_main_thread_progress(monkeypatch):
    """Round-2 review 4: a hung main loop must not keep the watchdog's stall counter reset forever."""
    calls = []
    ka = deadman.KeepAlive(lambda: calls.append(1), lambda: True, every_s=0, progress_s=45)
    assert ka.tick() is False                   # no progress yet
    monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    th = threading.Thread(target=deadman.progress)
    th.start()
    th.join()
    assert ka.tick() is False                   # another thread's log line is not main-loop progress
    deadman.progress()
    assert ka.tick() is True and calls == [1]
    ka.last -= 46                               # the main loop has been quiet longer than progress_s
    assert ka.tick() is False and calls == [1]


def test_launcher_log_lines_are_progress(monkeypatch):
    import shramko_goggles_link as app
    ka = deadman.KeepAlive(lambda: None, lambda: True)
    monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    for f in (app.log_only, app.console_status, app.say):
        ka.last = None
        f('x')
        assert ka.last is not None, f.__name__


def test_keepalive_command_only_while_a_watchdog_runs():
    assert dg.WD_ALIVE.startswith('[ -f /data/local/tmp/natartos_watchdog.pid ] && touch ')
    assert 'natartos_watchdog.alive' in dg.OUR_TMP_FILES and dg.WD_ALIVEF in dg.WD_STOP


def test_session_active_from_the_selinux_write_until_the_stop():
    assert not deadman.session_active({'receiver_started': False, 'selinux_wrote': False})
    assert deadman.session_active({'receiver_started': False, 'selinux_wrote': True})
    assert deadman.session_active({'receiver_started': True, 'selinux_wrote': False})


def test_uninstall_ends_watchdog_and_removes_its_files(monkeypatch):
    adb = uninstall_adb()
    adb.watchdog = 'watching'
    err, _lines = run_uninstall(adb, monkeypatch)
    assert err is None, err
    assert adb.watchdog is None
    rms = [i for i, c in enumerate(adb.calls) if c.startswith('cd /data/local/tmp && rm -f')]
    assert len(rms) == 2
    wd_rm = adb.calls[rms[1]].split()
    for n in ('natartos_watchdog.pid', 'natartos_watchdog.log', 'natartos_watchdog.state',
              'natartos_watchdog.restore', 'natartos_watchdog.stop', 'natartos_watchdog.sh'):
        assert n in wd_rm and n not in adb.calls[rms[0]].split()     # not while it guards the removal
    last_stop = len(adb.calls) - 1 - adb.calls[::-1].index(dg.WD_STOP)
    assert adb.calls.index('rm -rf /vendor/natartos') < rms[0] < last_stop < rms[1]


def test_watchdog_stop_command_waits_while_acting_and_never_matches_itself():
    assert 'natartos_watchdog.sh' not in dg.WD_STOP          # its own shell must not match the pattern
    assert '= acting ]' in dg.WD_STOP and 'kill -9' in dg.WD_STOP


def test_restore_file_never_written_after_blocked_write(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.mem.update(mem_at(KNOWN_ADDR, [0, 0, 0, 1]))
    dg.SESSION['blocked'] = True
    dg.start_watchdog(adb, log=lambda s: None)
    assert adb.wd_restore is None


def test_blocked_left_by_the_old_watchdog_during_take_guard_blocks_this_session():
    """Round-6 review: session 1 was killed while permissive; its watchdog still watches. Its enforcing write
    during the new session's take_guard does not read back and leaves 'blocked'. Rule B must see that: the
    new uninstall writes nothing (no restore file, no second enforcing write)."""
    adb = armed()
    adb.mem[KNOWN_ADDR + 1] = 0
    adb.watchdog, adb.wd_restore = 'watching', f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    adb.stuck.add(KNOWN_ADDR + 1)
    with pytest.raises((dg.SelinuxWriteMismatch, SystemExit)):
        dg.uninstall(adb, log=lambda s: None)
    assert adb.wd_writes == 1 and dg.SESSION['blocked'] and not dg.SESSION['selinux_wrote']
    assert adb.wd_restore is None


def test_new_deploy_lets_the_old_watchdog_finish_before_it_is_ended():
    """Round-2 review 1: a killed run left permissive + our dji_glasses + its watchdog watching with a
    restore file. The new deploy must not drop that restore: the old watchdog finishes first (enforcing),
    so a failed watchdog push afterwards leaves the goggles stock."""
    adb = armed()
    adb.mem.update(mem_at(KNOWN_ADDR, [0x00, 0x00, 0x00, 0x01]))
    adb.watchdog, adb.wd_restore = 'watching', f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    adb.ui.update(loop=['77'], ours=['901'], stock=[])
    adb.corrupt.add('natartos_watchdog.sh')
    with pytest.raises(SystemExit):
        dg.deploy(adb, log=lambda s: None)
    assert adb.wd_stop_requests == 1 and adb.wd_writes == 1 and adb._enforcing()
    assert adb.calls.index(dg.WD_STOP_REQUEST) < adb.calls.index(dg.WD_STOP)


def test_stale_watching_state_does_not_hold_up_deploy():
    """A 'watching' state file left by a power-off (no watchdog process): the take-over gives up after
    WD_REACT_S state reads instead of the whole WD_FINISH_S."""
    adb = uninstall_adb()
    adb.watchdog, adb.wd_stuck = 'watching', True
    assert dg.stop_by_watchdog(adb, log=lambda s: None) is False
    reads = sum(c == f'cat {dg.WD_STATE} 2>/dev/null' for c in adb.calls)
    assert reads <= dg.WD_REACT_S + 2 < dg.WD_FINISH_S


@pytest.mark.parametrize('at', [r'^busybox devmem 0x[0-9A-F]+ 8 0x00$', r'^busybox devmem 0x[0-9A-F]+ 8 2>/dev/null$'])
def test_close_during_the_selinux_write_or_its_read_back_keeps_the_goggles_guarded(at):
    """Round-2 review 3: the restore is owed (session active, restore file written) before the write, so a
    close during the write or its read-back still reaches a watchdog that holds the restore."""
    adb = armed()
    seen, hit = {}, []

    def fire(m):
        if hit:
            return None
        hit.append(1)
        adb.handlers.pop(0)
        seen['restore'] = adb.wd_restore
        close_window_now(adb, seen)
    adb.handlers[:0] = [(at, fire)]
    with pytest.raises(Gone):
        dg.deploy(adb, log=lambda s: None)
    assert seen['requests'] == 1 and seen['restore'], seen


def test_quit_after_the_watchdog_restore_no_false_recovery_while_getenforce_lags():
    """Live 01.12 23:41 (r3 step b): the watchdog set the byte back, getenforce still said Permissive (cache),
    and the PC printed RECOVERY to the console. Enforcing bytes at the checked address = nothing owed."""
    adb = uninstall_adb()
    permissive_wrote(adb)
    adb.watchdog = 'watching'
    adb.wd_restore = f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    dg.SESSION.update(receiver_started=True)
    adb.handlers.insert(0, (r'^getenforce', lambda m: 'Permissive\n0\n'))
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    assert adb.wd_writes == 1 and adb.devmem_writes() == []
    assert said == [] and not any('RECOVERY' in ln for ln in lines), (said, lines)
    assert dg.SESSION['selinux_wrote'] is False


def test_read_back_mismatch_leaves_no_restore_file(monkeypatch):
    adb = armed()
    adb.handlers.insert(0, (r'^busybox devmem 0x[0-9A-F]+ 8 2>/dev/null$', lambda m: '0x01\n'))
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.deploy(adb, log=lambda s: None)
    assert dg.SESSION['blocked'] and adb.wd_restore is None
