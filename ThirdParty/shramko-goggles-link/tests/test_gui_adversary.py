"""Train GUI adversary (lead 25, 04.12): goggles-safety invariants of the program window on the real gui code with
fakes only (no launcher run, no window, no adb, no USB).

1. Every call the window's page can make (pywebview's own exposure walk over the real Desktop that host.build()
   makes) starts the bridge only through goggles.start_bridge(True) and the N3 report only through
   goggles.n3_report(True); no call carries --gui / --cli, two session modes at once, or a `--goggles` value that
   is a flag.
2. The window process (host.main) runs the session's clean stop before it stops the bundled adb server, on every
   way out of the window loop (closed, crashed, signal, loop returned with the session still running).
"""
import inspect
import itertools
import signal

import pytest

import device_profiles as dp
import gui.jsapi as js
import shramko_goggles_link as sl
from gui import goggles as goggles_mod
from gui import host
from gui import stream
from test_gui_clean_stop import FakeCore

webview_util = pytest.importorskip('webview.util')

G3_BUS, INTEGRA_BUS = 'Goggles3-AAA', 'e3t-5VPDKCA00399NQ'
G3_CODE, G3_VERDICT = dp.classify_usb(G3_BUS, {})
DEVICES = [
    {'bus_name': G3_BUS, 'code': G3_CODE, 'verdict': G3_VERDICT, 'kind': 'goggles', 'nodes': [], 'layout': {},
     'port': '1'},
    {'bus_name': INTEGRA_BUS, 'code': None, 'verdict': 'not_zv902', 'kind': 'goggles', 'nodes': [], 'layout': {},
     'port': '2'},
]
MODES = ('--web360', '--play360', sl.BRIDGE_FLAG, sl.N3_REPORT_FLAG, '--uninstall', '--restore-usb')
FUZZ = (None, True, False, 1, 0, 'true', 'yes', '', 'deovr', sl.BRIDGE_FLAG, sl.N3_REPORT_FLAG, '--gui', G3_BUS,
        INTEGRA_BUS, {}, {'goggles': INTEGRA_BUS}, {'goggles': sl.BRIDGE_FLAG}, {'monitor': sl.BRIDGE_FLAG},
        {'preset': 'fps', 'goggles': G3_BUS}, {'x': 1}, [sl.BRIDGE_FLAG], '--web360=deovr --play360=x')
SKIP = {'report.send'}      # the hub upload (network); it builds no session


@pytest.fixture
def exposed(monkeypatch):
    """(desktop, sessions, exposed {name: fn}) with Session's start / stop recorded instead of run."""
    sessions = []

    def run_session(self, kind, options):
        sessions.append((kind, [str(o) for o in options]))
        return js.ok(kind=kind)

    monkeypatch.setattr(stream.Session, 'run_session', run_session)
    monkeypatch.setattr(stream.Session, 'busy', lambda self: False)
    monkeypatch.setattr(stream.Session, 'clean_stop', lambda self, reason: js.ok(clean=True, text=''))
    monkeypatch.setattr(goggles_mod, 'send_count', lambda *a, **k: None)          # no DeoVR count GET
    monkeypatch.setattr(goggles_mod, 'web360_live_pose', lambda: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: 'env', raising=False)
    import gui.home as home_mod
    monkeypatch.setattr(home_mod.os, 'startfile', lambda p: None, raising=False)  # open_logs: no Explorer
    monkeypatch.setattr(home_mod.subprocess, 'Popen', lambda *a, **k: None)
    # review 26 R2-1: Home's Start lists the bus fresh (gui/home.py _start_path); it sees the same two devices as the
    # table, never this PC's real bus (tests/conftest.py fails a real winpnp.usb_nodes read)
    import winpnp
    monkeypatch.setattr(winpnp, 'dji_devices', lambda nodes=None: [dict(d) for d in DEVICES])
    program = host.build([], guard='held', core=FakeCore())
    program.desktop.goggles._pnp = lambda: [dict(d) for d in DEVICES]
    return program.desktop, sessions, exposed_functions(program.desktop)


