"""Lane d stage 1: feed validation, the start decision, version compare, the state file and the texts."""
import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

import update_notice as un

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / 'update_feed_fixtures'
PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
NOW = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))
DAY = 24 * 3600


def state(**kw):
    st = un.fresh_state()
    st.update({'bucket': 0, 'serial': 5})
    st.update(kw)
    return st


def raw(name):
    from update_stub_server import fixture_bytes
    return fixture_bytes(name)


def lines_for(name, st=None, version='1.3.1', now=NOW):
    st = st if st is not None else state()
    feed = un.parse_feed(raw(name), st)
    return un.decide(feed, st, version, 'windows', page=PAGE, now=now) if feed else []


# --- fixtures: only normal and safety produce lines --------------------------------------------------------

ALL_FIXTURES = ['normal.json', 'safety.json', 'old.json', 'downgrade.json', 'ansi.json', 'link.json',
                'bad-help-url.json', 'big.json', 'schema2.json', 'garbage.bin']


@pytest.mark.parametrize('name', ALL_FIXTURES)
def test_only_normal_and_safety_produce_lines(name):
    got = lines_for(name)
    if name in ('normal.json', 'safety.json'):
        assert got and any(PAGE in line for line in got)
    else:
        assert got == [], (name, got)


@pytest.mark.parametrize('name', ['old.json', 'ansi.json', 'link.json', 'bad-help-url.json', 'big.json',
                                  'schema2.json', 'garbage.bin'])
def test_bad_fixture_is_refused_at_parse(name):
    assert un.parse_feed(raw(name), state()) is None


def test_fixture_sizes():
    assert len(raw('big.json')) > 5000 and len(raw('normal.json')) < 2048


def test_link_line_refused():
    assert un.parse_feed(raw('link.json'), state()) is None


def test_old_serial_is_a_rollback():
    assert un.parse_feed(raw('old.json'), state(serial=5)) is None
    assert un.parse_feed(raw('old.json'), state(serial=2)) is not None      # same file, lower cached serial
    assert un.parse_feed(raw('normal.json'), state(serial=12)) is None      # equal serial: not a change


def test_downgrade_parses_but_shows_nothing():
    st = state()
    feed = un.parse_feed(raw('downgrade.json'), st)
    assert feed is not None and feed['safety'] is True
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW) == []


def test_normal_text_exact():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    got = un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert got[:5] == ['A newer version, 1.3.2, is out (you have 1.3.1). What was fixed:',
                       '  - The picture no longer stops when the PC wakes from sleep',
                       '  - Back on the goggles now ends the session at once',
                       '  - Less delay with the processor encoder',
                       'Download it when convenient: ' + PAGE]
    assert got[5] == ('Do you use Goggles N3? We would like to hear how it goes. '
                      'https://github.com/AndriiShramko/shramko-goggles-link/issues/60')


def test_safety_text_exact_and_every_start():
    st = state()
    feed = un.parse_feed(raw('safety.json'), st)
    first = un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert first == ['Version 1.3.3 fixes a goggles-safety problem (you have 1.3.1). Please install it before '
                     'you use the goggles with this program again: ' + PAGE,
                     'What was fixed:',
                     '  - The goggles go back to their stock state when the cable is pulled during the start']
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + 60) == first


# --- rollout, once per day, after-update, help --------------------------------------------------------------

def test_rollout_bucket_edge():
    feed = un.parse_feed(raw('normal.json'), state())     # rollout_percent 10
    assert un.decide(feed, state(bucket=9), '1.3.1', 'windows', page=PAGE, now=NOW)[0].startswith('A newer')
    shown = un.decide(feed, state(bucket=10), '1.3.1', 'windows', page=PAGE, now=NOW)
    assert not any(line.startswith('A newer') for line in shown)


def test_once_per_day_per_version():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    feed['help'] = None
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + 3600) == []
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY)
    newer = dict(feed, latest='1.3.3', serial=20)          # a new version shows on the same day
    assert un.decide(newer, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY)


def test_updated_to_once():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    feed['help'] = None
    got = un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW)
    assert got[0] == 'Updated to 1.3.2. What was fixed:' and len(got) == 4
    assert un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW + 2 * DAY) == []


def test_help_once_per_id_and_version():
    st = state(bucket=50)                                   # update notice hidden by rollout: help only
    feed = un.parse_feed(raw('normal.json'), st)
    assert len(un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)) == 1
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY) == []
    assert len(un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW + DAY)) == 4 + 1   # updated + help


