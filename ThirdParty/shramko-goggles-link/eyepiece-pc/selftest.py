"""Loopback self-test for eyepiece-pc, no goggles needed.

Starts a fake Eyepiece receiver on 127.0.0.1, runs the real sender against
it, checks the protocol (STREAM first, then VIDEO with keyframe flags that
match IDRs), writes the received Annex-B stream to a file and decodes it with
ffmpeg/ffprobe to prove it is a valid 1920x1080 H.264 stream.

    python selftest.py                 # synthetic pattern, 300 frames
    python selftest.py --source desktop
"""
import argparse
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ep_protocol as ep  # noqa: E402
from annexb import is_idr, nal_types  # noqa: E402
import eyepiece_pc  # noqa: E402


def malformed(au, key):
    """Is this access unit not what the goggles' decoder takes? Every picture must start with an access
    unit delimiter (NAL 9) and every keyframe must carry its SPS (NAL 7). (#12, JF-Belanger)"""
    types = nal_types(au)
    return not types or types[0] != 9 or (key and 7 not in types)


class FakeReceiver(threading.Thread):
    def __init__(self, out_path):
        super().__init__(daemon=True)
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.out_path = out_path
        # key_at: the picture number of each keyframe; key_max: the largest keyframe in bytes (u164-q Q3c)
        self.result = dict(first_type=None, stream=None, video=0, keys=0, key_mismatch=0, malformed=0, bytes=0,
                           key_at=[], key_max=0)

    def run(self):
        conn, _ = self.srv.accept()
        rd = ep.Reader()
        with open(self.out_path, 'wb') as out:
            # send an INFO like the real bridge does
            info = ep._INFO.pack(ep.EP_VERSION, 1920, 1080, 2, 0, 0)
            conn.sendall(ep.header(ep.EP_INFO, len(info)) + info)
            while True:
                try:
                    data = conn.recv(1 << 20)
                except OSError:
                    break           # sender closed at end of run; expected
                if not data:
                    break
                for mtype, flags, payload in rd.feed(data):
                    if self.result['first_type'] is None:
                        self.result['first_type'] = mtype
                    if mtype == ep.EP_STREAM:
                        w, h, codec, fps, _ = ep._STREAM.unpack(payload)
                        self.result['stream'] = dict(w=w, h=h, codec=codec, fps=fps)
                    elif mtype == ep.EP_VIDEO:
                        au = payload[ep._VIDEO.size:]
                        key = bool(flags & ep.EP_FLAG_KEY)
                        self.result['video'] += 1
                        self.result['keys'] += key
                        if key:
                            self.result['key_at'].append(self.result['video'] - 1)
                            self.result['key_max'] = max(self.result['key_max'], len(au))
                        self.result['key_mismatch'] += key != is_idr(au)
                        self.result['malformed'] += bool(malformed(au, key))
                        self.result['bytes'] += len(au)
                        out.write(au)
                        # acknowledge display like the bridge (ep_frame_t)
                        fr = ep._FRAME.pack(0, 0, 0, 3000, 0, 0, 0)
                        try:
                            conn.sendall(ep.header(ep.EP_FRAME, len(fr)) + fr)
                        except OSError:
                            pass
        conn.close()


def probe(ffmpeg, path):
    ffprobe = str(Path(ffmpeg).with_name('ffprobe.exe' if sys.platform == 'win32' else 'ffprobe'))
    if not Path(ffprobe).is_file():
        import shutil
        ffprobe = shutil.which('ffprobe') or ffprobe
    if Path(ffprobe).is_file():
        r = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                            '-show_entries', 'stream=codec_name,profile,width,height,refs,has_b_frames,nb_read_frames',
                            '-of', 'json', str(path)], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)['streams'][0]
    # fallback (no ffprobe next to ffmpeg, e.g. the macOS package carries ffmpeg alone): decode with ffmpeg,
    # and read codec and size from the stream line ffmpeg itself prints for the input
    r = subprocess.run([ffmpeg, '-v', 'error', '-i', str(path), '-f', 'null', '-'],
                       capture_output=True, text=True)
    out = dict(decode_returncode=r.returncode, decode_errors=r.stderr.strip()[-500:])
    info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(path)], capture_output=True, text=True)
    out.update(stream_line(info.stderr))
    return out


def stream_line(text):
    """{'codec_name', 'width', 'height'} from ffmpeg's own "Stream #0:0: Video: h264 (High), yuv420p, 1920x1080"
    line; {} when there is none. Only a decode that returned 0 makes the size count (see checks())."""
    import re
    m = re.search(r'Stream #\d+:\d+[^\n]*?: Video: (\w+)[^\n]*?[ ,](\d{2,5})x(\d{2,5})(?=[ ,\n]|$)', text or '')
    if not m:
        return {}
    return dict(codec_name=m.group(1), width=int(m.group(2)), height=int(m.group(3)))


# 'one reference frame' (#12, JF-Belanger) holds for the macOS VideoToolbox path it came from. Windows hardware
# encoders (NVENC measured 06.12) write more reference frames and the goggles show them fine, so on other systems
# the check would fail a working sender: it runs on macOS only (lead 32).
REFS_CHECK = sys.platform == 'darwin'


