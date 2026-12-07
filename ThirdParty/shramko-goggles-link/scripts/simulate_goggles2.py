"""Show what the launcher does on the Goggles 2 / Integra bridge path - without touching any hardware.

In the style of simulate_waiting.py: made-up goggles behind the real code. The real goggles-bridge engine
(fetched by scripts/fetch_upstreams.ps1) runs against a fake USB device that answers the Virtual Flight
handshake and counts every packet, and a fake encoder that hands it small H.264 pictures. The window text
is printed as the person would see it.

    python scripts/simulate_goggles2.py            # all scenes
    python scripts/simulate_goggles2.py vf_closed  # one or more scenes by name
    python scripts/simulate_goggles2.py --no-cold-identity stream   # goggles that answer identity only after
                                                                    # a heartbeat: the probe stops the run

Scenes:
    without_flag     Goggles 2 on USB, launcher started without --experimental-bridge: refused as 1.3.1,
                     the device gets no packet
    goggles3_flag    Goggles 3 on USB with the flag: the Goggles 3 path, the bridge is not started
    n3_flag          Goggles N3 on USB with the flag: refused, no packet
    vf_closed        Goggles 2 answer heartbeat and identity but not simulator mode (Virtual Flight not
                     open): the hint is shown, the program keeps waiting, no video is sent
    stream           Goggles 2 in Virtual Flight: handshake, picture, stats, clean stop at --bridge-seconds
    wrong_identity   a device with the Goggles 2 USB layout answers 'E3T ZV902' to the identity probe:
                     refused at once, one packet sent (identity), no heartbeat, no simulator mode, no video
    no_cold_identity goggles that answer identity only after a heartbeat: the probe gets no reply, three
                     identity requests in total, then the run stops
    oversize         the encoder hands out 60 KB frames: none is sent, the encoder restarts, the stream
                     stops after the third
    cable_pulled     the USB link dies during the picture and comes back: loss reported, picture back

Every scene checks that the device got nothing outside heartbeat / identity / simulator mode / video,
and the script exits 1 when a scene fails.

Part of Shramko Goggles Link (AGPL-3.0-or-later). goggles-bridge is GPL-3.0 (THIRD_PARTY.md).
"""
import queue
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402
import device_profiles  # noqa: E402
import duml  # noqa: E402
import shramko_goggles_link as app  # noqa: E402

COLD_IDENTITY = True                  # --no-cold-identity sets False: the goggles answer identity only after a heartbeat

AUD = b'\0\0\0\1\x09\xf0'
IDR = b'\0\0\0\1\x65'
P = b'\0\0\0\1\x41'


