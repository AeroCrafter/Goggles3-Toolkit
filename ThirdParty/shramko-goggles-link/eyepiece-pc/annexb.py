"""Split an H.264 Annex-B elementary stream into access units.

The encoder is asked to emit an access unit delimiter (AUD, NAL type 9) before
every picture (`-aud 1`). Each yielded access unit starts with its AUD and
keeps every following NAL (SPS/PPS on keyframes, then the slice) - a complete,
standard Annex-B access unit the goggles' hardware decoder accepts.

Approach adapted from Ammaar-Alam/goggles-bridge goggles_bridge/annexb.py
(GPL-3.0); here the AUD is kept, not stripped.
"""
import re
import threading
import time

_AUD = re.compile(rb'\x00\x00\x00\x01\x09|\x00\x00\x01\x09')
_START = re.compile(rb'\x00\x00\x00\x01|\x00\x00\x01')


def nal_types(au):
    """Return the list of NAL unit types in an access unit."""
    types = []
    for m in _START.finditer(au):
        i = m.end()
        if i < len(au):
            types.append(au[i] & 0x1F)
    return types


def strip_filler(au):
    """Remove filler NAL units (type 12) with their start codes; other bytes stay identical.

    NVENC CBR pads pictures with filler NALs (80 % of sent bytes in the recon); the decoder
    does not need them. Returns (stripped_au, bytes_removed).
    """
    starts = [(m.start(), m.end()) for m in _START.finditer(au)]
    if not starts:
        return au, 0
    out = bytearray()
    removed = 0
    for k, (a, e) in enumerate(starts):
        b = starts[k + 1][0] if k + 1 < len(starts) else len(au)
        if e < len(au) and (au[e] & 0x1F) == 12:
            removed += b - a
        else:
            out += au[a:b]
    if not removed:
        return au, 0
    return bytes(out), removed


class PtsClock:
    """Microsecond pts that is strictly increasing (perf_counter, not the 15.6 ms monotonic tick)."""

    def __init__(self):
        self.last = -1

    def next(self):
        t = time.perf_counter_ns() // 1000
        if t <= self.last:
            t = self.last + 1
        self.last = t
        return t

    def at(self, t_us):
        """pts for a given time in microseconds (a capture time in 1 ms FLV steps): kept unique and
        strictly increasing, so two pictures stamped in the same millisecond never share a pts."""
        t = int(t_us)
        if t <= self.last:
            t = self.last + 1
        self.last = t
        return t


def is_idr(au):
    """True if the access unit holds an IDR picture (NAL type 5)."""
    return 5 in nal_types(au)


SIZE_TAG = 'SGLAU'
SIZE_FORMAT = SIZE_TAG + ' {n} {size}'      # ffmpeg -stats_enc_post_fmt: packet index and size, one line each
_SIZE_LINE = re.compile(rb'^SGLAU (\d+) (\d+)\s*$')
SIZE_CALIBRATE = 30     # pictures cut at the next AUD whose announced size must match before sizes cut alone


def size_line(raw):
    """(n, size) from one stderr line written by -stats_enc_post with SIZE_FORMAT, else None."""
    m = _SIZE_LINE.match(raw.strip() if isinstance(raw, bytes) else raw.strip().encode('ascii', 'replace'))
    return (int(m.group(1)), int(m.group(2))) if m else None


class SizeLines:
    """Packet sizes from ffmpeg's stderr to the splitter; lines that come before `attach` wait here."""

    def __init__(self):
        self.lock = threading.Lock()
        self.waiting = []
        self.fn = None

    def line(self, raw):
        """True if the line was a size line (taken here, not an error line)."""
        item = size_line(raw)
        if item is None:
            return False
        with self.lock:
            if self.fn is None:
                self.waiting.append(item)
            else:
                self.fn(*item)
        return True

    def attach(self, fn):
        with self.lock:
            for item in self.waiting:
                fn(*item)
            self.waiting = []
            self.fn = fn


def _prefix_of_aud(tail):
    """True if `tail` (shorter than an AUD start) can still become b'\\0\\0\\0\\1\\x09' or b'\\0\\0\\1\\x09'."""
    return any(p.startswith(bytes(tail)) for p in (b'\x00\x00\x00\x01\x09', b'\x00\x00\x01\x09'))


def vcl_count(au):
    """Number of slice NAL units (types 1..5) in an access unit."""
    return sum(1 for t in nal_types(au) if 1 <= t <= 5)


