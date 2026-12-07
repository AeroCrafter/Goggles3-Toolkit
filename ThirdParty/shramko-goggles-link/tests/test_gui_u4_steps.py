"""Train GUI lane A stage 3a, item 5 (plan section 13, U3/U4): the session's 'status' event carries step, step_id,
step_n, steps_total, since from the launcher's own milestones (old keys state / kind / text unchanged), and before
any session a read-only device check emits 'nogoggles' / 'ready' at most every 2 s while Home is idle."""
import io
import sys
import threading
import time

import gui.jsapi as js
import shramko_goggles_link as sl
from gui import home, host, stream

import deploy_goggles3  # noqa: E402,I001 - on sys.path once the launcher is imported
import device_profiles  # noqa: E402
import winpnp  # noqa: E402
from test_gui_launcher_hook import real_launcher  # noqa: F401 - the real main() with every goggles step faked

START = ['starting', 'looking', 'service', 'install', 'picture', 'confirmed']
STOP = ['request', 'receiver', 'selinux']


class Rec:
    def __init__(self):
        self.events = []

    def __call__(self, name, payload):
        self.events.append((name, payload))

    def statuses(self):
        return [p for n, p in self.events if n == 'status']


class KeptLog(io.StringIO):
    def close(self):
        self.kept = self.getvalue()
        super().close()


def test_milestone_lines_through_the_tap_become_steps_and_reach_the_file_unchanged():
    rec = Rec()
    ev = stream.Events(stream.Session(core=None, emit=rec), 'picture')
    fh = io.StringIO()
    tap = stream.LineTap(fh, ev.line)
    ev.checks_passed()
    text = ('environment\nWaiting for the goggles: switch DJI Goggles 3 on and connect them\n'
            'Goggles found on USB (Goggles3).\n')
    for chunk in (text, 'Service mode is on. Installing the receiver in the goggles...', '\n',
                  'Receiver is running. Starting the picture...\n', '      bridge stopped\n', 'half a line'):
        tap.write(chunk)                             # print() writes the text and the '\n' separately
    assert fh.getvalue() == text + ('Service mode is on. Installing the receiver in the goggles...\n'
                                    'Receiver is running. Starting the picture...\n      bridge stopped\nhalf a line')
    st = rec.statuses()
    assert [p['step_id'] for p in st] == ['looking', 'service', 'install', 'picture', 'selinux']
    assert [p['step_n'] for p in st] == [1, 2, 3, 4, 3] and [p['steps_total'] for p in st] == [5, 5, 5, 5, 3]
    assert [p['state'] for p in st] == ['waiting'] * 4 + ['stopping']
    assert all(p['text'] == stream.STATE_TEXT[p['state']] and p['kind'] == 'picture' for p in st)
    assert [p['since'] for p in st] == sorted(p['since'] for p in st)
    ev.line('Receiver is running. Starting the picture...')   # a start step never follows a stop step
    ev.line('      bridge stopped')                              # the same step twice: no second event
    assert len(rec.statuses()) == 5


def test_real_main_session_emits_every_start_and_stop_step_in_order(real_launcher, monkeypatch):  # noqa: F811
    rec, _ = real_launcher
    log = KeptLog()
    monkeypatch.setattr(sl, 'LOG', {'path': None, 'fh': None, 'console': None})
    streams = (sys.stdout, sys.stderr)

    def start_log():                                 # the real start_log's effect, into memory
        sl.LOG.update(fh=log, console=sys.stdout)
        sys.stdout, sys.stderr = sl.Tee(sys.stdout, log), sl.Tee(sys.stderr, log)

    monkeypatch.setattr(sl, 'start_log', start_log)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: print(text, flush=True))   # the real say, no deadman

    def stop_receiver(adb, log=None, warn=None):
        log('      bridge stopped')
        log('      SELinux: Enforcing')
        deploy_goggles3.SESSION['receiver_started'] = False

    monkeypatch.setattr(deploy_goggles3, 'stop_receiver', stop_receiver)
    bus = host.Bus()
    seen = Rec()
    bus.sinks.append(seen)
    session = stream.Session(stream.LauncherCore(guard='held-by-window'), emit=bus.emit, join_s=10)
    assert session.run_session('picture', ['--preset', 'fps']) == js.ok(kind='picture')
    deadline = time.monotonic() + 10
    while 'stats' not in bus.last and time.monotonic() < deadline:
        time.sleep(0.01)
    assert session.clean_stop('button')['clean'] is True
    st = seen.statuses()
    assert [p.get('step_id') for p in st] == START + STOP + [None]          # the last one = 'ended' (no step)
    assert st[-1]['state'] == 'ended' and st[START.index('confirmed')]['state'] == 'picture'
    assert 'Service mode is on. Installing the receiver' in log.kept and 'bridge stopped' in log.kept
    assert sl.LOG['fh'] is None and (sys.stdout, sys.stderr) == streams     # the tap closed with the log


