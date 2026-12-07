"""Train GUI lane A stage 3a, K2 (live report review-24/gui-a-live-report.md): the fallback page was dead because the
API shim was injected before the word `<script>` inside shell.html's comment. The served page must carry the shim as a
real script outside any comment that defines `window.pywebview`, and the 60 s no-poll close must arm from the page
load even when the page never polled (a tab closed before its first poll left the process running)."""
import html.parser
import re
import time

import gui.jsapi as js
from gui import host
from test_gui_host import Home, req


class Page(html.parser.HTMLParser):
    """Scripts (text of each real <script>) and comments of a served page, as a browser's parser sees them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts, self.comments, self._in = [], [], False

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            self._in = True
            self.scripts.append('')

    def handle_endtag(self, tag):
        if tag == 'script':
            self._in = False

    def handle_data(self, data):
        if self._in:
            self.scripts[-1] += data

    def handle_comment(self, data):
        self.comments.append(data)


def _server(**kw):
    gone = []
    d = js.Desktop(Home(), js.GogglesApi(), js.ReportApi(), js.Session(), version='9.9.9')
    s = host.UiServer(api=d, on_gone=gone.append, **kw).start()
    s.gone_calls = gone
    return s


def _wait(cond, s):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.02)
    return cond()


def test_served_shell_defines_window_pywebview_in_a_real_script_outside_comments():
    s = _server()
    try:
        code, body = req(s, 'GET', s.base)
    finally:
        s.close()
    assert code == 200
    p = Page()
    p.feed(body.decode('utf-8'))
    defining = [i for i, t in enumerate(p.scripts) if re.search(r'window\.pywebview\s*=\s*\{\s*api\s*:', t)]
    assert defining and not any('window.pywebview=' in c for c in p.comments)
    shell_own = [i for i, t in enumerate(p.scripts) if 'pywebviewready' in t and i not in defining]
    assert defining[0] < min(shell_own or [len(p.scripts)])       # the shim runs before the shell's own script
    assert s.base in p.scripts[defining[0]]                       # it calls this run's token path


def test_no_poll_close_arms_from_the_page_load_without_any_poll():
    s = _server(heartbeat_s=0.3)
    try:
        assert req(s, 'GET', s.base)[0] == 200                    # the page loaded, then never polled
        assert _wait(lambda: s.gone_calls, 5)
        assert s.gone_calls[0].startswith('no event poll')
    finally:
        s.close()


def test_a_polling_page_stays_and_nothing_ends_before_the_page_loads(monkeypatch):
    monkeypatch.setattr(host, 'POLL_S', 0.05)
    s = _server(heartbeat_s=0.6)
    try:
        time.sleep(1.0)
        assert s.gone_calls == []                                 # no page yet: the heartbeat is not armed
        assert req(s, 'GET', s.base)[0] == 200
        for _ in range(6):
            assert req(s, 'GET', s.base + 'events?after=0')[0] == 200
            time.sleep(0.2)
        assert s.gone_calls == []
    finally:
        s.close()