def checks(r, pr, stats, frames, want_fps=0):
    """Named PASS/FAIL checks of one run.

    `r` = FakeReceiver.result, `pr` = probe() of the received file, `stats` = what `eyepiece_pc.run`
    returned. The STREAM header's fps is checked against the fps the sender chose and reported
    (`stats['fps']`; without `--fps` autotune picks it, e.g. 50 for libx264) and must be one the panel
    takes; with `--fps` it must also be that value (after the sender's own 60/75/90/120 mapping)."""
    s = r['stream'] or {}
    out = {
        'STREAM sent first': r['first_type'] == ep.EP_STREAM,
        'STREAM is 1920x1080 h264': (s.get('w'), s.get('h'), s.get('codec')) == (1920, 1080, 0),
        'STREAM fps is the fps the sender chose': (s.get('fps') is not None and s.get('fps') == stats.get('fps')
                                                   and s.get('fps') in set(eyepiece_pc.ALLOWED_FPS) | set(eyepiece_pc.PROVEN_RATES)),
    }
    if want_fps:
        out['STREAM fps equals --fps'] = s.get('fps') == eyepiece_pc.normalize_fps(want_fps)[0]
    out.update({
        'all frames arrived': r['video'] == stats['sent'] and r['video'] >= frames * 0.95,
        'keyframes present': r['keys'] >= 1,
        'keyframe flag == IDR': r['key_mismatch'] == 0,
        'every picture starts with an AUD, keyframes carry SPS': r['malformed'] == 0,
        'decodes as 1920x1080': (pr.get('width') == 1920 and pr.get('height') == 1080
                                 and pr.get('decode_returncode', 0) == 0),
        'no B-frames': str(pr.get('has_b_frames', '0')) == '0',
    })
    # only when the probe knows the count: the macOS package carries ffmpeg alone (no ffprobe), and its fallback
    # probe reads codec and size but not refs (macOS build 47651291239 failed on refs=None, lead 33)
    if REFS_CHECK and pr.get('refs') is not None:
        out['one reference frame'] = str(pr.get('refs')) == '1'
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', default='test', choices=('test', 'desktop'))
    p.add_argument('--frames', type=int, default=300)
    p.add_argument('--fps', type=int, default=0, choices=(0, 50, 60, 75, 90, 100, 120),
                   help='0 = the sender (autotune) chooses, as in a normal start; else this rate is checked')
    p.add_argument('--encoder', default=None, help='force one encoder (e.g. h264_videotoolbox, libx264)')
    p.add_argument('--capture', default=None, help='force one screen grabber (e.g. avfoundation)')
    # u164-q Q3c: the sender's tester options, same ranges as eyepiece_pc's (not given = the plan's)
    p.add_argument('--keyframe-interval', type=float, default=None, dest='keyframe_interval', metavar='SECONDS')
    p.add_argument('--vbv-ms', type=float, default=None, dest='vbv_ms', metavar='MS')
    a = p.parse_args()
    if a.keyframe_interval is not None and not (
            eyepiece_pc.KEYFRAME_INTERVAL_RANGE[0] <= a.keyframe_interval <= eyepiece_pc.KEYFRAME_INTERVAL_RANGE[1]):
        p.error('--keyframe-interval must be %g to %g seconds' % eyepiece_pc.KEYFRAME_INTERVAL_RANGE)
    if a.vbv_ms is not None and not eyepiece_pc.VBV_MS_RANGE[0] <= a.vbv_ms <= eyepiece_pc.VBV_MS_RANGE[1]:
        p.error('--vbv-ms must be %g to %g milliseconds' % eyepiece_pc.VBV_MS_RANGE)
    out = HERE.parent / 'work' / 'selftest.h264'
    out.parent.mkdir(parents=True, exist_ok=True)
    rx = FakeReceiver(out)
    rx.start()
    stats = eyepiece_pc.run(argparse.Namespace(
        host='127.0.0.1', port=rx.port, source=a.source, display=0, fps=a.fps, mbit=40,
        keyframe_seconds=a.keyframe_interval or 1, keyframe_interval=a.keyframe_interval, vbv_ms=a.vbv_ms,
        frames=a.frames, headtrack=False, opentrack_port=0,
        ffmpeg=None, quiet=True, encoder=a.encoder, capture=a.capture,
        blind_seconds=10.0, on_stats=lambda *_: None, on_goggles_log=None,
        on_picture=lambda *_: None))
    rx.join(timeout=10)
    r = rx.result
    pr = probe(eyepiece_pc.find_ffmpeg(), out)
    result = checks(r, pr, stats, a.frames, a.fps)
    keys = r.pop('key_at')
    gaps = sorted({b - a_ for a_, b in zip(keys, keys[1:])})
    print(json.dumps(dict(receiver=r, probe=pr, sender_fps=stats.get('fps'), key_gaps=gaps), indent=1))
    for k, v in result.items():
        print(('PASS ' if v else 'FAIL ') + k)
    sys.exit(0 if all(result.values()) else 1)


if __name__ == '__main__':
    main()