def pnp_device(code, verdict, bus_name='e3t'):
    """One winpnp.dji_devices() entry: the Goggles 2 / Integra USB layout on the DJI 5.0.0.7 driver."""
    return dict(bus_name=bus_name, instance_id='USB\\VID_2CA3&PID_0020\\SIM', serial='SIM', port='Port_#0003.Hub_#0002',
                layout={0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'},
                code=code, verdict=verdict, kind='unknown',
                nodes=[dict(id='USB\\VID_2CA3&PID_0020&MI_04\\SIM', mi=4, service='libusb0_device',
                            cls='libusb-win32 devices', name='MI04', bus_name='', problem=0,
                            parent='USB\\VID_2CA3&PID_0020\\SIM')])


class FakeGoggles:
    """The goggles on the DUML level: answers heartbeat and identity, simulator mode when Virtual Flight is
    open, takes video; counts every packet by (cmd_set, cmd_id). `die_after` video frames: the USB link dies
    once (UsbTransportError), the next open works.

    `cold_identity` True (default): the identity request is answered on a new open with nothing sent before
    it, so the launcher's identity probe passes. False (--no-cold-identity): identity is answered only after a
    heartbeat on the same open, so the probe gets no reply and the run stops after PROBE_ATTEMPTS tries.
    Packets are read and answered with the repo's own DUML code (bridge, duml), not goggles-bridge's."""

    def __init__(self, up, identity='E3T ZV900 AC SIM', virtual_flight=True, die_after=None, cold_identity=None):
        self.up = up
        self.identity, self.virtual_flight, self.die_after = identity, virtual_flight, die_after
        self.cold_identity = COLD_IDENTITY if cold_identity is None else cold_identity
        self.got = {}
        self.video_frames = 0
        self.opens = 0
        self.died = False
        self.lock = threading.Lock()

    def open(self):
        self.opens += 1
        return FakeLink(self)

    def report(self):
        return ', '.join('%02x/%02x x%d' % (k[0], k[1], n) for k, n in sorted(self.got.items())) or 'nothing'

    def only_allowed(self):
        return all(k in bridge.ALLOWED for k in self.got)


class FakeLink:
    def __init__(self, goggles):
        self.g = goggles
        self.incoming = queue.Queue()
        self.sim_on = False
        self.heartbeat_seen = False
        self.closed = False
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))
        for req in bridge.incoming_packets(data):
            cmd = req.cmd
            with self.g.lock:
                self.g.got[cmd] = self.g.got.get(cmd, 0) + 1
            if cmd == bridge.VIDEO:
                if not self.sim_on:
                    raise AssertionError('video before the simulator-mode reply')
                if req.payload[bridge.VIDEO_LAST] == 1:  # last fragment of a frame
                    self.g.video_frames += 1
                    if self.g.die_after and not self.g.died and self.g.video_frames >= self.g.die_after:
                        self.g.died = True
                        raise self.g.up.usb.UsbTransportError('simulated: cable pulled')
                continue
            payload = b'\0'
            if cmd == bridge.HEARTBEAT:
                self.heartbeat_seen = True
            if cmd == bridge.IDENTITY:
                if not (self.g.cold_identity or self.heartbeat_seen):
                    continue                            # --no-cold-identity: silent until a heartbeat
                payload += self.g.identity.encode()
            if cmd == bridge.SIM_MODE:
                if not self.g.virtual_flight:
                    continue                            # outside Virtual Flight: no reply at all
                self.sim_on = True
            if cmd not in (bridge.HEARTBEAT, bridge.IDENTITY, bridge.SIM_MODE):
                continue
            body = bytes([req.receiver, req.sender, req.seq & 0xFF, req.seq >> 8, 0xC0, cmd[0], cmd[1]]) + payload
            self.incoming.put(duml.frame(body))         # response bit, ack 2, receiver and sender swapped

    def read(self, timeout_ms=100):
        try:
            return self.incoming.get(timeout=timeout_ms / 1000)
        except queue.Empty:
            return b''

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def avi_chunk(fourcc, data):
    """One RIFF chunk: fourcc, little-endian size, data, a pad byte to an even length."""
    return fourcc + struct.pack('<I', len(data)) + data + (b'\0' if len(data) % 2 else b'')


def avi_list(kind, body):
    return b'LIST' + struct.pack('<I', 4 + len(body)) + kind + body


