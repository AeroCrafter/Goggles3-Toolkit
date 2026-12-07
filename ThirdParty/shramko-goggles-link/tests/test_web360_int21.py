"""Lane t3-a, integration into train-3 (lead 21): `--web360-display` and `--web360-predict-ms` in the launcher, and
`eyepiece_pc.display_startup` at the launcher's start.

main() runs in-process on the rig of test_launcher_passes_tuning (fake adb, deploy, sender run); the launcher is
never started as a program (RULE 2). No display mode changes: a fake user32, or the real backend that refuses to
switch inside pytest. The "live process" tests start a sleeping python child without a window.
"""
import json
import os
import subprocess
import sys
import time

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_web360_display import D1, THIS_PC, FakeKernel32, FakeUser32
from test_web360_launcher_args import _refused, chrome  # noqa: F401 - the fixture

from web360 import display as d


# ---- the two value flags ----------------------------------------------------------------------------------------
def test_flags_are_known_and_pass_as_name_value_only_with_web360():
    for argv in (['--web360', '--web360-display=keep'], ['--web360', '--web360-predict-ms', '0']):
        assert sl.check_argv(argv) is None, argv
    assert sl.stream_options(['--web360', '--web360-display', 'keep', '--web360-predict-ms', '0']) == [
        '--web360=deovr', '--web360-display=keep', '--web360-predict-ms=0']
    for alone in (['--web360-display=keep'], ['--web360-predict-ms', '0'], ['--web360-fov=80'],
                  ['--web360-hook=off']):
        with pytest.raises(SystemExit, match='works only together with --web360: nothing was started'):
            sl.stream_options(alone)
    with pytest.raises(SystemExit, match='given twice'):
        sl.stream_options(['--web360', '--web360-display=keep', '--web360-display=auto'])
    assert sl.check_argv(['--web360-displayy=keep']) == '--web360-displayy=keep'      # exact names only


def test_flags_reach_the_sender_unchanged(rig):  # noqa: F811
    assert rig.main('--web360=youtube', '--web360-display', 'keep', '--web360-predict-ms=0') is None
    assert '--web360-display=keep' in rig.argvs[-1] and '--web360-predict-ms=0' in rig.argvs[-1]
    args = rig.runs[-1]
    assert (args.web360, args.web360_display, args.web360_predict_ms) == ('youtube', 'keep', 0.0)


@pytest.mark.parametrize('argv, words', [
    (('--web360-display=keep',), ['--web360-display works only together with --web360']),
    (('--web360-predict-ms', '0'), ['--web360-predict-ms works only together with --web360']),
    (('--web360', '--web360-display=maybe'), ['--web360-display']),
    (('--web360', '--web360-predict-ms=500'), ['--web360-predict-ms']),
    (('--web360', '--web360-predict-ms=fast'), ['--web360-predict-ms']),
])
def test_alone_or_unknown_value_is_refused_before_the_goggles(rig, argv, words):  # noqa: F811
    _refused(rig, rig.main(*argv), words)


def test_help_has_the_requested_lines():
    text = sl.usage()
    assert '--web360-display=keep     360 site: never change the monitor mode' in text
    assert '--web360-predict-ms=0     360 site: send the raw head pose (no prediction)' in text


# ---- display_startup at the launcher's start ---------------------------------------------------------------------
def _stub_startup(rig, effect=None):  # noqa: F811
    def f(log=print):
        rig.calls.append('display_startup')
        if effect:
            effect(log)
    rig.monkeypatch.setattr(ep_pc, 'display_startup', f)


@pytest.mark.parametrize('argv', [(), ('--scan-report',), ('--list-monitors',)])
def test_startup_check_runs_at_start_before_any_device_step(rig, argv):  # noqa: F811
    _stub_startup(rig)
    rig.monkeypatch.setattr(ep_pc, 'tuning_report', lambda args, out=print: 0)
    rig.monkeypatch.setattr(rig.deploy, 'scan_report', lambda adb, log=print: rig.calls.append('scan_report'))
    rig.main(*argv)
    assert 'display_startup' in rig.calls, rig.calls
    first = rig.calls.index('display_startup')
    assert not [c for c in rig.calls[:first] if c in DEVICE_STEPS], rig.calls


