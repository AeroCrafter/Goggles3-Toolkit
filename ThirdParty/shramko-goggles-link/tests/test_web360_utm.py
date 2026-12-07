"""Owner's requirement (lead 22): every deovr.com address the 360 session opens carries
`utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=web360` unless it already has a `utm_*` parameter.

One pure function, `session.deovr_utm`, called in one place (`session.start_url`). Every test goes through
`start_url`, the address the session really opens, and pairs what must change with what must not, so each fails on
the code before the marks (6e6e850). No browser, no network."""
import importlib.util
import os
import re
import urllib.parse

from web360 import session, sites

UTM = 'utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=web360'


def test_default_start_page_is_marked():
    assert session.start_url('deovr') == 'https://deovr.com/?' + UTM
    assert session.start_url(None) == 'https://deovr.com/?' + UTM
    assert session.start_url('youtube') == 'https://www.youtube.com/'


def test_user_address_keeps_path_query_and_fragment():
    assert session.start_url('https://deovr.com/00ypyv') == 'https://deovr.com/00ypyv?' + UTM
    assert session.start_url('deovr.com/00ypyv') == 'https://deovr.com/00ypyv?' + UTM
    assert session.start_url('https://deovr.com/v/1?t=30&q=a%20b#frag') == \
        'https://deovr.com/v/1?t=30&q=a%20b&' + UTM + '#frag'
    assert session.start_url('https://deovr.com/v/1#x?y') == 'https://deovr.com/v/1?' + UTM + '#x?y'
    assert session.start_url('https://deovr.com/v/1?') == 'https://deovr.com/v/1?' + UTM


def test_subdomain_is_marked_lookalikes_are_not():
    assert session.start_url('https://www.deovr.com/abc') == 'https://www.deovr.com/abc?' + UTM
    assert session.start_url('HTTPS://WWW.DeoVR.com/abc') == 'HTTPS://WWW.DeoVR.com/abc?' + UTM
    for u in ('https://deovr.com.evil.example/abc', 'https://notdeovr.com/abc', 'https://evil.example/?h=deovr.com',
              'https://deovr.com@evil.example/abc', 'https://evil.example/deovr.com', 'https://deovr.co/abc',
              'https://evil.example\\@deovr.com/abc', 'file:///C:/deovr.com/page.html'):
        assert session.start_url(u) == u, u


def test_already_marked_address_is_left_byte_for_byte():
    assert session.start_url('https://deovr.com/x') != 'https://deovr.com/x'
    for u in ('https://deovr.com/x?utm_source=fb', 'https://deovr.com/x?a=1&UTM_Campaign=z#k',
              'https://www.deovr.com/x?utm_medium=&b=2', 'https://deovr.com/x?a=1&utm_term'):
        assert session.start_url(u) == u, u


def test_other_hosts_never_touched():
    assert session.start_url('https://deovr.com/') == 'https://deovr.com/?' + UTM
    for u in ('https://www.youtube.com/watch?v=tR8ZtyhSDYw', 'https://youtu.be/abc?t=1#x', 'http://127.0.0.1:8000/p',
              'about:blank', 'https://example.com/deovr?x=1'):
        assert session.start_url(u) == u, u


def test_marked_address_still_recognised_as_deovr():
    """The page adapter's host test (sites.DETECT) on the marked address's host, and the session's page compare."""
    marked = session.start_url('https://deovr.com/00ypyv')
    assert 'utm_campaign=web360' in urllib.parse.urlsplit(marked).query
    host_re = re.search(r"/\(\^\|\\\.\)deovr\\\.com\$/", sites.DETECT)
    assert host_re, 'DETECT host test changed'
    for u in (marked, session.start_url('https://www.deovr.com/x')):
        assert re.search(r'(^|\.)deovr\.com$', urllib.parse.urlsplit(u).hostname)
    assert session._same_page(marked + '#player', marked)


def test_selftest_opens_the_marked_deovr_address(monkeypatch):
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'web360_selftest.py')
    spec = importlib.util.spec_from_file_location('web360_selftest_utm', path)
    st = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(st)
    seen = []
    monkeypatch.setattr(st, 'run', lambda targets, out, **kw: (seen.extend(targets), (0, {}))[1])
    assert st.main(['--site', 'deovr', '--site', 'youtube', '--out', os.devnull]) == 0
    got = dict(seen)
    assert got['deovr'] == st.SITES['deovr'] + '?' + UTM
    assert got['youtube'] == st.SITES['youtube']
