"""Train GUI lane B, stage B2: Watch DeoVR 360 (gui/goggles.py watch_web360 / play360 / pose).

The options the window hands to `Session.run_session` are the ones the console gets for the same choice (compared
through the launcher's own `check_argv` and `stream_options`); combinations the console refuses never come out of the
window; the DeoVR click count is one GET of exactly `/go/deovr?from=goggles-app&v=<version>`, never followed, sent
only after the session started, and its failure changes nothing. The head pose comes from the sender's
`stats['pose']` of the open 360 browser session (read only).
"""
import time

import pytest

import shramko_goggles_link as sl
from gui import jsapi as js
from test_gui_goggles import G3_BUS, INTEGRA_BUS, Bus, FakeSession, make_api, two_devices


@pytest.fixture(autouse=True)
def _browser_already_used(monkeypatch):
    """The "sign in here once" line (u164-fix F4) depends on this machine's browser profile: a fresh CI runner has
    none. These tests are about options and counts, so the profile counts as used; tests/test_web360_profile_kept.py
    checks the line itself."""
    from gui import goggles
    monkeypatch.setattr(goggles, '_browser_not_used_yet', lambda: False)


class Conn:
    """A fake http.client connection: records the one request; the site answers 302 to deovr.com."""
    made = []

    def __init__(self, host, timeout=None, status=302, fail=None):
        self.host, self.timeout, self.requests, self.closed = host, timeout, [], False
        self.status, self.fail = status, fail
        Conn.made.append(self)

    def request(self, method, path, headers=None):
        if self.fail:
            raise self.fail
        self.requests.append((method, path, dict(headers or {})))

    def getresponse(self):
        class R:
            status = self.status
            headers = {'Location': 'https://deovr.com/?utm_source=x'}
        return R()

    def close(self):
        self.closed = True


@pytest.fixture
def counted():
    Conn.made = []
    seen = []

    def count(version):
        from gui.goggles import send_count
        seen.append(send_count(version, connect=Conn))
    return seen


def console(argv):
    assert sl.check_argv(argv) is None
    return sl.stream_options(argv)


@pytest.mark.parametrize('target, fov, window, console_argv', [
    (None, None, ['--web360=deovr'], ['--web360']),
    ('deovr', None, ['--web360=deovr'], ['--web360']),
    ('DeoVR', 90, ['--web360=deovr', '--web360-fov=90'], ['--web360', '--web360-fov', '90']),
    ('youtube', 70.5, ['--web360=youtube', '--web360-fov=70.5'], ['--web360=youtube', '--web360-fov', '70.5']),
    (' https://deovr.com/abc ', '110', ['--web360=https://deovr.com/abc', '--web360-fov=110'],
     ['--web360=https://deovr.com/abc', '--web360-fov=110']),
])
def test_options_equal_the_consoles(target, fov, window, console_argv, counted):
    api, session = make_api([], count=counted.append, version='1.5.0')
    assert api.watch_web360(target, fov) == js.ok(kind='web360')
    assert session.calls == [('web360', window)]
    assert console(window) == console(console_argv)


def test_one_count_get_built_exactly_and_not_followed(counted):
    api, session = make_api([], version='1.5.0')
    api._count = lambda v: counted.append(__import__('gui.goggles', fromlist=['x']).send_count(v, connect=Conn))
    assert api.watch_web360('deovr', None)['ok'] is True
    assert len(Conn.made) == 1                                   # one connection, one request: the 302 is not followed
    c = Conn.made[0]
    assert c.host == 'drony-bydgoszcz.flyreelstudio.eu' and c.timeout == 3.0
    assert c.requests == [('GET', '/go/deovr?from=goggles-app&v=1.5.0',
                           {'User-Agent': 'ShramkoGogglesLink/1.5.0', 'Connection': 'close'})]
    assert c.closed and counted == [302]
    assert js.DEOVR_COUNT_PATH.format(version='1.5.0') == c.requests[0][1]


def test_version_is_the_launchers_and_quoted():
    from gui.goggles import count_path
    api, _ = make_api([])
    assert api._version_text() == sl.__version__
    assert count_path('1.5.0 rc&x') == '/go/deovr?from=goggles-app&v=1.5.0%20rc%26x'


def test_count_only_for_deovr_and_only_after_the_session_started(counted):
    order = []

    class S(FakeSession):
        def run_session(self, kind, options):
            order.append('session')
            return super().run_session(kind, options)
    api, _ = make_api([], session=S(), count=lambda v: order.append('count'), version='1.5.0')
    api.watch_web360('deovr', None)
    api.watch_web360('youtube', None)
    api.watch_web360('https://deovr.com/x', None)
    assert order == ['session', 'count', 'session', 'session']
    for refused in (js.fail('busy', 'A session is already running.'), js.fail('refused', '--web360 must be ...')):
        api2, s2 = make_api([], session=FakeSession(result=refused), count=counted.append)
        assert api2.watch_web360('deovr', None) == refused                 # the launcher's text, unchanged
        assert counted == []