def exposed_functions(obj, base='', out=None, seen=None):
    """{name: bound callable} by the walk pywebview's inject_pywebview() does over js_api (webview/util.py,
    get_functions, pywebview 6.2.1): public names only; methods and functions are exposed; classes and non-callable
    objects with a __module__ are walked into. The rule lines are pinned below against the installed pywebview."""
    out = {} if out is None else out
    seen = set() if seen is None else seen
    if id(obj) in seen:
        return out
    seen.add(id(obj))
    for name in dir(obj):
        if name.startswith('_'):
            continue
        full = f'{base}.{name}' if base else name
        try:
            attr = getattr(obj, name)
        except Exception:  # noqa: BLE001
            continue
        if not getattr(attr, '_serializable', True):
            continue
        if inspect.ismethod(attr) or inspect.isfunction(attr):
            out[full] = attr
        elif inspect.isclass(attr) or (isinstance(attr, object) and not callable(attr) and hasattr(attr, '__module__')):
            exposed_functions(attr, full, out, seen)
    return out


def test_the_exposure_walk_is_pywebviews():
    src = inspect.getsource(webview_util)
    for rule in ("if name.startswith('_'):", 'if inspect.ismethod(attr) or inspect.isfunction(attr):',
                 "isinstance(attr, object) and not callable(attr) and hasattr(attr, '__module__')"):
        assert rule in src, rule


