"""T2-B stage 8 (contract 9, contract 14): the launcher hands the tuning and probe options to the sender.

The launcher is never started as a program here. main() runs in-process with every device step replaced:
no USB, no adb, no goggles, no elevation. The sender's real `parse_args` reads the argv the launcher built;
its `run` and `tuning_report` are recorders.
"""
import builtins
import io
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'eyepiece-pc', ROOT / 'orchestrator'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import shramko_goggles_link as sl  # noqa: E402
import eyepiece_pc  # noqa: E402
import instance_guard  # noqa: E402
import latency  # noqa: E402

REAL_PARSE = eyepiece_pc.parse_args
REAL_REACH = sl.reach_service_mode
DEVICE_STEPS = ('instance_guard', 'Adb', 'find_adb', 'reach_service_mode', 'deploy', 'eyepiece_pc.run', 'winpnp',
                'deadman.install', 'bind_winusb_elevated', 'setup_winusb', 'show_start_notice', 'goggles_usb.open')


class FakeAdb:
    def find_goggles(self):
        return False                     # not in service mode: the gate below decides

    def kill_server(self):
        pass


@pytest.fixture
def rig(monkeypatch, tmp_path):
    import deploy_goggles3 as deploy
    import goggles_usb
    calls, out, logged, argvs, runs = [], [], [], [], []
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setattr(builtins, 'input', lambda *a, **k: (_ for _ in ()).throw(AssertionError('input()')))
    for name in ('start_log', 'environment_report', 'quick_edit_off', 'update_check_at_start'):
        monkeypatch.setattr(sl, name, lambda *a, **k: '')
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))   # t3-d d0: mark keyword
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setitem(sl.LOG, 'console', io.StringIO())

    def rec(name, result=None):
        def f(*a, **k):
            calls.append(name)
            return result
        return f

    for name in ('show_start_notice', 'bind_winusb_elevated', 'setup_winusb'):
        monkeypatch.setattr(sl, name, rec(name))
    monkeypatch.setattr(sl, 'reach_service_mode', rec('reach_service_mode'))
    monkeypatch.setattr(instance_guard, 'acquire', rec('instance_guard', object()))
    adb = FakeAdb()
    monkeypatch.setattr(deploy, 'Adb', rec('Adb', adb))
    monkeypatch.setattr(deploy, 'find_adb', rec('find_adb', 'adb-simulated'))
    monkeypatch.setattr(deploy, 'deploy', rec('deploy'))
    monkeypatch.setattr(deploy, 'stop_receiver', rec('stop_receiver'))
    for k in ('receiver_started', 'selinux_wrote', 'unrestorable'):
        monkeypatch.setitem(deploy.SESSION, k, False)

    def no_open(*a, **k):
        calls.append('goggles_usb.open')
        raise AssertionError('USB opened')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(no_open))

    winpnp = types.ModuleType('winpnp')
    winpnp.__getattr__ = lambda name: rec('winpnp')
    monkeypatch.setitem(sys.modules, 'winpnp', winpnp)
    deadman = types.ModuleType('deadman')
    deadman.install = rec('deadman.install')
    deadman.session_active = lambda *a: False
    deadman.progress = lambda: None
    deadman.reset_stats_progress = lambda: None          # t3-d d0 (R-b1 part 2): called before every sender run
    deadman.in_picture_retry = lambda: False
    deadman.stats_progress = lambda line: True
    monkeypatch.setitem(sys.modules, 'deadman', deadman)

    def parse(argv=None):
        argvs.append(list(argv))
        return REAL_PARSE(argv)
    monkeypatch.setattr(eyepiece_pc, 'parse_args', parse)

    def fake_run(args, log=print):
        calls.append('eyepiece_pc.run')
        runs.append(args)
        if rig_ns.during_run:
            rig_ns.during_run(args)
    monkeypatch.setattr(eyepiece_pc, 'run', fake_run)

    def main(*argv):
        monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', *argv])
        try:
            sl.main()
        except SystemExit as e:
            return e.code
        return None

    rig_ns = types.SimpleNamespace(main=main, calls=calls, out=out, logged=logged, argvs=argvs, runs=runs, adb=adb,
                                   monkeypatch=monkeypatch, deploy=deploy, goggles_usb=goggles_usb, winpnp=winpnp,
                                   during_run=None, tmp=tmp_path)
    return rig_ns