def test_help_filters():
    feed = un.parse_feed(raw('normal.json'), state())
    def help_lines(version='1.3.1', os_name='windows', model=None, **filters):
        f = dict(feed, help=dict(feed['help'], **filters))
        return [x for x in un.decide(f, state(bucket=99, model=model), version, os_name, page=PAGE, now=NOW)
                if 'issues/60' in x]
    assert help_lines()
    assert help_lines(os_name='mac') == []
    assert help_lines(version='1.4.0') == []                # below 1.4.0 only
    assert help_lines(models=['Goggles N3']) == []          # unknown model never matches
    assert help_lines(models=['Goggles N3'], model='Goggles 3') == []
    assert help_lines(models=['Goggles N3'], model='goggles n3')


# --- validation details ------------------------------------------------------------------------------------

def mutate(**kw):
    obj = json.loads(raw('normal.json'))
    obj.update(kw)
    return un.parse_feed(json.dumps(obj).encode(), state())


@pytest.mark.parametrize('bad', ['bidi \u202e line', 'cr\rline', 'tab\tline', 'see www.example.com',
                                 'mail me@example.com', '', 'x' * 101])
def test_text_filters(bad):
    assert mutate(fixed=['ok', bad]) is None


@pytest.mark.parametrize('url', ['https://github.com/AndriiShramko.evil.com/x', 'http://github.com/AndriiShramko/x',
                                 'https://github.com/AndriiShramko/', 'https://evil.com/https://github.com/AndriiShramko/',
                                 'https://github.com/AndriiShramko/x y', 'https://github.com/AndriiShramko/@x',
                                 'https://drony-bydgoszcz.flyreelstudio.eu.evil.com/'])
def test_help_url_prefix_cannot_be_fooled(url):
    obj = json.loads(raw('normal.json'))
    obj['help']['url'] = url
    assert un.parse_feed(json.dumps(obj).encode(), state()) is None


@pytest.mark.parametrize('kw', [{'schema': True}, {'serial': True}, {'serial': '13'}, {'latest': '1.3'},
                                {'latest': '1.3.2-beta'}, {'latest': '1.3.2\n'}, {'safety': 1},
                                {'rollout_percent': 101}, {'rollout_percent': -1}, {'fixed': []},
                                {'fixed': ['a'] * 6}, {'fixed': 'one line'}, {'help': {'id': 'x'}}])
def test_schema_rules(kw):
    assert mutate(**kw) is None


def test_deep_nesting_and_non_object():
    assert un.parse_feed(b'[' * 3000 + b']' * 3000, state()) is None
    assert un.parse_feed(b'[1, 2]', state()) is None
    assert un.parse_feed(None, state()) is None


def test_version_compare():
    assert un.is_newer('1.10.0', '1.9.9') and un.is_newer('2.0.0', '1.99.99')
    assert not un.is_newer('1.3.1', '1.3.1') and not un.is_newer('1.3.0', '1.3.1')
    assert not un.is_newer('1.3.x', '1.3.1') and un.version_tuple('01.2.3') == (1, 2, 3)


# --- state file ---------------------------------------------------------------------------------------------

def test_state_roundtrip_atomic(tmp_path):
    p = tmp_path / 'sub' / 'update-check.json'
    st = un.load_state(str(p))
    assert 0 <= st['bucket'] <= 99 and st['serial'] == 0
    feed = un.parse_feed(raw('normal.json'), st)
    un.store_feed(st, feed)
    un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    un.save_state(st, str(p))
    assert os.listdir(p.parent) == ['update-check.json']   # no temp file left
    back = un.load_state(str(p))
    assert back == st and back['serial'] == 12
    assert un.parse_feed(raw('normal.json'), back) is None  # cached serial now guards against replays


@pytest.mark.parametrize('content', [b'{not json', b'\xff\xfe\x00', b'[]', b'{"bucket": "x"}', b'x' * 20000])
def test_corrupt_state_is_fresh(tmp_path, content):
    p = tmp_path / 'update-check.json'
    p.write_bytes(content)
    st = un.load_state(str(p))
    assert st['serial'] == 0 and st['feed'] is None and 0 <= st['bucket'] <= 99