# -- the device check before any session ------------------------------------------------------------------------

def _watch(results, every_s=home.DEVICE_EVERY_S):
    bus = host.Bus()
    session = stream.Session(core=None, emit=bus.emit)
    it = iter(results)
    return home.DeviceWatch(session, bus, every_s=every_s, lister=lambda: next(it)), session, bus


def test_device_check_emits_nogoggles_then_ready_only_on_change_and_only_while_idle():
    assert home.DEVICE_EVERY_S <= 2.0
    none = ('nogoggles', home.NOGOGGLES_TEXT, None)
    g3 = ('ready', home.READY_TEXT % 'Goggles3', 'Goggles3')
    w, session, bus = _watch([none, none, g3, g3, g3])
    assert w.check() == {'state': 'nogoggles', 'kind': None, 'text': home.NOGOGGLES_TEXT, 'device': None}
    assert w.check() is None                                     # unchanged: no event
    assert w.check()['state'] == 'ready' and bus.last['status']['device'] == 'Goggles3'
    reads = w.reads
    session._thread = threading.current_thread()                 # a session runs: no listing at all
    assert w.check() is None and w.reads == reads
    assert session.emit_idle('status', {'state': 'ready'}) is False
    session._thread = None
    bus.emit('status', {'state': 'ended', 'kind': None, 'text': 'The session ended.'})
    assert w.check() is None and w.reads == reads + 1            # the result sentence stays until the next Start;
    assert bus.last['status']['state'] == 'ended' and w.seen['device'] == 'Goggles3'   # R1: the device is read again
    bus.emit('status', {'state': 'idle', 'kind': None, 'text': stream.STOPPED_TEXT})
    assert w.check()['state'] == 'ready'                         # after 'idle' (window start): Home learns the device


def test_device_watch_thread_polls_and_stops():
    w, _, bus = _watch([('nogoggles', home.NOGOGGLES_TEXT, None)] * 1000, every_s=0.05)
    w.start()
    time.sleep(0.5)
    w.stop()
    n = w.reads
    assert 3 <= n and bus.last['status']['state'] == 'nogoggles'
    time.sleep(0.2)
    assert w.reads == n


def test_goggles_on_usb_reads_only_the_pnp_listing(monkeypatch):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [])
    assert home.goggles_on_usb() == ('nogoggles', home.NOGOGGLES_TEXT, None)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [{'mi': None, 'bus_name': 'Goggles3-1234'}])
    model = device_profiles.lookup('zv902').name
    assert home.goggles_on_usb() == ('ready', home.READY_TEXT % model, model)

    def two():
        raise device_profiles.TwoGoggles(['Goggles3-1', 'Goggles3-2'])
    monkeypatch.setattr(winpnp, 'list_goggles', two)
    assert home.goggles_on_usb() == ('ready', home.TWO_TEXT, None)


def test_home_status_carries_the_step_and_now():
    bus = host.Bus()
    session = stream.Session(core=None, emit=bus.emit)
    ev = stream.Events(session, 'picture')
    ev.status('install')
    r = home.HomeApi(session, bus).status()
    assert r['ok'] and r['state'] == 'waiting' and r['text'] == stream.WAITING_TEXT
    assert (r['step_id'], r['step_n'], r['steps_total']) == ('install', 3, 5) and r['now'] >= r['since']


def test_program_holds_the_device_watch_and_quit_stops_it():
    p = host.build([], guard='g', core=object())
    assert isinstance(p.devices, home.DeviceWatch) and not p.devices.stopped.is_set()
    p.quit()
    assert p.devices.stopped.is_set()