def _fake_tuning(rig):
    """autotune.plan recorded as the step 'tune' (no DXGI, no ffmpeg); returns the Options it got."""
    import autotune
    seen = []

    def fake_plan(analysis, options, **k):
        rig.calls.append('tune')
        seen.append(options)
        return types.SimpleNamespace(messages=['measured'])
    rig.monkeypatch.setattr(autotune, 'analyse', lambda **k: {})
    rig.monkeypatch.setattr(autotune, 'plan', fake_plan)
    return seen


def test_tune_full_measures_before_any_goggles_contact_and_once(rig):
    """Review bb r1 M1: the measurement runs before service mode, adb and deadman, under the instance
    guard, and the sender (each redeploy round) gets no --tune-full."""
    tuned = _fake_tuning(rig)
    assert rig.main('--tune-full', '--preset', 'latency') is None
    c = rig.calls
    assert c.index('instance_guard') < c.index('tune') < min(c.index(s) for s in ('Adb', 'deadman.install',
                                                                                    'reach_service_mode'))
    assert c.count('tune') == 1 and len(tuned) == 1
    assert '--tune-full' not in rig.argvs[-1] and rig.runs[-1].tune_full is False


def test_tuning_json_with_tune_full_takes_the_instance_guard(rig):
    """Review bb r1 #5: a report that starts measuring ffmpeg runs only after the one-copy guard."""
    rig.monkeypatch.setattr(eyepiece_pc, 'tuning_report', lambda args, out=print: rig.calls.append('report') or 0)
    assert rig.main('--tuning-json', '--tune-full') == 0
    assert rig.calls.index('instance_guard') < rig.calls.index('report')
    assert [x for x in rig.calls if x in DEVICE_STEPS] == ['instance_guard']


@pytest.mark.parametrize('spaced', [True, False])
def test_five_tuning_and_two_probe_options_reach_the_sender(rig, spaced):
    run_dir = str(rig.tmp / 'run 1')
    (rig.tmp / 'run 1').mkdir()          # W3: the launcher refuses a run folder that does not exist
    values = [('--preset', 'quality'), ('--monitor', 'DELL U2419H'), ('--latprobe', '12'),
              ('--latprobe-dir', run_dir), ('--framing', 'flv')]
    argv = []
    for name, value in values:
        argv += [name, value] if spaced else [f'{name}={value}']
    argv += ['--tune-full', '--fps=50']
    assert sl.check_argv(argv) is None
    tuned = _fake_tuning(rig)
    assert rig.main(*argv) is None                     # a normal session that ended
    sender_argv = rig.argvs[-1]
    for name, value in values:
        assert f'{name}={value}' in sender_argv
    assert '--tune-full' not in sender_argv and '--fps=50' in sender_argv   # measured before, cache read
    args = rig.runs[-1]
    assert (args.preset, args.monitor, args.tune_full, args.latprobe, args.latprobe_dir, args.framing, args.fps) == \
        ('quality', 'DELL U2419H', False, 12.0, run_dir, 'flv', 50)
    o = tuned[0]
    assert (o.preset, o.monitor, o.fps, o.tune_full) == ('quality', 'DELL U2419H', 50, True)
    assert rig.calls.index('tune') < rig.calls.index('reach_service_mode') < rig.calls.index('deploy') \
        < rig.calls.index('eyepiece_pc.run')
    assert callable(args.on_stop) and callable(args.health_probe)


@pytest.mark.parametrize('argv', [['--list-monitors'], ['--tuning-json', '--preset', 'fps', '--monitor', '1'],
                                  ['--tuning-json', '--preset=latency']])
def test_list_monitors_and_tuning_json_need_no_goggles_guard_or_admin(rig, argv):
    seen = []
    rig.monkeypatch.setattr(eyepiece_pc, 'tuning_report', lambda args, out=print: seen.append(args) or out('{}') or 0)
    assert rig.main(*argv) == 0
    assert [c for c in rig.calls if c in DEVICE_STEPS] == []
    a = seen[0]
    assert a.list_monitors == ('--list-monitors' in argv) and a.tuning_json == ('--tuning-json' in argv)
    if '--monitor' in argv:
        assert (a.preset, a.monitor) == ('fps', '1')
    assert rig.out == ['{}']