@pytest.mark.parametrize('argv', [('--version',), ('--selfcheck',), ('--help',), ('--about',)])
def test_version_and_selfcheck_make_no_display_call(rig, argv):  # noqa: F811
    _stub_startup(rig)
    rig.monkeypatch.setattr(sl, 'selfcheck', lambda *a, **k: 0)

    def no_display(*a, **k):
        raise AssertionError('a display call')
    rig.monkeypatch.setattr(ep_pc, '_display_backend', no_display)
    rig.main(*argv)
    assert 'display_startup' not in rig.calls, rig.calls


def test_exception_out_of_startup_check_is_one_line_and_the_run_goes_on(rig):  # noqa: F811
    def boom(log):
        raise RuntimeError('no display driver')
    _stub_startup(rig, boom)
    assert rig.main() is None
    assert 'eyepiece_pc.run' in rig.calls
    assert [x for x in rig.out if 'Display mode' in x] == ['Display mode check skipped (no display driver).']


def test_failure_inside_startup_check_is_one_line_and_the_run_goes_on(rig):  # noqa: F811
    def broken():
        raise OSError('EnumDisplaySettings failed')
    rig.monkeypatch.setattr(ep_pc, '_display_backend', broken)
    assert rig.main() is None
    assert 'eyepiece_pc.run' in rig.calls
    assert len([x for x in rig.out if 'Display mode' in x]) == 1, rig.out


# ---- who switched: pid + process start time in the note ---------------------------------------------------------
@pytest.fixture
def child():
    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    yield p
    p.kill()
    p.wait(10)


def _started(pid):
    """The test's own read of a process start time (not display.py's), so the negative control on the old
    display.py fails by the restore decision, not by a missing function."""
    if sys.platform != 'win32':
        with open('/proc/%d/stat' % pid, encoding='utf-8') as f:
            return int(f.read().rsplit(')', 1)[1].split()[19])
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    t = [ctypes.c_ulonglong(0) for _ in range(4)]
    try:
        assert k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    finally:
        k.CloseHandle(h)
    return int(t[0].value)


def _note(path, pid, started):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(monitor=D1, before=[3840, 2160, 30, 32], set=[1920, 1080, 60, 32], time=1.0, pid=pid,
                       started=started), f)


def _fake():
    u = FakeUser32(**{D1: ((1920, 1080, 60), THIS_PC)})
    u.mon[D1]['registry'] = (3840, 2160, 30)
    return u


def test_note_of_a_live_switcher_no_restore_no_line(tmp_path, child):
    path, u, lines = str(tmp_path / 'n.json'), _fake(), []
    _note(path, child.pid, _started(child.pid))
    assert d.restore_stale(d.Win32Display(u), path, say=lines.append) is False
    assert u.calls == [] and lines == [] and os.path.exists(path)


def test_note_of_a_dead_switcher_restore_one_line(tmp_path, child):
    path, u, lines = str(tmp_path / 'n.json'), _fake(), []
    _note(path, child.pid, _started(child.pid))
    child.kill()
    child.wait(10)
    time.sleep(0.2)
    assert d.restore_stale(d.Win32Display(u), path, say=lines.append) is True
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and len(lines) == 1 and 'did not end normally' in lines[0]


def test_pid_reused_by_another_process_is_a_dead_switcher(tmp_path, child):
    """The pid runs, but its start time is not the one in the note: another process got that pid."""
    path, u, lines = str(tmp_path / 'n.json'), _fake(), []
    real = _started(child.pid)
    assert real, 'the start time of a live child must be readable'
    # t3-ci: another start time in the past on every OS (Linux counts clock ticks since boot: a CI runner's are small)
    _note(path, child.pid, real - min(10_000_000, real // 2) if real > 1 else real + 1)
    assert d.restore_stale(d.Win32Display(u), path, say=lines.append) is True
    assert len(lines) == 1 and not os.path.exists(path)


def test_the_switch_writes_pid_and_start_time(tmp_path):
    path, u = str(tmp_path / 'n.json'), FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    seen = []
    u.on_set = lambda *a: seen.append(json.load(open(path, encoding='utf-8')))
    hold = d.DisplayHold(D1, d.Win32Display(u), say=lambda s: None, path=path, kernel32=FakeKernel32())
    try:
        hold.apply('auto')
        st = seen[0] if seen else json.load(open(path, encoding='utf-8'))
        assert st['pid'] == os.getpid() and st['started'] == d.process_started(os.getpid()) and st['started']
    finally:
        hold.restore()