def _call_all(fns, sessions):
    """Every exposed function with every fuzz argument tuple; returns [(name, args, kind, options)]."""
    out = []
    for name in sorted(fns):
        if name in SKIP:
            continue
        fn = fns[name]
        n = len([p for p in inspect.signature(fn).parameters.values()
                 if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        for args in itertools.product(FUZZ, repeat=n):
            del sessions[:]
            try:
                fn(*args)
            except Exception:  # noqa: BLE001 - a refusal by exception is fine; only started sessions count
                pass
            out += [(name, args, kind, opts) for kind, opts in sessions]
    return out


def test_every_page_call_starts_the_bridge_and_n3_only_through_their_risk_box(exposed):
    desktop, sessions, fns = exposed
    assert 'goggles.start_bridge' in fns and 'goggles.n3_report' in fns and 'home.start' in fns
    started = _call_all(fns, sessions)
    assert started, 'the sweep started no session at all'
    bridge = [s for s in started if sl.BRIDGE_FLAG in s[3]]
    n3 = [s for s in started if sl.N3_REPORT_FLAG in s[3]]
    assert bridge and n3                      # positive control: the boxed buttons do start them
    assert any(s[0] == 'home.start' for s in started)   # Home's own start path is swept, not refused (R2-1)
    # train 1.6.1 S1 (Integra supported): Home, the Simulator and the 360 tab may start the bridge for a device the USB
    # list shows as Integra (no risk box); every bridge start without the ticked box targets that Integra and never
    # carries the Goggles 2 consent flag; the consent flag comes only from the Goggles screen's start_bridge(True)
    # (the bridge itself refuses a Goggles 2 without it, contract C1)
    consent = getattr(sl, 'GOGGLES2_CONSENT_FLAG', '--goggles2-consent')
    assert any(s[0] == 'goggles.start_bridge' and s[1][0] is True for s in bridge), bridge   # the box path works
    for name, args, kind, opts in bridge:
        assert kind == 'bridge', (name, args, opts)
        if not (name == 'goggles.start_bridge' and args[0] is True):
            assert consent not in opts and opts[-2:] == ['--goggles', INTEGRA_BUS], (name, args, opts)
    assert all(s[0] == 'goggles.start_bridge' and s[1][0] is True for s in started if consent in s[3]), started
    for name, args, kind, opts in n3:
        assert name == 'goggles.n3_report' and args[0] is True and kind == 'n3_report', (name, args, opts)
    for name, args, kind, opts in started:
        assert '--gui' not in opts and '--cli' not in opts, (name, args, opts)
        modes = {o.split('=', 1)[0] for o in opts} & set(MODES)
        assert len(modes) <= 1, (name, args, opts)                  # no web360 + play360, bridge + 360, ...
        assert (kind == 'bridge') == (sl.BRIDGE_FLAG in opts), (name, args, opts)
        for i, o in enumerate(opts):
            if o == '--goggles':
                assert i + 1 < len(opts) and not opts[i + 1].startswith('-'), (name, args, opts)


def test_a_table_choice_reaches_the_run_only_as_a_bus_name_of_a_listed_device(exposed):
    desktop, sessions, fns = exposed
    g = desktop.goggles
    for bad in (sl.BRIDGE_FLAG, 'Goggles3-ZZZ', G3_BUS + ' ' + sl.BRIDGE_FLAG, '', None):
        g.select(bad)
        del sessions[:]
        g.watch_web360('deovr', None)
        assert not sessions or '--goggles' not in sessions[-1][1], (bad, sessions)   # refused, or cleared: no target
    assert g.select(INTEGRA_BUS)['ok'] is True
    del sessions[:]
    g.watch_web360('deovr', None)
    # 1.6.1 S1: the 360 tab on an Integra streams the desktop with the site open (bridge path), on that Integra only
    assert sessions[-1][1][-2:] == ['--goggles', INTEGRA_BUS]
    assert '--goggles2-consent' not in sessions[-1][1]


# -- 2. host.main: the session's stop before the bundled adb server goes --------------------------------------------

class FakeServer:
    url = 'http://127.0.0.1:1/t/'

    def __init__(self, api=None, on_gone=None, **_):
        self.api, self.on_gone = api, on_gone

    def start(self):
        return self

    def close(self):
        pass


def test_dead_man_request_comes_before_the_launchers_own_stop_at_a_park_point():
    """The flaky lane A test (`test_launcher_core_stops_like_ctrl_c[exception]`) diagnosed: begin_stop makes the
    window's next park point raise Ctrl+C at once, so at a park point main()'s finally (stop_once) can run before
    or during the dead-man request, which runs on its own thread. An adb answer of 0.3 s makes that order fixed."""
    import time

    from test_gui_clean_stop import fake_launcher, make
    record = []
    core = stream.LauncherCore(guard='held', launcher=fake_launcher(record))
    _, session, program, _, bus = make(core, join_s=10)
    assert session.run_session('picture', ['--preset', 'fps'])['ok'] is True
    deadline = time.monotonic() + 5
    while (core.deploy is None or 'stats' not in bus.last) and time.monotonic() < deadline:
        time.sleep(0.01)
    real = core.deploy.request_stop

    def slow(adb, timeout):
        time.sleep(0.3)                  # one adb command: 0.1-2.5 s on a real link
        real(adb, timeout)

    core.deploy.request_stop = slow
    program.desktop.home.stop()
    assert record.count('request_stop') == 1 and record.count('stop_once') == 1, record
    assert record.index('request_stop') < record.index('stop_once'), record


@pytest.mark.parametrize('how', ['closed', 'exception', 'signal', 'loop_returned'])
def test_window_process_stops_the_session_before_the_adb_server_goes(how, monkeypatch):
    core = FakeCore()
    built = {}
    real_build = host.build

    def build(argv, guard=None, core_=None):
        p = real_build(argv, guard=guard, core=core)
        p.devices = None                       # no PnP listing in this test
        built['p'] = p
        return p

    def run_window(program, server):
        assert program.desktop.home.start({})['ok'] is True
        if how == 'exception':
            raise RuntimeError('the window loop crashed')
        if how == 'signal':
            program.on_signal(signal.SIGTERM)
        elif how == 'closed':
            assert program.on_closing() is False and program.closed.wait(10)
        # 'loop_returned': the window went away without its closing event; the session still runs here

    monkeypatch.setattr(host, 'build', build)
    monkeypatch.setattr(host, 'run_window', run_window)
    monkeypatch.setattr(host, 'window_available', lambda: True)
    monkeypatch.setattr(host, 'UiServer', FakeServer)
    monkeypatch.setattr(host, 'install_signals', lambda program: None)
    monkeypatch.setattr(host.atexit, 'register', lambda fn: None)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: 'guard')
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: core.calls.append('adb_server_stopped'))
    if how == 'exception':
        with pytest.raises(RuntimeError):
            host.main([])
    else:
        assert host.main([]) == 0
    calls, session = core.calls, built['p'].session
    assert session.stops == 1 and not session.busy()
    assert calls.count('request_stop') == 1 and calls.count('stop_once') == 1, calls
    assert calls.index('request_stop') < calls.index('launcher_finally') < calls.index('adb_server_stopped'), calls
    assert calls.index('stop_once') < calls.index('adb_server_stopped'), calls
