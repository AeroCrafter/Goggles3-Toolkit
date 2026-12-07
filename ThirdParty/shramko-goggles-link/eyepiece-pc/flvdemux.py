"""Zero-delay access units from ffmpeg: demux an FLV stream into Annex-B access units.

Why: a raw H.264 elementary stream has no "end of picture" marker, so a splitter can only release
picture N once picture N+1 starts - every frame waits one whole frame interval (10 ms at 100 fps,
17 ms at 60 fps) inside the sender. FLV frames each picture with its length, so a picture is
forwarded the moment the encoder has written it.

ffmpeg writes H.264 into FLV in AVCC form (length-prefixed NAL units, SPS/PPS in a separate
"sequence header"). This turns each video tag back into what the goggles' decoder is fed elsewhere
in this project: one Annex-B access unit, starting with an access unit delimiter, with SPS/PPS in
front of every keyframe.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import struct

START = b'\x00\x00\x00\x01'
AUD = START + b'\x09\xf0'           # access unit delimiter, primary_pic_type 7 (any slice type)
MAX_TAG = 8 * 1024 * 1024


class FlvDemuxer:
    """Feed FLV bytes, get back [(access_unit_bytes, is_keyframe)] as soon as each tag is complete."""

    def __init__(self):
        self.buf = bytearray()
        self.header_done = False
        self.nal_len = 4
        self.params = []            # SPS + PPS NAL units (raw, no start code)

    def _parse_config(self, data):
        """AVCDecoderConfigurationRecord -> NAL length size and the SPS/PPS list."""
        if len(data) < 7:
            return
        self.nal_len = (data[4] & 3) + 1
        params, i = [], 5
        for mask in (0x1F, 0xFF):                    # SPS count (5 bits), then PPS count
            if i >= len(data):
                break
            n = data[i] & mask
            i += 1
            for _ in range(n):
                if i + 2 > len(data):
                    break
                ln = struct.unpack_from('>H', data, i)[0]
                i += 2
                params.append(bytes(data[i:i + ln]))
                i += ln
        if params:
            self.params = params

    def _access_unit(self, data, key):
        nals, i, n = [], 0, self.nal_len
        while i + n <= len(data):
            ln = int.from_bytes(data[i:i + n], 'big')
            i += n
            if ln <= 0 or i + ln > len(data):
                break
            nals.append(bytes(data[i:i + ln]))
            i += ln
        if not nals:
            return None
        types = [x[0] & 0x1F for x in nals]
        body = [x for x, t in zip(nals, types) if t != 9]            # our own AUD goes first
        if (key or 5 in types) and 7 not in types:
            body = self.params + body                                 # decoder needs SPS/PPS at each IDR
        return AUD + b''.join(START + x for x in body)

    def feed(self, data):
        return [(au, key) for au, key, _ in self.feed_timed(data)]

    def feed_timed(self, data):
        """Like feed(), but each item is (access_unit_bytes, is_keyframe, pts_ms): the tag timestamp
        (32 bits, 1 ms steps) plus the composition time offset, as ffmpeg's muxer wrote it."""
        self.buf.extend(data)
        out = []
        if not self.header_done:
            if len(self.buf) < 13:
                return out
            if self.buf[:3] != b'FLV':
                raise ValueError('not an FLV stream')
            off = struct.unpack_from('>I', self.buf, 5)[0]
            if len(self.buf) < off + 4:
                return out
            del self.buf[:off + 4]                   # file header + PreviousTagSize0
            self.header_done = True
        while len(self.buf) >= 11:
            ttype = self.buf[0] & 0x1F
            size = int.from_bytes(self.buf[1:4], 'big')
            if size > MAX_TAG:
                raise ValueError('FLV tag too large: %d' % size)
            total = 11 + size + 4
            if len(self.buf) < total:
                break
            body = bytes(self.buf[11:11 + size])
            ts = int.from_bytes(self.buf[4:7], 'big') | (self.buf[7] << 24)
            del self.buf[:total]
            if ttype != 9 or len(body) < 5 or (body[0] & 0x0F) != 7:
                continue                             # not H.264 video (script data etc.)
            if body[1] == 0:
                self._parse_config(body[5:])
            elif body[1] == 1:
                key = (body[0] >> 4) == 1
                cts = int.from_bytes(body[2:5], 'big', signed=True)
                au = self._access_unit(body[5:], key)
                if au:
                    out.append((au, key, (ts + cts) & 0xFFFFFFFF))
        return out


class NativeDemuxer:
    """Frames from the native macOS capture helper (macos-native/sgl-capture).

    Record: 'SGLF' magic, u32 length (LE), u8 flags (bit0 = keyframe), u64 capture time in
    microseconds (helper's monotonic clock), then `length` bytes of Annex-B access unit.
    """
    HDR = struct.Struct('<4sIBQ')

    def __init__(self):
        self.buf = bytearray()
        self.last_capture_us = 0

    def feed(self, data):
        self.buf.extend(data)
        out = []
        while len(self.buf) >= self.HDR.size:
            magic, ln, flags, t_us = self.HDR.unpack_from(self.buf, 0)
            if magic != b'SGLF' or ln > MAX_TAG:
                raise ValueError('bad frame record from the capture helper')
            if len(self.buf) < self.HDR.size + ln:
                break
            au = bytes(self.buf[self.HDR.size:self.HDR.size + ln])
            del self.buf[:self.HDR.size + ln]
            self.last_capture_us = t_us
            out.append((au, bool(flags & 1)))
        return out

