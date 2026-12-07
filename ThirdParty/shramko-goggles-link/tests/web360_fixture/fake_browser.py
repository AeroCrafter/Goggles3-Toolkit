"""Fake Chrome for the web360 browser tests (started through a .cmd wrapper; Windows).

Takes Chrome's arguments. Like Chrome, a second start on a profile that a running instance holds hands over and
exits with code 0 (here: the instance keeps `fake-lockfile` open, which Windows will not let anyone delete).
FAKE_BROWSER_MODE: `slow` never opens its debugging port; `normal` writes DevToolsActivePort and answers
/json/version on 127.0.0.1. Ends by itself after 120 s at the latest.
"""
import http.server
import json
import os
import sys
import threading
import time


def main():
    prof = None
    for a in sys.argv[1:]:
        if a.startswith('--user-data-dir='):
            prof = a.split('=', 1)[1]
    if not prof:
        return 2
    os.makedirs(prof, exist_ok=True)
    lock = os.path.join(prof, 'fake-lockfile')
    if os.path.exists(lock):
        try:
            os.remove(lock)
        except PermissionError:
            return 0                     # another instance holds the profile: hand over, exit 0
    held = open(lock, 'w', encoding='ascii')
    held.write(str(os.getpid()))
    held.flush()
    end = time.monotonic() + 120
    if os.environ.get('FAKE_BROWSER_MODE') == 'normal':
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({'Browser': 'fake'}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with open(os.path.join(prof, 'DevToolsActivePort'), 'w', encoding='ascii') as f:
            f.write('%d\n/devtools/browser/fake\n' % srv.server_address[1])
    while time.monotonic() < end:
        time.sleep(0.2)
    held.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