def avi_header(width=1920, height=1080, fps=60):
    """The start of a nonseekable single-stream H.264 AVI as FFmpeg writes it to a pipe (RIFF and movi sizes
    unknown, 0). Our own fixture: the upstream tests folder is no longer put on sys.path (t4-c S4).
    Not checked against goggles-bridge's AVI reader on this PC (never run here)."""
    avih = struct.pack('<14I', 1_000_000 // fps, 0, 0, 0x10, 0, 0, 1, 0, width, height, 0, 0, 0, 0)
    strh = (b'vids' + b'H264' + struct.pack('<IHHIIIIIIII', 0, 0, 0, 0, 1, fps, 0, 0, 0, 0xFFFFFFFF, 0)
            + struct.pack('<4h', 0, 0, width, height))
    strf = struct.pack('<IiiHH4sIiiII', 40, width, height, 1, 24, b'H264', width * height * 3, 0, 0, 0, 0)
    hdrl = avi_list(b'hdrl', avi_chunk(b'avih', avih) + avi_list(b'strl', avi_chunk(b'strh', strh)
                                                                    + avi_chunk(b'strf', strf)))
    return b'RIFF' + struct.pack('<I', 0) + b'AVI ' + hdrl + b'LIST' + struct.pack('<I', 0) + b'movi'


class FakeEncoderOutput:
    """FFmpeg's stdout: a nonseekable single-stream AVI with one picture every 1/fps seconds."""

    def __init__(self, stopped, frame_bytes, fps=60):
        self.stopped, self.fps, self.frame_bytes = stopped, fps, frame_bytes
        self.header = avi_header(fps=fps)
        self.chunk = avi_chunk
        self.n = 0

    def picture(self):
        body = (IDR if self.n % (self.fps * 3) == 0 else P) + b'\0' * max(0, self.frame_bytes - 11)
        self.n += 1
        return AUD + body

    def read(self, _size):
        if self.stopped.is_set():
            return b''
        if self.n == 0:
            first = self.header + self.chunk(b'00dc', self.picture())
            return first
        self.stopped.wait(1.0 / self.fps)
        if self.stopped.is_set():
            return b''
        return self.chunk(b'00dc', self.picture())

    def close(self):
        pass


class FakeEncoder:
    pid = 4242

    def __init__(self, frame_bytes=2_000, fps=60):
        self.stopped = threading.Event()
        self.stdout = FakeEncoderOutput(self.stopped, frame_bytes, fps)

    def poll(self):
        return 0 if self.stopped.is_set() else None

    def terminate(self):
        self.stopped.set()

    def kill(self):
        self.stopped.set()

    def wait(self, timeout=None):
        return 0


def make_encoder_factory(frame_bytes, started):
    def factory(command, **kwargs):
        enc = FakeEncoder(frame_bytes)
        started.append(enc)
        return enc
    return factory


def run_engine(name, goggles, argv, frame_bytes=2_000, seconds=4):
    """run_bridge with the real engine, the fake goggles and the fake encoder. Returns (window lines, summary, error)."""
    up = goggles.up
    lines, encoders = [], []
    argv = list(argv) + ['--bridge-seconds=%d' % seconds]
    log_dir = Path(tempfile.mkdtemp(prefix='sgl-g2-'))
    summary = error = None
    t0 = time.monotonic()

    def say(text=''):
        lines.append(text)
        print('[window] %s' % text, flush=True)
    try:
        summary = bridge.run_bridge(pnp_device(None, 'not_zv902'), argv, say, lambda t: None,
                                    ffmpeg='ffmpeg.exe', log_dir=log_dir, up=up,
                                    transport=lambda dll: goggles.open(),      # guard and identity probe inside
                                    process_factory=make_encoder_factory(frame_bytes, encoders))
    except bridge.BridgeError as e:
        error = str(e)
        print('[window] Problem: %s' % e, flush=True)
    print('[simulation] %s: %.1f s, device got: %s; encoders started: %d; video frames: %d'
          % (name, time.monotonic() - t0, goggles.report(), len(encoders), goggles.video_frames), flush=True)
    return lines, summary, error, encoders


def banner(name):
    print('\n' + '=' * 30 + ' scene: %s ' % name + '=' * 30, flush=True)


def scene_without_flag():
    banner('without_flag')
    dev = pnp_device(None, 'not_zv902')
    path = device_profiles.dispatch(dev['code'], dev['verdict'], experimental=False)
    text = app.not_goggles3_text(dev['bus_name'], dev['code'])
    print('[window] Problem: %s' % text, flush=True)
    ok = path == 'refused' and 'Nothing was sent' in text and app.check_argv(['--bridge-seconds=5']) is not None
    print('[simulation] without_flag: path %s, bridge options refused without the flag -> %s'
          % (path, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_goggles3_flag():
    banner('goggles3_flag')
    path = device_profiles.dispatch(*device_profiles.classify_usb('Goggles3-SIM', {3: 'bulk', 4: 'bulk'}),
                                    experimental=True)
    ok = path == 'receiver'
    print('[simulation] goggles3_flag: path %s (the 1.3.1 Goggles 3 path) -> %s' % (path, 'PASS' if ok else 'FAIL'),
          flush=True)
    return ok


def scene_n3_flag():
    banner('n3_flag')
    code, verdict = device_profiles.classify_usb('N3-SIM', {0: 'rndis', 2: 'storage', 4: 'bulk'})
    path = device_profiles.dispatch(code, verdict, experimental=True)
    text = app.not_goggles3_text('N3-SIM', code)
    print('[window] Problem: %s' % text, flush=True)
    ok = path == 'refused' and 'Goggles N3' in text
    print('[simulation] n3_flag: path %s -> %s' % (path, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_vf_closed(up):
    banner('vf_closed')
    bridge.REMIND_EVERY_S = 3.0
    g = FakeGoggles(up, virtual_flight=False)
    lines, summary, error, encoders = run_engine('vf_closed', g, ['--experimental-bridge'], seconds=9)
    hint = sum(1 for ln in lines if ln == bridge.VIRTUAL_FLIGHT_HINT)
    reminders = sum(1 for ln in lines if 'Still waiting for More > DJI Virtual Flight' in ln)
    ok = (hint == 1 and reminders >= 1 and g.only_allowed() and (0x0B, 0x53) not in g.got
          and not encoders and error is None and g.got.get((0x0B, 0x1A), 0) >= 1)
    print('[simulation] vf_closed: hint shown %d, reminders %d, no video, no encoder -> %s'
          % (hint, reminders, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_stream(up):
    banner('stream')
    g = FakeGoggles(up)
    lines, summary, error, encoders = run_engine('stream', g, ['--experimental-bridge', '--fps=60'], seconds=4)
    ok = (error is None and bridge.READY_TEXT in lines and g.video_frames >= 60 and g.only_allowed()
          and summary and summary['model'] == 'DJI Goggles 2' and summary['frames'] == g.video_frames
          and len(encoders) == 1 and summary['largest_frame'] <= bridge.MAX_FRAME_BYTES)
    print('[simulation] stream: READY shown %s, %d frames to the goggles, summary %s -> %s'
          % (bridge.READY_TEXT in lines, g.video_frames, summary, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_wrong_identity(up):
    banner('wrong_identity')
    g = FakeGoggles(up, identity='E3T ZV902 AC SIM')
    lines, summary, error, encoders = run_engine('wrong_identity', g, ['--experimental-bridge'], seconds=5)
    ok = (error is not None and 'E3T ZV902' in error and g.got == {bridge.IDENTITY: 1} and g.opens == 1
          and not encoders)
    print('[simulation] wrong_identity: refused %s, packets %s, no heartbeat, no simulator mode, no encoder -> %s'
          % (error is not None, g.report(), 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_no_cold_identity(up):
    banner('no_cold_identity')
    g = FakeGoggles(up, cold_identity=False)
    lines, summary, error, encoders = run_engine('no_cold_identity', g, ['--experimental-bridge'], seconds=15)
    ok = (error is not None and g.got == {bridge.IDENTITY: bridge.PROBE_ATTEMPTS} and g.opens == bridge.PROBE_ATTEMPTS
          and not encoders)
    print('[simulation] no_cold_identity: stopped %s, packets %s, opens %d -> %s'
          % (error is not None, g.report(), g.opens, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_oversize(up):
    banner('oversize')
    g = FakeGoggles(up)
    lines, summary, error, encoders = run_engine('oversize', g, ['--experimental-bridge'], frame_bytes=60_000, seconds=12)
    over = sum(1 for ln in lines if 'larger than the goggles accept' in ln)
    ok = (g.video_frames == 0 and error is not None and 'exceed the size limit' in error and over >= 3
          and len(encoders) >= 3 and g.only_allowed())
    print('[simulation] oversize: frames sent %d, oversize lines %d, encoder restarts %d, stopped: %s -> %s'
          % (g.video_frames, over, len(encoders) - 1, error is not None, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def scene_cable_pulled(up):
    banner('cable_pulled')
    g = FakeGoggles(up, die_after=30)
    lines, summary, error, encoders = run_engine('cable_pulled', g, ['--experimental-bridge'], seconds=6)
    lost = any('USB link ended' in ln or ln == bridge.LOST_TEXT for ln in lines)
    back = bridge.BACK_TEXT in lines and 'The picture is back.' in lines
    ok = (error is None and lost and back and g.opens == 2 and g.video_frames > 30 and g.only_allowed()
          and len(encoders) == 2)
    print('[simulation] cable_pulled: loss reported %s, picture back %s, USB opens %d, frames %d -> %s'
          % (lost, back, g.opens, g.video_frames, 'PASS' if ok else 'FAIL'), flush=True)
    return ok


def options(argv):
    """Scene names from argv; --no-cold-identity makes every scene's goggles silent to a cold identity request."""
    global COLD_IDENTITY
    argv = list(argv)
    if '--no-cold-identity' in argv:
        argv.remove('--no-cold-identity')
        COLD_IDENTITY = False
    return argv or ['without_flag', 'goggles3_flag', 'n3_flag', 'vf_closed', 'stream', 'wrong_identity',
                    'oversize', 'cable_pulled', 'no_cold_identity']


def main(argv=None):
    names = options(sys.argv[1:] if argv is None else argv)
    up = None
    failed = []
    for name in names:
        fn = globals()['scene_' + name]
        if fn.__code__.co_argcount:
            if up is None:
                try:
                    up = bridge.load_upstream()
                except bridge.BridgeError as e:
                    print('[simulation] %s: skipped, %s' % (name, e), flush=True)
                    continue
                up.engine.default_windows_encoder = lambda *a, **k: 'nvenc'     # the scenes do not depend on this PC's GPU
            ok = fn(up)
        else:
            ok = fn()
        if not ok:
            failed.append(name)
    if failed:
        print('[simulation] FAILED: %s' % ', '.join(failed), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