class AccessUnitSplitter:
    """Feed raw encoder bytes, get back whole access units.

    Default: an access unit is cut when the next AUD arrives, so each picture waits for the next one.

    sized=True (lane L2b): ffmpeg also prints each encoded packet's size (``-stats_enc_post`` with
    SIZE_FORMAT, see ``announce``). A picture then leaves the moment its last byte is here. Proof of
    completeness: the size is the encoder's own packet length, and the raw h264 muxer writes exactly
    the packet's bytes. Guards: the first SIZE_CALIBRATE pictures are cut at the next AUD as before and
    each one's length must equal its announced size, and all of them must hold the same number of
    slices; every size cut must start with an AUD, hold no other AUD, hold that number of slices and
    be followed by a whole AUD or by nothing yet (1..4 bytes of a start code wait for the 5th: they may
    be a NAL inside the picture); indices must come 0, 1, 2 ... Any miss switches this splitter back
    to the AUD cut for good (``note`` says why once) and counts in ``trips``: the reader then makes the
    queue wait for a keyframe. A picture whose size has not arrived yet still leaves at the next AUD,
    so a late size line never holds a picture longer than before. ``flush`` never hands on a picture
    shorter than its announced size.
    """

    def __init__(self, max_au_bytes=4 * 1024 * 1024, sized=False, calibrate=SIZE_CALIBRATE, note=None):
        self.max = max_au_bytes
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.mode = ('sized' if calibrate <= 0 else 'calibrate') if sized else 'aud'
        self.calibrate = calibrate
        self.matched = 0            # AUD-cut pictures whose size matched
        self.out_n = 0              # pictures handed on (index of the picture at the head of buf)
        self.next_size = 0          # index the next size line must carry
        self.known = {}             # index -> announced size, picture not handed on yet
        self.cuts = {}              # index -> (length, slices) of an AUD-cut picture whose size has not come yet
        self.early = 0              # pictures handed on by their size
        self.slice_counts = set()   # slices per picture seen in the calibration
        self.slices = None          # slices every size cut must hold (set when the calibration ends)
        self.scan = 0               # the head picture was searched for an inner AUD up to here
        self.short = False          # the head picture's size is known and its bytes are not all here
        self.trips = 0              # checks that tripped (0 or 1: the first one ends the sized cut)
        self.flush_dropped = 0      # pictures shorter than their size at the end of the stream
        self.note = note
        self.why = ''

    def _off(self, why):
        if self.mode != 'aud':
            self.mode = 'aud'
            self.known.clear()
            self.cuts.clear()
            self.why = why
            self.trips += 1
            if self.note is not None:
                self.note('Picture hand-over: back to the next-AUD cut (%s).' % why)

    def _check(self, n, length, slices):
        """An AUD-cut picture n of `length` bytes and `slices` slices against its announced size."""
        if self.mode == 'aud':
            return
        if n not in self.known:
            self.cuts[n] = (length, slices)
            return
        size = self.known.pop(n)
        if size != length:
            self._off('picture %d: %d bytes, encoder said %d' % (n, length, size))
            return
        self.matched += 1
        if self.mode == 'calibrate':
            self.slice_counts.add(slices)
            if self.matched >= self.calibrate:
                if len(self.slice_counts) != 1:
                    self._off('slices per picture vary: %s' % sorted(self.slice_counts))
                    return
                self.slices = slices
                self.mode = 'sized'

    def announce(self, n, size):
        """Packet n of the encoder had `size` bytes. Returns the pictures this completes."""
        with self.lock:
            if self.mode == 'aud':
                return []
            if n != self.next_size or size <= 0:
                self._off('size line %d where %d was due' % (n, self.next_size))
                return []
            self.next_size += 1
            if n in self.cuts:
                length, slices = self.cuts.pop(n)
                self.known[n] = size
                self._check(n, length, slices)
                return []
            if n < self.out_n:          # cut before its size came and already checked: cannot happen
                self._off('size line %d after its picture' % n)
                return []
            self.known[n] = size
            return self._split()

    def _sized_cut(self):
        """The head picture by its announced size, or None (not all here, unknown, or refused)."""
        size = self.known.get(self.out_n)
        if size is None or self.mode != 'sized':
            return None
        head = _AUD.match(self.buf)
        if head is None and len(self.buf) < 5 and _prefix_of_aud(self.buf):
            return None                 # its first bytes are not all here yet
        if head is None:
            self._off('picture %d does not start with an AUD' % self.out_n)
            return None
        if size > self.max:
            raise ValueError('access unit exceeds %d bytes' % self.max)
        # the inner-AUD search goes on where the last one stopped (4 bytes back: a start code split
        # over two reads), so a picture that comes in many reads is scanned once
        end = min(len(self.buf), size + 4)
        inner = _AUD.search(self.buf, max(head.end(), self.scan - 4), end)
        if inner is not None and inner.start() < size:
            self._off('picture %d: an AUD inside its %d bytes' % (self.out_n, size))
            return None
        self.scan = end
        if len(self.buf) < size:
            self.short = True           # no AUD before the end of the buffer: the AUD cut has nothing to do
            return None
        rest = self.buf[size:size + 5]
        tail = bytes(self.buf[max(0, size - 3):size])
        if len(rest) < 5 and (tail.endswith(b'\x00') or tail.endswith(b'\x00\x00\x01')):
            return None     # a NAL never ends in 00 or 00 00 01: maybe the next start code; wait for its bytes
        if len(rest) >= 5 and not _AUD.match(rest):
            self._off('picture %d: no AUD after its %d bytes' % (self.out_n, size))
            return None
        if 0 < len(rest) < 5 and not _AUD.match(rest):
            if not _prefix_of_aud(rest):
                self._off('picture %d: no AUD after its %d bytes' % (self.out_n, size))
            # else 1..4 bytes of a start code: it may be a NAL inside this picture (a too small size);
            # wait for the byte that says AUD or not
            return None
        au = bytes(self.buf[:size])
        slices = vcl_count(au)
        if self.slices is not None and slices != self.slices:     # None: calibrate=0 (tests only)
            # a too small size ending where a slice starts, the read ending there too: bytes alone
            # look right, the slice count does not
            self._off('picture %d: %d slices in its %d bytes, the encoder writes %s' % (
                self.out_n, slices, size, self.slices))
            return None
        del self.buf[:size]
        del self.known[self.out_n]
        self.out_n += 1
        self.early += 1
        self.scan = 0
        return au

    def feed(self, data):
        with self.lock:
            self.buf.extend(data)
            return self._split()

    def _split(self):
        units = []
        while True:
            before = len(units)
            self.short = False
            while self.mode == 'sized' and (self.out_n or _AUD.match(self.buf)):
                au = self._sized_cut()
                if au is None:
                    break
                units.append(au)
            if self.short and self.mode == 'sized':
                return units            # the head picture is still coming and holds no AUD: nothing to cut
            units += self._aud_split()
            # the AUD cut may have ended the calibration: then the picture now at the head goes by size
            if self.mode != 'sized' or len(units) == before:
                return units

    def _aud_split(self):
        starts = [m.start() for m in _AUD.finditer(self.buf)]
        units = []
        if not starts:
            if len(self.buf) > self.max:
                raise ValueError('no AUD found; is -aud 1 set?')
            return units
        # bytes before the first AUD cannot start an AU; drop them
        if starts[0] > 0:
            if self.mode != 'aud' and self.out_n > 0:
                self._off('%d bytes between pictures' % starts[0])
            del self.buf[:starts[0]]
            self.scan = 0
            starts = [s - starts[0] for s in starts]
        for a, b in zip(starts, starts[1:]):
            au = bytes(self.buf[a:b])
            if len(au) > self.max:
                raise ValueError('access unit exceeds %d bytes' % self.max)
            units.append(au)
            self._check(self.out_n, len(au), vcl_count(au) if self.mode == 'calibrate' else 0)
            self.out_n += 1
        # keep the last (possibly incomplete) AU in the buffer
        if len(starts) > 1:
            del self.buf[:starts[-1]]
            self.scan = 0
        return units

    def flush(self):
        """End of stream: the last picture. With its size known it goes only if all of it is here
        (a killed or restarted ffmpeg leaves half a picture); without its size, as the old cut did, and
        its length is kept so a size line that comes later is checked, not taken for a fallback."""
        with self.lock:
            au = bytes(self.buf) if self.buf and _AUD.match(self.buf) else None
            self.buf.clear()
            self.scan = 0
            if au is None:
                return []
            if self.mode != 'aud':
                size = self.known.pop(self.out_n, None)
                if size is not None and len(au) != size:
                    self.flush_dropped += 1
                    self.out_n += 1
                    return []
                if size is None:
                    self.cuts[self.out_n] = (len(au), vcl_count(au) if self.mode == 'calibrate' else 0)
            self.out_n += 1
            return [au]
