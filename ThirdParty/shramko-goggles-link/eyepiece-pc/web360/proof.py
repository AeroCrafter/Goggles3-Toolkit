"""Image-shift self-check for web360: how far did the picture move when we turned the view?

Pure Python on purpose: the frozen product ships no numpy, and the check runs on two small screenshot bands only.
A band across the middle of the player (for yaw) and one down the middle (for pitch) are captured through CDP
(`Page.captureScreenshot` with a clip), decoded (stdlib zlib PNG decoder), averaged to 1-D profiles and compared by
phase correlation in two stages: coarse over the whole band, then fine on a short window placed so that the window
in the new picture holds the content that was at the window in the old one. The fine stage makes the result the
shift at the centre of the view, where a turn by `a` degrees moves the picture by exactly `f * tan(a)` pixels
(f = focal length in pixels from the horizontal field of view), so perspective off-centre does not bias it.

Sign: + x = picture moved right, + y = picture moved down.
"""
import base64
import cmath
import math
import struct
import time
import zlib

# ---- PNG (8-bit gray, gray+alpha, RGB, RGBA; non-interlaced: what Chrome writes) ----

_BPP = {0: 1, 2: 3, 4: 2, 6: 4}


def png_decode(data):
    """(width, height, rows) with rows = list of bytearrays of 8-bit luma, one per image row."""
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG')
    i, idat, w = 8, [], None
    while i < len(data):
        n, kind = struct.unpack('>I4s', data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        i += 12 + n
        if kind == b'IHDR':
            w, h, depth, ctype, _, _, interlace = struct.unpack('>IIBBBBB', body)
            if depth != 8 or ctype not in _BPP or interlace:
                raise ValueError('unsupported PNG (depth %d, colour %d, interlace %d)' % (depth, ctype, interlace))
        elif kind == b'IDAT':
            idat.append(body)
        elif kind == b'IEND':
            break
    if w is None:
        raise ValueError('PNG without IHDR')
    raw = zlib.decompress(b''.join(idat))
    bpp = _BPP[ctype]
    stride = w * bpp
    prev = bytearray(stride)
    rows = []
    pos = 0
    for _ in range(h):
        ft = raw[pos]
        cur = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        if ft == 1:
            for x in range(bpp, stride):
                cur[x] = (cur[x] + cur[x - bpp]) & 255
        elif ft == 2:
            for x in range(stride):
                cur[x] = (cur[x] + prev[x]) & 255
        elif ft == 3:
            for x in range(stride):
                left = cur[x - bpp] if x >= bpp else 0
                cur[x] = (cur[x] + ((left + prev[x]) >> 1)) & 255
        elif ft == 4:
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                cur[x] = (cur[x] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        elif ft != 0:
            raise ValueError('bad PNG filter %d' % ft)
        prev = cur
        if bpp >= 3:
            rows.append(bytearray((299 * cur[k] + 587 * cur[k + 1] + 114 * cur[k + 2]) // 1000
                                  for k in range(0, stride, bpp)))
        else:
            rows.append(cur[::bpp])
    return w, h, rows


def profile(rows, axis):
    """Column means (axis 'x') or row means (axis 'y') of a decoded image."""
    if axis == 'y':
        return [sum(r) / len(r) for r in rows]
    w = len(rows[0])
    acc = [0] * w
    for r in rows:
        for x in range(w):
            acc[x] += r[x]
    return [v / len(rows) for v in acc]


# ---- phase correlation ----

def fft(x, inverse=False):
    """Iterative radix-2 FFT of a complex list whose length is a power of two (inverse is scaled by 1/n)."""
    n = len(x)
    a = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    sign = 1 if inverse else -1
    size = 2
    while size <= n:
        wn = cmath.exp(sign * 2j * math.pi / size)
        half = size // 2
        for start in range(0, n, size):
            w = 1 + 0j
            for k in range(start, start + half):
                t = w * a[k + half]
                a[k + half] = a[k] - t
                a[k] += t
                w *= wn
        size <<= 1
    if inverse:
        a = [v / n for v in a]
    return a


def phase_correlate(a, b, window=True, peaks=1):
    """Shift of b relative to a in samples (sub-sample, parabolic) by whitened cross-power, as (shift, peak);
    with peaks > 1 a list of the strongest separate peaks, best first."""
    n = len(a)
    if n != len(b) or n < 8:
        raise ValueError('profiles of different or too short length')
    size = 1 << (2 * n - 1).bit_length()          # zero padding: linear, not circular, correlation
    win = [0.5 - 0.5 * math.cos(2 * math.pi * (i + 0.5) / n) if window else 1.0 for i in range(n)]
    ma, mb = sum(a) / n, sum(b) / n
    fa = fft([(a[i] - ma) * win[i] for i in range(n)] + [0.0] * (size - n))
    fb = fft([(b[i] - mb) * win[i] for i in range(n)] + [0.0] * (size - n))
    prod = [v * u.conjugate() for u, v in zip(fa, fb)]
    floor = 1e-3 * max(abs(r) for r in prod) + 1e-12   # whiten, but do not blow up empty (leakage-only) bins
    r = [v.real for v in fft([x / (abs(x) + floor) for x in prod], inverse=True)]
    order = sorted((i for i in range(size) if r[i] >= r[i - 1] and r[i] >= r[(i + 1) % size]),
                   key=r.__getitem__, reverse=True)
    out = []
    for p in order:
        sp = p - size if p > size / 2 else p
        if abs(sp) >= n or any(abs(sp - q) < 4 for q, _ in out):
            continue
        left, mid, right = r[p - 1], r[p], r[(p + 1) % size]
        den = left - 2 * mid + right
        out.append((sp + (0.5 * (left - right) / den if den != 0 else 0.0), mid))
        if len(out) >= peaks:
            break
    return out if peaks > 1 else out[0]


def _refine(pa, pb, s, lo, hi, fine, rounds):
    """Fine stage around the coarse shift s: (shift, peak of the last fine correlation)."""
    n = len(pa)
    c, h = n // 2, fine // 2
    pk = 0.0
    for _ in range(rounds):
        k = int(round(s))
        if lo <= c - k - h and c - k + h <= hi:      # new window at the centre, old one where that content was
            wa, wb = pa[c - k - h:c - k + h], pb[c - h:c + h]
        elif lo <= c + k - h and c + k + h <= hi:    # old window at the centre, new one where it went
            wa, wb = pa[c - h:c + h], pb[c + k - h:c + k + h]
        else:
            return s, pk
        e, pk = phase_correlate(wa, wb)
        if abs(e) > h / 2:
            return s, 0.0
        s = k + e
    return s, pk


def shift_1d(pa, pb, crop=0.8, fine=64, rounds=2):
    """Shift of profile pb relative to pa at the centre of the view (see module doc). Coarse candidates come
    from windowed and unwindowed correlation of the central `crop`; the one whose fine window agrees best wins."""
    n = len(pa)
    lo = int(n * (1 - crop) / 2)
    hi = n - lo
    cands = phase_correlate(pa[lo:hi], pb[lo:hi], True, 3) + phase_correlate(pa[lo:hi], pb[lo:hi], False, 3)
    best = max((_refine(pa, pb, s, lo, hi, fine, rounds)[0] for s, _ in cands), key=lambda s: _ncc(pa, pb, s, lo, hi))
    return best


def _ncc(pa, pb, s, lo, hi):
    """Normalised correlation of the whole central part of pa with pb displaced by round(s): the global check
    that picks the right candidate (a short fine window alone can match a wrong place)."""
    k = int(round(s))
    a = pa[max(lo, lo - k):min(hi, hi - k)]
    b = pb[max(lo, lo - k) + k:min(hi, hi - k) + k]
    if len(a) < 16:
        return -1.0
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) or 1.0
    return num / den


def focal_px(width_px, hfov_deg):
    """Focal length in pixels of a perspective view `width_px` wide with this horizontal field of view."""
    return (width_px / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)


def px_to_deg(px, f):
    return math.degrees(math.atan(px / f))


def hfov_from_vfov(vfov_deg, width, height):
    return math.degrees(2 * math.atan(math.tan(math.radians(vfov_deg) / 2) * width / height))


# ---- capture through CDP ----

JS_CANVAS_RECT = ("(()=>{const v=[...document.querySelectorAll('canvas')].filter(c=>c.getBoundingClientRect().width>0)"
                  ".sort((a,b)=>b.width*b.height-a.width*a.height)[0];if(!v)return null;const r=v.getBoundingClientRect();"
                  "return {x:r.x,y:r.y,w:r.width,h:r.height,dpr:devicePixelRatio}})()")


def canvas_rect(cdp):
    """CSS rectangle of the largest visible canvas (the 360 player), or None."""
    return cdp.evaluate(JS_CANVAS_RECT)


def wait_frames(cdp, n=3, timeout=5.0):
    """Wait until the page has drawn `n` animation frames."""
    cdp.evaluate('new Promise(r=>{let k=%d;const f=()=>(--k>0)?requestAnimationFrame(f):r(1);requestAnimationFrame(f)})'
                 % max(1, n), await_promise=True, timeout=timeout)


class Grabber:
    """Two screenshot bands through the centre of `rect` (CSS px); `grab()` returns {'x': profile, 'y': profile}."""

    def __init__(self, cdp, rect, band=32):
        self.cdp, self.rect = cdp, rect
        self.dpr = rect.get('dpr', 1) or 1
        cx, cy = rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2
        self.clips = {'x': {'x': rect['x'], 'y': cy - band / 2, 'width': rect['w'], 'height': band, 'scale': 1},
                      'y': {'x': cx - band / 2, 'y': rect['y'], 'width': band, 'height': rect['h'], 'scale': 1}}

    def focal(self, hfov_deg):
        return focal_px(self.rect['w'] * self.dpr, hfov_deg)

    def grab(self, axes='xy'):
        out = {}
        for axis in axes:
            clip = self.clips[axis]
            png = base64.b64decode(self.cdp.send('Page.captureScreenshot', {'format': 'png', 'clip': clip})['data'])
            out[axis] = profile(png_decode(png)[2], axis)
        return out

    @staticmethod
    def shift(a, b):
        return shift_1d(a['x'], b['x']), shift_1d(a['y'], b['y'])


def hold(cdp, setter, pose, settle=0.15, frames=3):
    setter(*pose)
    time.sleep(settle)
    wait_frames(cdp, frames)


def measure_step(cdp, setter, grabber, hfov_deg, axis, deg, settle=0.15, base=(0.0, 0.0, 0.0)):
    """Turn the view by `deg` on 'yaw' or 'pitch' from `base`; returns the measured turn from the image shift."""
    f = grabber.focal(hfov_deg)
    hold(cdp, setter, base, settle)
    # only the band along the turn: a yaw step slides the content out of the narrow vertical band and vice versa
    band = 'x' if axis == 'yaw' else 'y'
    a = grabber.grab(band)
    y, p, r = base
    hold(cdp, setter, (y + deg, p, r) if axis == 'yaw' else (y, p + deg, r), settle)
    b = grabber.grab(band)
    px = shift_1d(a[band], b[band])
    meas = px_to_deg(px, f)
    # how much the band changed at all (0 = the very same picture: nothing was drawn differently)
    diff = sum(abs(u - v) for u, v in zip(a[band], b[band])) / max(1, len(a[band]))
    return {'axis': axis, 'cmd': deg, 'px': round(px, 3), 'meas_deg': round(meas, 4), 'err_deg': round(meas - deg, 4),
            'band_diff': round(diff, 3), 'band_px': len(a[band])}


def negative_control(cdp, grabber, sec=0.5):
    """Driver off: nothing is sent; the picture must not move."""
    wait_frames(cdp, 3)
    a = grabber.grab()
    time.sleep(sec)
    wait_frames(cdp, 3)
    b = grabber.grab()
    dx, dy = Grabber.shift(a, b)
    return {'dx': round(dx, 4), 'dy': round(dy, 4)}


# u164-fix F1a-product (lead 32, 06.12): the self-check waits on the page, not on a clock. CI 06.12 (hosted Windows,
# software GPU) found the DeoVR hook and then measured the 5 degree test pose outside 15 % after the old fixed 0.2 s.
SETTLE_MAX_S = 3.0      # upper bound of that wait; a page that draws at once is done at its second grab


def settled_grab(cdp, grabber, band, f, since=None, agree_deg=0.15, timeout=SETTLE_MAX_S, frames=3):
    """Grab `band` until two grabs in a row (`frames` animation frames apart) agree within `agree_deg` (the page
    stopped moving) and, with `since`, the picture is away from `since` by more than `agree_deg` (the new pose was
    drawn). Returns (profile, info); info['px'] is the shift from `since`. At `timeout` the last grab, settled False."""
    t0 = time.monotonic()
    wait_frames(cdp, frames)
    prev = grabber.grab(band)[band]
    n, px = 1, None
    while True:
        wait_frames(cdp, frames)
        cur = grabber.grab(band)[band]
        n += 1
        ok = abs(px_to_deg(shift_1d(prev, cur), f)) <= agree_deg
        if since is not None and (ok or time.monotonic() - t0 >= timeout):
            px = shift_1d(since, cur)
            ok = ok and abs(px_to_deg(px, f)) > agree_deg
        if ok or time.monotonic() - t0 >= timeout:
            return cur, {'grabs': n, 'ms': round((time.monotonic() - t0) * 1000), 'settled': ok, 'px': px}
        prev = cur


def _check_row(a, b, f, deg, tol, px=None):
    px = shift_1d(a, b) if px is None else px
    meas = px_to_deg(px, f)
    diff = sum(abs(u - v) for u, v in zip(a, b)) / max(1, len(a))
    return {'axis': 'yaw', 'cmd': deg, 'px': round(px, 3), 'meas_deg': round(meas, 4), 'err_deg': round(meas - deg, 4),
            'band_diff': round(diff, 3), 'band_px': len(a), 'ok': abs(meas - deg) <= tol * deg}


def self_check(cdp, setter, grabber, hfov_deg, deg=5.0, tol=0.15, timeout=SETTLE_MAX_S):
    """A `deg` yaw test pose must move the picture right by f*tan(deg) within `tol` (relative). Restores pose 0.
    First look: each pose grabbed once, 3 frames after it was set (the old way less its fixed 0.2 s: a headless
    grab alone takes ~0.2 s). When that misses, both poses again, each grabbed once the page holds it
    (`settled_grab`, at most `timeout` s each), and that second look decides."""
    f = grabber.focal(hfov_deg)
    try:
        setter(0.0, 0.0, 0.0)
        wait_frames(cdp, 3)
        a = grabber.grab('x')['x']
        setter(deg, 0.0, 0.0)
        wait_frames(cdp, 3)
        m = _check_row(a, grabber.grab('x')['x'], f, deg, tol)
        m['wait'] = {'looks': 1}
        if not m['ok']:
            first = m['meas_deg']
            agree = tol * deg / 5
            setter(0.0, 0.0, 0.0)
            a, wa = settled_grab(cdp, grabber, 'x', f, agree_deg=agree, timeout=timeout)
            setter(deg, 0.0, 0.0)
            b, wb = settled_grab(cdp, grabber, 'x', f, since=a, agree_deg=agree, timeout=timeout)
            m = _check_row(a, b, f, deg, tol, px=wb['px'])
            m['wait'] = {'looks': 2, 'first_meas_deg': first, 'base': wa, 'pose': wb}
            m['ok'] = m['ok'] and wa['settled'] and wb['settled']   # review 32: an unsettled look never passes
    finally:
        setter(0.0, 0.0, 0.0)
    return m