def test_tampered_cached_feed_is_dropped(tmp_path):
    p = tmp_path / 'update-check.json'
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    st['feed'] = dict(feed, fixed=['\x1b[31mred'])
    p.write_text(json.dumps(st), encoding='utf-8')
    assert un.load_state(str(p))['feed'] is None


def test_save_replaces_existing_file(tmp_path):
    p = tmp_path / 'update-check.json'
    p.write_text('old', encoding='utf-8')
    un.save_state(state(serial=7), str(p))
    assert un.load_state(str(p))['serial'] == 7


def test_check_due_and_future_stamp():
    assert un.check_due(state(), now=NOW)
    assert not un.check_due(state(last_ok=NOW - 3600), now=NOW)
    assert un.check_due(state(last_ok=NOW - DAY - 1), now=NOW)
    assert not un.check_due(state(last_ok=NOW - 2 * DAY, last_fail=NOW - 3600), now=NOW)
    assert un.check_due(state(last_ok=NOW + 2 * DAY), now=NOW)            # clock moved back: due


# --- texts and module safety ---------------------------------------------------------------------------------

def test_texts_pass_the_tone_scan():
    spec = importlib.util.spec_from_file_location('tsn', ROOT / 'tests' / 'test_start_notice.py')
    tsn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tsn)
    for text in (un.UPDATE_AVAILABLE, un.UPDATE_SAFETY, un.UPDATED_TO, un.HELP_WANTED):
        assert not any(b in text.lower() for b in tsn.BANNED), text
        for rx in (tsn.LATENCY_NUMBER, tsn.SHOUTING, tsn.FUTURE_DATE):
            assert not rx.search(text), text


def test_module_cannot_reach_the_goggles():
    import ast
    tree = ast.parse((ROOT / 'orchestrator' / 'update_notice.py').read_text(encoding='utf-8'))
    names = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not names & {'deploy_goggles3', 'goggles_usb', 'winpnp', 'deadman', 'subprocess', 'usb'}


# --- stage 2: background check against the local stub server ----------------------------------------------

ALLOWED_HEADERS = {'host', 'user-agent', 'accept-encoding', 'connection', 'if-none-match'}


@pytest.fixture
def stub():
    from update_stub_server import StubServer
    s = StubServer()
    yield s
    s.close()


class Run:
    """check_once with a fake clock, no jitter wait and short timeouts; collects log lines and sleeps."""
    def __init__(self, tmp_path):
        self.path = str(tmp_path / 'update-check.json')
        self.logs, self.sleeps = [], []

    def __call__(self, urls, now=NOW, timeout=0.5, jitter=0):
        return un.check_once(urls, self.path, self.logs.append, now=now, sleep=self.sleeps.append,
                             jitter=jitter, timeout=timeout)

    def state(self):
        return un.load_state(self.path)

    def seed(self, **kw):
        st = state(**kw)
        un.save_state(st, self.path)
        return st


def test_200_stores_feed_etag_and_stamp(stub, tmp_path, capsys):
    run = Run(tmp_path)
    assert run([stub.url('ok'), stub.url('e500')]) == 'ok'
    st = run.state()
    assert st['feed']['latest'] == '1.3.2' and st['serial'] == 12 and st['last_ok'] == NOW
    assert st['etags'] == {stub.url('ok'): '"feed-v1"'}
    assert len(stub.requests) == 1                         # fallback not asked when the primary answers
    assert run.logs == ['update check: 200 from 127.0.0.1'] and run.sleeps == [0]
    assert capsys.readouterr().out == ''                    # the thread never prints


def test_304_keeps_cache_and_updates_stamp(stub, tmp_path):
    run = Run(tmp_path)
    assert run([stub.url('ok')]) == 'ok'
    before = run.state()
    later = NOW + DAY + 60
    assert run([stub.url('ok')], now=later) == 'not-modified'
    after = run.state()
    assert dict(stub.requests[1]['headers']).get('If-None-Match') == '"feed-v1"'
    assert after['feed'] == before['feed'] and after['serial'] == 12 and after['last_ok'] == later
    assert run.logs[-1] == 'update check: 304 from 127.0.0.1'


@pytest.mark.parametrize('primary', ['e500', 'e429', 'stall', 'big'])
def test_primary_failure_uses_fallback(stub, tmp_path, primary):
    run = Run(tmp_path)
    t0 = time.monotonic()
    assert run([stub.url(primary), stub.url('ok')]) == 'ok'
    assert time.monotonic() - t0 < 5                       # the stall is cut by the timeout, not waited out
    assert [r['path'].split('/')[1] for r in stub.requests] == [primary, 'ok']
    assert run.state()['feed']['serial'] == 12


