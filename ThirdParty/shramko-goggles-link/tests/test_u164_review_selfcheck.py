"""Review 32, lane u164-fix: probes of F1a (proof.self_check) and F3 (bridge_listening).

F1a probe: the DeoVR hook is located but does NOT drive the view (the case self_check exists for), while the playing
360 video pans by itself at a constant rate (a drone yawing slowly). A headless band grab costs ~0.2 s (lane's own
measurement), so the picture never "settles" between two grabs. The second look's settled_grab then times out after
3 s per pose and `_check_row` judges the unsettled shift (~3 s of panning) against 5 deg +-15 %: at ~1.6 deg/s it
passes. The old self_check (fixed 0.2 s settle, ~0.45 s between grabs) measured ~0.7 deg and failed -> gyro fallback.
"""
import math
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the repo of this test file
for sub in ('eyepiece-pc', 'orchestrator'):
    p = os.path.join(ROOT, sub)
    if p not in sys.path:
        sys.path.insert(0, p)

from web360 import proof  # noqa: E402

W, HFOV = 1258, 90.0
F = proof.focal_px(W, HFOV)
C0 = 1200
random.seed(32)
TEX, _v = [], 0.0
for _ in range(C0 * 2 + W):
    _v = 0.9 * _v + random.gauss(0, 1)
    TEX.append(_v)

PAN_DEG_S = 1.6      # the video's own pan; the hook ignores every pose set


class PanningPage:
    def __init__(self):
        self.t0 = time.monotonic()

    def setter(self, y, p, r):
        pass                                  # located hook that does not move the view

    def drawn(self):
        return PAN_DEG_S * (time.monotonic() - self.t0)

    def evaluate(self, *a, **k):
        time.sleep(0.05)                      # 3 animation frames


class SlowGrab:
    """Headless screenshot of a band: ~0.2 s, the picture of the moment it completes."""

    def __init__(self, page):
        self.page = page

    def focal(self, hfov_deg):
        return proof.focal_px(W, hfov_deg)

    def grab(self, axes='xy'):
        time.sleep(0.2)
        c = C0 - int(round(F * math.tan(math.radians(self.page.drawn()))))
        return {ax: TEX[c:c + W] for ax in axes}


def test_a_hook_that_does_not_turn_the_view_never_passes_on_a_panning_video():
    page = PanningPage()
    m = proof.self_check(page, page.setter, SlowGrab(page), HFOV)
    assert not m['ok'], m


def test_f3_listen_row_edge_forms():
    import deploy_goggles3 as d
    head = '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\r\n'
    listen = ' 123: 0100007f:a5b4 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1 1\r\n'
    tw = '   4: 0100007F:A5B4 0100007F:9C40 06 00000000:00000000 03:00000ABC 00000000     0        0 0 3\r\n'
    peer = '   5: 0100007F:9C40 0100007F:A5B4 0A 00000000:00000000 00:00000000 00000000     0        0 9 1\r\n'
    assert d.bridge_listening(head + tw + listen)          # CRLF from adb, lower-case hex, wide sl
    assert not d.bridge_listening(head + tw)               # TIME_WAIT only
    assert not d.bridge_listening(head + peer)             # the port only as the remote end
    assert not d.bridge_listening('0100007F:A5B4 0A')      # no sl column: not a kernel row
    assert not d.bridge_listening(None)
