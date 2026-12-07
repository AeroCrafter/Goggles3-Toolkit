"""Lane fix-stop-at-selinux, G8 A3 FA3-2 / FA3-3 (lead 26), browser fallback only; no window, no browser, no goggles.
FA3-3: a closed tab's aborted long poll wrote a ConnectionAbortedError traceback into the run log.
FA3-2: the windowed build's stdout is block-buffered, so the fallback's URL line appeared only at the exit."""
import io
import sys
import threading

from gui import host


def _report(server, exc):
    err = io.StringIO()
    old = sys.stderr
    sys.stderr = err
    try:
        try:
            raise exc
        except Exception:  # noqa: BLE001 - socketserver calls handle_error inside the handler's except
            server.httpd.handle_error(None, ('127.0.0.1', 1))
    finally:
        sys.stderr = old
    return err.getvalue()


def test_a_closed_tab_leaves_no_traceback_but_other_errors_still_report():
    server = host.UiServer(api=None)
    try:
        for exc in (ConnectionAbortedError(10053, 'aborted'), ConnectionResetError(10054, 'reset'),
                    BrokenPipeError(32, 'pipe')):
            assert _report(server, exc) == '', type(exc).__name__
        assert 'ValueError' in _report(server, ValueError('a real fault'))
    finally:
        server.close()


class RecOut:
    def __init__(self):
        self.ops = []

    def write(self, s):
        self.ops.append(('write', s))
        return len(s)

    def flush(self):
        self.ops.append(('flush',))


def test_the_fallback_url_line_is_flushed_at_once(monkeypatch):
    out = RecOut()
    monkeypatch.setattr(sys, 'stdout', out)
    monkeypatch.setattr(host.webbrowser, 'open', lambda url: True)
    server = host.UiServer(api=None)
    program = host.Program(session=None, desktop=None, bus=host.Bus())
    program.done = threading.Event()
    program.done.set()
    try:
        host.run_browser(program, server)
    finally:
        server.close()
    url_at = next(i for i, op in enumerate(out.ops) if op[0] == 'write' and server.url in op[1])
    assert ('flush',) in out.ops[url_at:], out.ops


def test_an_opener_that_never_returns_does_not_hold_the_exit(monkeypatch):
    """FA3-2: BROWSER=cmd.exe (G8 A3's stand-in) makes webbrowser.open wait for that process; the copy then stayed
    alive at 'ready' although the no-page exit had come: the main thread never got back to its done loop."""
    opener = threading.Event()
    monkeypatch.setattr(sys, 'stdout', RecOut())
    monkeypatch.setattr(host.webbrowser, 'open', lambda url: opener.wait(30))
    server = host.UiServer(api=None)
    program = host.Program(session=None, desktop=None, bus=host.Bus())
    program.done = threading.Event()
    th = threading.Thread(target=host.run_browser, args=(program, server), daemon=True)
    try:
        th.start()
        program.done.set()                  # the exit (the no-page close, a tab close, a signal) has finished
        th.join(3)
        assert not th.is_alive(), 'run_browser still waits for the browser opener'
    finally:
        opener.set()
        server.close()