def test_both_failing_keeps_cache_one_log_line(stub, tmp_path):
    run = Run(tmp_path)
    seeded = run.seed(feed=un.parse_feed(raw('safety.json'), {'serial': 0}), last_ok=NOW - 2 * DAY)
    assert run([stub.url('e500'), stub.url('stall')]) == 'failed'
    st = run.state()
    assert st['feed'] == seeded['feed'] and st['serial'] == seeded['serial']
    assert st['last_fail'] == NOW and st['last_ok'] == NOW - 2 * DAY
    assert len(run.logs) == 1 and run.logs[0].startswith('update check: failed (')
    # retry not within 6 h of the failure, then due again
    n = len(stub.requests)
    assert run([stub.url('ok')], now=NOW + 3600) == 'not-due' and len(stub.requests) == n
    assert run([stub.url('ok')], now=NOW + 6 * 3600 + 1) == 'ok'


def test_404_and_redirect_do_not_fall_back(stub, tmp_path):
    run = Run(tmp_path)
    assert run([stub.url('e404'), stub.url('ok')]) == 'failed'
    run2 = Run(tmp_path / 'b')
    assert run2([stub.url('redirect')]) == 'failed'        # 302 is not followed
    assert [r['path'].split('/')[1] for r in stub.requests] == ['e404', 'redirect']


def test_not_due_sends_nothing(stub, tmp_path):
    run = Run(tmp_path)
    run.seed(last_ok=NOW - 3600)
    assert run([stub.url('ok')]) == 'not-due'
    assert stub.requests == [] and run.sleeps == [] and run.logs == []


def test_same_serial_with_new_etag_is_unchanged(stub, tmp_path):
    run = Run(tmp_path)
    feed = un.parse_feed(raw('normal.json'), {'serial': 0})
    run.seed(feed=feed, serial=12, last_ok=NOW - 2 * DAY)
    assert run([stub.url('ok')]) == 'unchanged'
    assert run.state()['feed'] == feed and run.state()['last_ok'] == NOW


def test_rollback_serial_on_primary_is_invalid(stub, tmp_path):
    run = Run(tmp_path)
    run.seed(serial=40, last_ok=NOW - 2 * DAY)
    assert run([stub.url('ok')]) == 'failed'
    assert run.state()['serial'] == 40 and 'invalid feed' in run.logs[0]


def test_request_headers_allow_list(stub, tmp_path):
    run = Run(tmp_path)
    run([stub.url('ok')])
    run([stub.url('ok')], now=NOW + 2 * DAY)              # the 304 request with If-None-Match
    assert len(stub.requests) == 2
    for req in stub.requests:
        assert '?' not in req['path'] and '#' not in req['path']
        names = [k.lower() for k, _ in req['headers']]
        assert set(names) <= ALLOWED_HEADERS, names
        assert 'cookie' not in names
        assert [v for k, v in req['headers'] if k.lower() == 'user-agent'] == [un.USER_AGENT]
        values = ' '.join(v for _, v in req['headers']).lower()
        assert '1.3' not in values and 'python' not in values and 'bucket' not in values


def test_defaults_jitter_and_timeout():
    import inspect
    assert un.TIMEOUT_S == 5 and un.JITTER_MAX_S == 30
    assert inspect.signature(un.check_once).parameters['timeout'].default == 5
    assert un.USER_AGENT == 'ShramkoGogglesLink-update-check'


def test_default_jitter_is_random_0_to_30(tmp_path):
    slept, seen = [], []

    class Opener:
        def open(self, req, timeout):
            seen.append(timeout)
            raise OSError('offline')

    for _ in range(20):
        p = str(tmp_path / ('s%d.json' % len(slept)))
        un.check_once(['http://127.0.0.1:9/x'], p, lambda m: None, now=NOW, sleep=slept.append, opener=Opener())
    assert all(0 <= s <= 30 for s in slept) and len(set(slept)) > 1
    assert set(seen) == {5}


def test_check_once_never_raises(tmp_path):
    def bad_log(msg):
        raise RuntimeError('log broken')
    assert un.check_once(['http://127.0.0.1:9/x'], str(tmp_path), bad_log, now=NOW, sleep=lambda s: None,
                         timeout=0.2) == 'error'


