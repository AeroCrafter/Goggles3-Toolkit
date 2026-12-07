"""Review 26 of lane gui-integra-ux (HEAD 4437674 over 6de0d2b): failing scenarios. Not part of the lane; run from the
worktree: `cd C:/dev/ggl-wt/gui-integra-ux && venv313 python -X utf8 -m pytest <this file> -q -p no:cacheprovider`.
No goggles, no launcher, no window: fake listing and a fake session that only records what Home would start.
"""
import pytest

import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
import gui.jsapi as js
from gui import home, host

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402
from test_gui_goggles import two_devices  # noqa: E402 - synthetic PnP: a Goggles 3 + the real Integra's layout


@pytest.fixture(autouse=True)
def _synthetic_pnp(monkeypatch):
    """Lane addition (the test bodies are the reviewer's, verbatim): Home's Start reads the PnP list fresh for the
    device it will start (`--goggles` from the table), so the bus is a synthetic Goggles 3 + Integra, never this PC's."""
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: two_devices())


INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'
G3_LISTING = ('ready', home.READY_TEXT % 'DJI Goggles 3', 'DJI Goggles 3')
INTEGRA_LISTING = ('ready', home.BRIDGE_HINT, home.BRIDGE_DEVICE, 'bridge')
ENDED = {'state': 'ended', 'kind': None, 'text': 'Stopped.'}       # stream.Session._stop / _ended after any session


class FakeSession:
    def __init__(self, bus):
        self.bus, self.runs = bus, []

    def busy(self):
        return False

    def emit_idle(self, name, payload):
        self.bus.emit(name, payload)
        return True

    def run_session(self, kind, options):
        self.runs.append((kind, list(options)))
        return js.ok(kind=kind)


def _home(first):
    bus = host.Bus()
    s = FakeSession(bus)
    now = [first]
    w = home.DeviceWatch(s, bus, lister=lambda: now[0])
    api = home.HomeApi(s, bus)
    api._devices = w
    w.check()                                   # Home 'ready' with the first device
    return bus, s, w, api, now


# -- Review, major R1: Home's guard reads DeviceWatch.seen, which the watch stops refreshing once a session ran -------

def test_r1a_goggles3_plugged_after_an_integra_session_starts_from_home():
    bus, s, w, api, now = _home(INTEGRA_LISTING)
    bus.emit('status', ENDED)                   # the bridge ran on the Goggles screen and ended: Home shows "Start again"
    now[0] = G3_LISTING                         # the Integra unplugged, a Goggles 3 plugged in
    for _ in range(5):
        w.check()                               # 10 s of watch ticks: none reads the listing ('ended' is not idle)
    r = api.start({})
    # HEAD: refused with the Virtual Flight hint + jump to the Goggles screen, on every click until the app restarts
    assert s.runs == [('picture', [])], r


def test_r1b_integra_plugged_after_a_goggles3_session_is_not_given_the_goggles3_session():
    bus, s, w, api, now = _home(G3_LISTING)
    bus.emit('status', ENDED)                   # a Goggles 3 session ended
    now[0] = INTEGRA_LISTING                    # the Goggles 3 unplugged, an Integra plugged in
    for _ in range(5):
        w.check()
    r = api.start({})
    # HEAD: run_session('picture') -> "Switching the goggles to service mode" -> the console refusal (F2 again, U5)
    assert s.runs == [] and r['error']['code'] == 'bridge', (s.runs, r)


# -- Review, minor R2: the guard ignores the device Start targets (the Goggles table selection, --goggles) -----------

def test_r2_home_start_for_the_integra_chosen_in_the_table_is_not_the_goggles3_session():
    # Goggles 3 + Integra on USB: pick_device lists the Goggles 3 ("DJI Goggles 3 connected."), the table selection is
    # the Integra (the user clicked its row to start the bridge), home.html chosen() passes it as goggles.
    bus, s, w, api, now = _home(G3_LISTING)
    r = api.start({'goggles': INTEGRA_BUS})
    # HEAD: the Goggles 3 session with --goggles e3t-... (launcher refuses). u161-ux S1: the Integra is supported, so
    # Home starts the same bridge session as the Goggles screen, for the chosen Integra
    assert s.runs == [('bridge', ['--experimental-bridge', '--goggles', INTEGRA_BUS])], (s.runs, r)


# -- Adversary, minor A1: Home starts the bridge without the risk box when the window was opened with the flag -------

def test_a1_home_start_never_passes_the_bridge_flag():
    # `ShramkoGogglesLink.exe --gui --experimental-bridge`: main() -> gui.launch(argv minus --gui) -> host.build(argv)
    # -> HomeApi(base_options=['--experimental-bridge']). The guard only stops it while the watch's snapshot says
    # 'bridge'; a Goggles 3 snapshot (both on USB, or stale after a session) lets Home's Start run the bridge.
    program = host.build([device_profiles.BRIDGE_FLAG], core=object())
    api = program.desktop.home
    fake = FakeSession(host.Bus())
    api._session = fake
    api._devices = type('W', (), {'seen': {'state': 'ready', 'device': 'DJI Goggles 3'}})()
    api.start({})          # round 2: no table choice, so the start reaches the base options (not the R2 refusal)
    assert fake.runs, 'Home started nothing: the bridge-flag path was not reached'
    assert not any(device_profiles.BRIDGE_FLAG in o for _, o in fake.runs), fake.runs