def test_missing_value_starts_nothing(rig):
    code = rig.main('--monitor')
    assert isinstance(code, str) and 'nothing was started' in code
    assert [c for c in rig.calls if c in DEVICE_STEPS] == []


def test_latprobe_with_a_refusing_profile_deploys_nothing_and_starts_no_sender(rig):
    """The real `reach_service_mode` with a device the profile gate refuses (Integra: no service mode)."""
    mp = rig.monkeypatch
    mp.setattr(sl, 'reach_service_mode', REAL_REACH)

    def refused(*a, **k):
        rig.calls.append('gate')
        raise rig.goggles_usb.NotGoggles3('DJI Goggles Integra', 'zv901')
    mp.setattr(rig.goggles_usb.Goggles, 'open', staticmethod(refused))
    rig.winpnp.list_goggles = lambda: [{'mi': 0}]
    rig.winpnp.mode = lambda nodes: 'stock'
    rig.winpnp.goggles_name = lambda nodes: 'DJI Goggles Integra'
    with pytest.raises(sl.Fatal) as e:
        rig.main('--latprobe', '10', '--latprobe-dir', str(rig.tmp))
    assert 'Integra' in str(e.value)
    assert 'gate' in rig.calls
    for step in ('deploy', 'eyepiece_pc.run', 'stop_receiver'):
        assert step not in rig.calls                  # refused: nothing deployed, no sender, nothing to stop


def test_latprobe_session_keeps_on_stop(rig):
    """on_stop is the launcher's checked stop: the sender calling it reaches deploy.stop_receiver."""
    def during(args):
        assert args.latprobe == 5.0
        rig.deploy.SESSION['receiver_started'] = True
        args.on_stop()
    rig.during_run = during
    assert rig.main('--latprobe', '5', '--latprobe-dir', str(rig.tmp)) is None
    assert 'stop_receiver' in rig.calls
    assert rig.calls.index('eyepiece_pc.run') < rig.calls.index('stop_receiver')


def _merged_stats_line():
    """The 3 s stats line as the merged sender builds it (t2-a stage 5c): head, latency part, `stats_tail`."""
    head = ("send %5.1f fps avg | %5.1f Mbit/s | keys %d | late-dropped %d | shown %d dropped %d decode %dus"
            % (99.6, 29.8, 3, 0, 297, 0, 1450))
    lat = 'capture->push p95 %.0f ms %s' % (41, latency.PANEL_NOTE)
    stats = {'send_fps': 99.6, 'paused': False, 'health': 'ok'}
    w = {'lat_p50_ms': 21.0, 'lat_p95_ms': 33.0, 'shown_fps': 99.1}
    return head + ' | ' + lat + eyepiece_pc.stats_tail(stats, w)


def test_sender_still_builds_the_pinned_stats_line():
    src = (ROOT / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8')
    assert '"send %5.1f fps avg | %5.1f Mbit/s | keys %d | late-dropped %d | shown %d dropped %d"' in src
    assert "line += ' | ' + lat_line + stats_tail(stats, w)" in src
    assert "'capture->push p95 %.0f ms %s'" in (ROOT / 'eyepiece-pc' / 'latency.py').read_text(encoding='utf-8')


def test_launcher_logs_the_whole_stats_line_and_shows_its_head(rig):
    line = _merged_stats_line()
    assert len(line) > 118                            # longer than the window line since t2-a stage 5c

    def during(args):
        for _ in range(11):
            args.on_stats(line)
    rig.during_run = during
    rig.main()
    stats_logged = [x for x in rig.logged if x.startswith('send ')]
    assert stats_logged == [line, line]               # 1st and 11th: whole, for the report log and rc_gate
    for part in ('fps avg', 'Mbit/s', 'capture->push p95 41 ms', '| send 99.6 fps |', 'health ok'):
        assert part in stats_logged[0]
    console = sl.LOG['console'].getvalue()
    assert console.startswith('\r' + line[:60]) and 'fps avg' in console and 'Mbit/s' in console
