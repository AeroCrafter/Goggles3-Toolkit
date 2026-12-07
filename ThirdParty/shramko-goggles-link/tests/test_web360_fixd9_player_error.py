"""Fix D9 (live 21c): YouTube's player showed "Something went wrong. Refresh or try again later." at about 141 s and the
session printed nothing (status lines stopped, the stream went on with a still page).

Now the session says it once, calmly, with what to do: the player reports an error (YouTube: its `.ytp-error`
overlay or a failed `<video>` in #movie_player; DeoVR: a failed player video) -> `PLAYER_ERROR_LINE`; the page has
not answered the adapter for `STALL_S` while the browser runs -> `PLAYER_STALL_LINE`. Once per episode, never per
tick; a healthy player never prints either; the session keeps running, and a reload BY THE USER (here: the test's
own connection, never the program) re-attaches by itself. The program never clicks or reloads anything on a site.

Local test page in a headless browser with a temporary profile (the session test's `stand`), no window."""
import os
import time

import test_web360_session as s3
from test_web360_session import FakeHead, _wait, needs_browser

stand = s3.stand            # the session test's local-page fixture (module scope: one server per file)
from web360 import cdp_ws, session

YT_ERROR = ("(()=>{const d=document.createElement('div');d.className='ytp-error';d.textContent='Something went wrong. "
            "Refresh or try again later.';document.getElementById('movie_player').appendChild(d);return 1})()")
DEO_ERROR = ("(()=>{const v=[...(window.__gglVids||[])][0]||document.querySelector('video');v.srcObject=null;"
             "v.src='/no-such-video-'+Date.now()+'.mp4';return 1})()")
HANG_S = 16
# the texts by a phrase, not by the constant: the old code has neither constant nor line
ERR = getattr(session, 'PLAYER_ERROR_LINE', 'player stopped with an error (missing)')
STALL = getattr(session, 'PLAYER_STALL_LINE', 'page has not answered (missing)')


def _count(lines, text):
    return sum(1 for x in lines if x == text)


def _start(tmp, url, name, lines, head):
    s = session.Web360Session(url, head.stats, say=lines.append, headless=True,
                              profile_dir=os.path.join(tmp, name), window_size=(960, 720), status_every=1.0)
    assert s.start()
    assert _wait(lambda: s.state == 'track', 30), lines
    return s


@needs_browser
def test_youtube_error_said_once_and_reload_reattaches(stand):
    tmp, url = stand
    lines = []
    with FakeHead() as head:
        s = _start(tmp, url + '?mode=yt', 'p-d9yt', lines, head)
        c = cdp_ws.connect_page(s.browser.port)
        try:
            time.sleep(3.0)                     # healthy: several status ticks, no error line
            assert ERR not in lines and STALL not in lines, lines
            c.evaluate(YT_ERROR)
            assert _wait(lambda: ERR in lines, 10), lines[-8:]
            time.sleep(4.0)                     # 8 polls later: still one line
            assert _count(lines, ERR) == 1, lines
            assert s.alive and s.state == 'search', (s.alive, s.state)
            on = sum(1 for x in lines if 'head tracking on' in x)
            c.send('Page.reload', timeout=10.0)  # the user presses F5 (the test, not the program)
            assert _wait(lambda: s.state == 'track' and sum(1 for x in lines if 'head tracking on' in x) > on, 30), \
                lines[-8:]
            assert _count(lines, ERR) == 1, lines
            assert STALL not in lines, lines
        finally:
            c.close()
            s.stop()


@needs_browser
def test_deovr_failed_video_said_once(stand):
    tmp, url = stand
    lines = []
    with FakeHead() as head:
        s = _start(tmp, url + '?mode=deovr', 'p-d9deo', lines, head)
        c = cdp_ws.connect_page(s.browser.port)
        try:
            time.sleep(2.0)
            assert ERR not in lines, lines
            c.evaluate(DEO_ERROR)
            assert _wait(lambda: ERR in lines, 10), lines[-8:]
            time.sleep(4.0)
            assert _count(lines, ERR) == 1, lines
            assert s.alive, lines[-5:]
        finally:
            c.close()
            s.stop()


@needs_browser
def test_page_that_stops_answering_said_once(stand):
    tmp, url = stand
    lines = []
    with FakeHead() as head:
        s = _start(tmp, url + '?mode=yt', 'p-d9hang', lines, head)
        c = cdp_ws.connect_page(s.browser.port)
        try:
            time.sleep(2.0)
            assert STALL not in lines, lines
            # the page's main thread stops for HANG_S (a stuck player); the browser process stays alive
            c.send_nowait('Runtime.evaluate', {'expression': 'setTimeout(()=>{const t=Date.now();while(Date.now()-t<%d)'
                                                             '{}},10),1' % (HANG_S * 1000)})
            t0 = time.monotonic()
            assert _wait(lambda: STALL in lines, HANG_S), lines[-8:]
            print('\nstall line after %.1f s' % (time.monotonic() - t0))
            assert s.browser.proc.poll() is None
            # the page answers again after the hang: tracking goes on, still exactly one line
            assert _wait(lambda: time.monotonic() - t0 > HANG_S + 4 and s.state == 'track', HANG_S + 20), lines[-8:]
            assert _count(lines, STALL) == 1, lines
            assert s.alive and ERR not in lines, lines
        finally:
            c.close()
            s.stop()