@pytest.mark.parametrize('fail', [OSError('no network'), TimeoutError('slow'), ValueError('odd')])
def test_count_failure_never_blocks_the_session(fail):
    from gui.goggles import send_count
    Conn.made = []
    assert send_count('1.5.0', connect=lambda h, timeout=None: Conn(h, timeout, fail=fail)) is None
    assert Conn.made[0].closed

    def no_dns(host, timeout=None):
        raise OSError('getaddrinfo failed')
    assert send_count('1.5.0', connect=no_dns) is None
    api, session = make_api([], count=lambda v: send_count(v, connect=no_dns), version='1.5.0')
    assert api.watch_web360('deovr', None) == js.ok(kind='web360') and session.calls[0][0] == 'web360'


def test_bad_input_starts_nothing(counted):
    api, session = make_api([], count=counted.append)
    for target, fov in (('', None), ('   ', None), ('deovr', 'wide'), ('deovr', True), ('deovr', [90])):
        assert api.watch_web360(target, fov)['error']['code'] == 'invalid'
    assert api.play360('')['error']['code'] == 'invalid' and api.play360(None)['error']['code'] == 'invalid'
    assert session.calls == [] and counted == []


def test_play360_options_equal_the_consoles():
    api, session = make_api([])
    assert api.play360('"C:/videos/my 360.mp4"') == js.ok(kind='play360')
    assert session.calls == [('play360', ['--play360=C:/videos/my 360.mp4'])]
    assert console(session.calls[0][1]) == console(['--play360', 'C:/videos/my 360.mp4'])


def test_chosen_goggles_go_with_the_session(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    api, session = make_api(two_devices(), count=lambda v: None)
    assert api.select(G3_BUS)['ok']
    api.watch_web360('deovr', 90)
    api.play360('C:/v.mp4')
    assert session.calls == [('web360', ['--web360=deovr', '--web360-fov=90', '--goggles', G3_BUS]),
                             ('play360', ['--play360=C:/v.mp4', '--goggles', G3_BUS])]
    assert all(sl.check_argv(o) is None for _, o in session.calls)


def test_no_combination_the_console_refuses_comes_out_of_the_window(monkeypatch):
    """web360 + play360 and web360/play360 + the bridge: the console refuses them (eyepiece_pc.web360_check,
    launcher NOT_WITH_BRIDGE); the window builds each mode on its own, so none of them is ever handed on."""
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    api, session = make_api(two_devices(), count=lambda v: None)
    api.select(INTEGRA_BUS)
    api.watch_web360('deovr', 90)
    api.watch_web360('youtube', None)
    api.play360('C:/v.mp4')
    api.start_bridge(True)
    names = [{o.partition('=')[0] for o in opts} for _, opts in session.calls]
    for kind_names in names:
        assert not ('--web360' in kind_names and '--play360' in kind_names)
        assert not (sl.BRIDGE_FLAG in kind_names and kind_names & set(sl.NOT_WITH_BRIDGE))
    # u161-ux S1: the 360 site on the Integra (no head tracking) starts the bridge picture, never the web360 session;
    # review 27 M2: the own video on the Integra is refused (no play360 session)
    assert [k for k, _ in session.calls] == ['bridge', 'bridge', 'bridge']
    # and the console still refuses them, so even a list built elsewhere never reaches the goggles
    import eyepiece_pc
    with pytest.raises(SystemExit):
        eyepiece_pc.parse_args(['--source', 'desktop', '--web360=deovr', '--play360=C:/v.mp4'])
    assert '--web360' in sl.NOT_WITH_BRIDGE and '--play360' in sl.NOT_WITH_BRIDGE


class Live:
    def __init__(self, pose, alive=True, age_s=0.05):
        self.alive, self._pose, self._pt = alive, pose, time.perf_counter() - age_s

    def pose_source(self):
        return self._pose

    def pose_meta(self):
        return 7, self._pt


def test_pose_reads_the_live_360_session(monkeypatch):
    import eyepiece_pc
    from gui.goggles import GogglesApi
    busy = FakeSession(busy=True)
    live = Live({'yaw': 12.34, 'pitch': -4.46, 'roll': 0.9})
    monkeypatch.setattr(eyepiece_pc, '_WEB360_OPEN', [Live({'yaw': 1, 'pitch': 1}, alive=False), live])
    api = GogglesApi(busy, Bus().emit)
    r = api.pose()
    assert r['ok'] and (r['yaw'], r['pitch'], r['roll']) == (12.3, -4.5, 0.9) and 40 <= r['age_ms'] < 1000
    live._pose = {'yaw': -170.0, 'pitch': 30.0, 'roll': 0.0}
    assert (api.pose()['yaw'], api.pose()['pitch']) == (-170.0, 30.0)           # follows the head, no caching
    assert GogglesApi(FakeSession(busy=False), Bus().emit).pose()['error']['code'] == 'no_pose'
    live._pose = None
    assert api.pose()['error']['code'] == 'no_pose'


def test_pose_falls_back_to_the_pose_event(monkeypatch):
    import eyepiece_pc
    from gui.goggles import GogglesApi
    monkeypatch.setattr(eyepiece_pc, '_WEB360_OPEN', [])
    bus = Bus()
    api = GogglesApi(FakeSession(busy=True), bus.emit)
    assert api.pose()['error']['code'] == 'no_pose'
    bus.emit('pose', {'yaw': 5.0, 'pitch': 2.0, 'roll': 0.0, 'age_ms': 12.0})
    assert api.pose() == js.ok(yaw=5.0, pitch=2.0, roll=0.0, age_ms=12.0)