# --- stage 3: the start hook -------------------------------------------------------------------------------

@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.delenv('SHRAMKO_NO_UPDATE_CHECK', raising=False)
    return tmp_path / 'ShramkoGogglesLink' / 'update-check.json'


def seed_cache(path, name='normal.json', **kw):
    st = state(**kw)
    st['feed'] = un.parse_feed(raw(name), st)
    assert st['feed']
    path.parent.mkdir(parents=True, exist_ok=True)
    un.save_state(st, str(path))


def test_at_start_returns_fast_while_the_feed_stalls(stub, home, monkeypatch):
    monkeypatch.setattr(un, 'FEED_URLS', (stub.url('stall'),))
    monkeypatch.setattr(un.random, 'uniform', lambda a, b: 0)
    said, logs = [], []
    t0 = time.perf_counter()
    un.at_start('1.3.0', ['x'], PAGE, said.append, logs.append)
    assert time.perf_counter() - t0 < 0.1
    import threading
    assert any(t.name == 'update-check' and t.daemon for t in threading.enumerate())


@pytest.mark.parametrize('how', ['flag', 'env'])
def test_switched_off_starts_no_thread_and_opens_no_socket(home, monkeypatch, how):
    import socket
    import threading

    def boom(*a, **k):
        raise AssertionError('socket opened')
    monkeypatch.setattr(socket, 'socket', boom)
    monkeypatch.setattr(socket, 'create_connection', boom)
    monkeypatch.setattr(threading.Thread, 'start', boom)
    argv = ['--no-update-check'] if how == 'flag' else []
    if how == 'env':
        monkeypatch.setenv('SHRAMKO_NO_UPDATE_CHECK', '1')
    seed_cache(home)
    said, logs = [], []
    un.at_start('1.3.0', argv, PAGE, said.append, logs.append)
    assert said == [] and logs == []


def test_shows_from_cache_without_the_network(home, monkeypatch):
    seed_cache(home)
    ran = []
    monkeypatch.setattr(un.threading.Thread, 'start', lambda self: ran.append(self))
    said = []
    un.at_start('1.3.0', [], PAGE, said.append, lambda m: None)
    assert any(PAGE in s for s in said) and len(ran) == 1
    said2 = []
    un.at_start('1.3.0', [], PAGE, said2.append, lambda m: None)
    assert said2 == []                       # once per day per version


def test_thread_never_says_anything(stub, home, monkeypatch):
    monkeypatch.setattr(un, 'FEED_URLS', (stub.url('ok'),))
    monkeypatch.setattr(un.random, 'uniform', lambda a, b: 0)
    said, logs = [], []
    un.at_start('1.3.0', [], PAGE, said.append, logs.append)
    import threading
    for t in threading.enumerate():
        if t.name == 'update-check':
            t.join(10)
    assert said == [] and len(logs) == 1 and logs[0].startswith('update check:')


def test_at_start_never_raises(home, monkeypatch):
    def bad(*a, **k):
        raise RuntimeError('x')
    monkeypatch.setattr(un, 'load_state', bad)
    monkeypatch.setattr(un.threading.Thread, 'start', lambda self: None)
    logs = []
    un.at_start('1.3.0', [], PAGE, bad, logs.append)
    un.at_start('1.3.0', [], PAGE, bad, bad)
    assert logs


def test_remember_device_feeds_the_model_filter(home):
    un.remember_device('DJI Goggles 3')
    assert un.load_state(str(home))['model'] == 'DJI Goggles 3'
    un.remember_device('')
    un.remember_device(None)
    assert un.load_state(str(home))['model'] == 'DJI Goggles 3'


def test_hiddenimports_lists_the_module():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert "'update_notice'" in spec


def test_two_writers_never_share_a_temp_file(home, monkeypatch):
    names = []
    real = un.os.replace

    def spy(src, dst):
        names.append(src)
        return real(src, dst)
    monkeypatch.setattr(un.os, 'replace', spy)
    un.save_state(state(), str(home))
    un.save_state(state(), str(home))
    assert len(names) == 2 and names[0] != names[1]
    assert un.load_state(str(home)) is not None


def test_state_read_cap_matches_the_documented_16_kb():
    assert un.MAX_STATE_BYTES == 16384
