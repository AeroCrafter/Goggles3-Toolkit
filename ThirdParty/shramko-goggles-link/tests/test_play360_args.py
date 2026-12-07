"""Lane t5-a stage 5 (contract 15): the 360 player wired into the sender and the launcher.

- `pipe360`: ffmpeg reads the player's raw NV12 frames on stdin (no grabber, no fit) with the desktop's encoder args;
- `parse_args` takes `--play360`, `--fov360`, `--predict360-ms` and refuses wrong values;
- the launcher passes `--play360=...`, maps a dropped video path, and refuses a missing file or a file that is not a
  360 video before the instance guard, adb, USB or the goggles (main() in-process on the rig, never as a program);
- one session with a fake player and the real ffmpeg: stdin=PIPE, the player starts and stops around the encoder,
  and the pts of every access unit is the player's `capture_time(n)`.
No adb, USB or goggles; the receiver is a local fake socket.
"""
import os
import shutil
import threading
import time
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_sender_stall import Receiver
from test_t2w_fix1 import GOGGLES
from vr360 import decode as d
from vr360.backend import PIPE360, Pipe360Backend
from vr360 import player as pl

PIPE_IN = ['-f', 'rawvideo', '-pix_fmt', 'nv12', '-video_size', '1920x1080', '-framerate', '100', '-i', 'pipe:0']
from test_vr360_review1 import BASE  # noqa: E402 - a probe text of a 10 s file, '%s' = the projection


def _tail(cmd):
    return cmd[cmd.index('-fps_mode'):]


# ---- pipe360 command ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize('encoder', ep_pc.ALL_ENCODERS)
def test_pipe360_reads_stdin_without_grabber_or_fit_and_encodes_as_the_desktop(encoder):
    fps = 50 if encoder == 'libx264' else 100
    pipe_in = PIPE_IN[:7] + [str(fps)] + PIPE_IN[8:]
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', fps, 20, 0, 1, encoder=encoder, capture=PIPE360,
                                pipe_input=pipe_in, encoder_preset='p1', vbv_frames=2)
    k = cmd.index('-f')
    assert cmd[k:k + len(pipe_in)] == pipe_in
    text = ' '.join(cmd)
    for word in ('ddagrab', 'gdigrab', 'lavfi', 'avfoundation', 'x11grab', 'scale=', 'pad=', '-vf',
                 '-filter_complex', 'setpts'):
        assert word not in text, (word, cmd)
    desktop = ep_pc.encoder_command('ffmpeg', 'desktop', fps, 20, 0, 1, encoder=encoder, capture='ddagrab',
                                    encoder_preset='p1', vbv_frames=2)
    assert _tail(cmd) == _tail(desktop)
    assert cmd[-3:] == ['-f', 'h264', 'pipe:1']


def test_pipe360_without_player_input_is_never_a_grabber():
    with pytest.raises(ValueError):
        ep_pc.encoder_command('ffmpeg', 'desktop', 100, 20, 0, 1, encoder='h264_nvenc', capture=PIPE360)
    probe = ep_pc.encoder_command('ffmpeg', 'test', 100, 20, 0, 1, frames=6, encoder='h264_nvenc', capture=PIPE360,
                                  out='null')
    assert 'testsrc2' in ' '.join(probe) and 'ddagrab' not in ' '.join(probe)


def test_backend_command_and_candidates():
    b = Pipe360Backend()
    from capture_base import Pipeline
    cmd = b.command(Pipeline(capture=PIPE360, encoder='libx264'),
                    dict(ffmpeg='ffmpeg', fps=50, mbit=20, keyframe_s=1, pipe_input=PIPE_IN))
    assert 'pipe:0' in cmd and 'ddagrab' not in ' '.join(cmd)
    tried = []

    def probe(capture, encoder, fps, gpu):
        tried.append((capture, encoder, fps))
        return encoder != 'h264_nvenc', 'no device'
    ctx = ep_pc.ProbeContext('test', 0, probe, ep_pc.CAPTURES, ['h264_nvenc', 'libx264'], log=lambda s: None,
                             check_adapters=False)
    got = [(p.capture, p.encoder, p.framing) for p in b.candidates(ctx)]
    assert got == [(PIPE360, 'libx264', 'annexb')]
    assert tried == [(PIPE360, 'h264_nvenc', 100), (PIPE360, 'libx264', 50)]


# ---- sender options ----------------------------------------------------------------------------------------------

def test_parse_args_takes_the_three_options():
    a = ep_pc.parse_args(['--play360', 'x.mp4'])
    assert (a.play360, a.fov360, a.predict360_ms) == ('x.mp4', 60.0, 'auto')
    a = ep_pc.parse_args(['--play360=C:\\v\\a.mp4', '--fov360', '90', '--predict360-ms', '0'])
    assert (a.play360, a.fov360, a.predict360_ms) == ('C:\\v\\a.mp4', 90.0, 0.0)
    assert ep_pc.parse_args([]).play360 is None


@pytest.mark.parametrize('argv', [['--fov360', '5'], ['--fov360', '500'], ['--predict360-ms', 'soon'],
                                  ['--predict360-ms', '-1'], ['--predict360-ms', '9999'], ['--play360=']])
def test_parse_args_refuses_wrong_360_values(argv, capsys):
    with pytest.raises(SystemExit):
        ep_pc.parse_args(argv)


def test_predict_auto_uses_the_measured_latency():
    a = SimpleNamespace(predict360_ms='auto')
    assert ep_pc.predict360_ms(a, {'lat_total_p95_ms': None}) == ep_pc.PREDICT360_DEFAULT_MS
    assert ep_pc.predict360_ms(a, {'lat_total_p95_ms': 37.5}) == 37.5
    assert ep_pc.predict360_ms(SimpleNamespace(predict360_ms=0.0), {'lat_total_p95_ms': 37.5}) == 0.0


# ---- launcher ----------------------------------------------------------------------------------------------------

def test_dropped_video_maps_to_play360_and_reaches_the_sender_options():
    argv = sl.dropped_video(['C:\\v\\a.mp4'])
    assert argv == ['--play360=C:\\v\\a.mp4']
    assert sl.check_argv(argv) is None
    assert sl.stream_options(argv) == ['--play360=C:\\v\\a.mp4']
    assert sl.stream_options(['--play360', 'x.mp4', '--fov360', '80', '--predict360-ms', 'auto']) == [
        '--play360=x.mp4', '--fov360=80', '--predict360-ms=auto']
    assert sl.dropped_video(['--goggles', 'G3.mp4']) == ['--goggles', 'G3.mp4']   # a value stays a value
    assert sl.dropped_video(['selfcheck']) == ['selfcheck']                       # still an unknown option


def _refused(rig, code, words):  # noqa: F811
    text = code if isinstance(code, str) else '\n'.join(rig.out)
    assert code == 2 or isinstance(code, str), (code, rig.out)
    for w in words:
        assert w in text, rig.out
    assert 'nothing was started' in text, rig.out
    touched = [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES]
    assert touched == [], 'a device step ran: %s' % touched


def test_missing_video_is_refused_before_the_goggles(rig):  # noqa: F811
    _refused(rig, rig.main(str(rig.tmp / 'nope.mp4')), ['is not a file'])
    rig.out.clear()
    _refused(rig, rig.main('--play360', str(rig.tmp)), ['is not a file'])


def test_not_a_360_video_is_refused_before_the_goggles(rig):  # noqa: F811
    clip = rig.tmp / 'flat.mp4'
    clip.write_bytes(b'not really a video')

    def refuse(path, ffmpeg):
        raise d.Refused(d.refusal_line(path, 'no 360 layout found'))
    rig.monkeypatch.setattr(d, 'probe', refuse)
    rig.monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')
    _refused(rig, rig.main(str(clip)), ['cannot play flat.mp4', 'no 360 layout found'])


def test_wrong_360_numbers_are_refused_before_the_goggles(rig):  # noqa: F811
    for argv in (('--fov360=500',), ('--predict360-ms', 'soon'), ('--play360=a.mp4', '--play360=b.mp4')):
        rig.calls.clear()
        rig.out.clear()
        _refused(rig, rig.main(*argv), [argv[0].partition('=')[0]])


def test_good_video_reaches_the_sender_with_its_probe(rig):  # noqa: F811
    clip = rig.tmp / 'pano.mp4'
    clip.write_bytes(b'x')
    info = d.parse_probe(str(clip), BASE % 'equirectangular')
    rig.monkeypatch.setattr(d, 'probe', lambda path, ffmpeg: info)
    rig.monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')
    # review t5a-s5 m4/m8: the OpenGL check runs in a spawned child process, so a patch of gl_view.check_gl in
    # this process never reaches it (CI fix 17: red on runners without moderngl); the child runs fake_gl
    import vr360_gl_children as children
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.fake_gl)
    rig.main(str(clip), '--once')
    assert rig.runs, rig.out
    args = rig.runs[0]
    assert (args.play360, args.fov360, args.predict360_ms) == (str(clip), 60.0, 'auto')
    assert args.play360_info is info


# ---- player start position ---------------------------------------------------------------------------------------

def test_player_resumes_from_the_given_position(monkeypatch):
    started = []

    class Dec:
        eof = False

        def __init__(self, *a, **k):
            pass

        def start(self, pos):
            started.append(pos)

        def stop(self):
            pass

        def acquire(self, last):
            return None

    class FV:
        renderer = 'fake'

        def upload_nv12(self, *a):
            pass

        def render(self, *a, **k):
            pass

        def read_into(self, buf):
            pass

        def new_buffer(self):
            return bytearray(8)

        def release(self):
            pass
    monkeypatch.setattr(pl.dec, 'VideoDecoder', Dec)
    info = d.parse_probe('x.mp4', BASE % 'equirectangular')
    for pos, want in ((4.0, 4.0), (50.0, 9.0), (-3.0, 0.0)):
        p = pl.Player360('x.mp4', 50, 60.0, 50.0, lambda: (None, None), None, ffmpeg='ffmpeg', audio=False,
                         view_factory=FV, info=info)
        with open(os.devnull, 'wb') as sink:
            p.start(sink, pos_s=pos)
            p.stop()
        assert started[-1] == want


# ---- one session: fake player, real ffmpeg, fake receiver --------------------------------------------------------

class FakePlayer:
    """Contract 15 surface; writes `n` grey NV12 frames and records each one's render time."""
    instances = []

    def __init__(self, path, fps=100, fov=60.0, predict_ms=50.0, pose_fn=None, log=None, ffmpeg=None, info=None,
                 n=40):
        self.path, self.fps, self.fov, self.predict_ms, self.pose_fn = path, fps, fov, predict_ms, pose_fn
        self.info = info or 'probed'
        self.n = n
        self.times = []
        self.frames_written = 0
        self.error = None
        self.quit_requested = threading.Event()
        self.stdin = None
        self.started = self.stopped = 0
        self.start_pos = None
        self._stop = threading.Event()
        self._thread = None
        FakePlayer.instances.append(self)

    def input_args(self):
        return ['-f', 'rawvideo', '-pix_fmt', 'nv12', '-video_size', '1920x1080', '-framerate', str(self.fps),
                '-i', 'pipe:0']

    def start(self, stdin, keys=False, pos_s=0.0):
        self.stdin, self.started, self.start_pos = stdin, self.started + 1, pos_s
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        frame = bytes([128]) * (1920 * 1080 * 3 // 2)
        for n in range(self.n):
            if self._stop.is_set():
                return
            self.pose_fn()
            t = int(time.perf_counter() * 1e6) + 5_000_000_000 + n   # far from any read time: a mix-up shows
            try:
                self.stdin.write(frame)
                self.stdin.flush()
            except OSError:
                return
            self.times.append(t)
            self.frames_written = n + 1
            time.sleep(0.01)

    def capture_time(self, n):
        return self.times[n] if n < len(self.times) else None

    @property
    def alive(self):
        return True

    def media_time(self):
        return 2.5

    def status_line(self):
        return '360: fake'

    def stop(self):
        self.stopped += 1
        self._stop.set()


def test_session_feeds_the_encoder_from_the_player_and_stamps_render_time(monkeypatch):
    try:
        ffmpeg = ep_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (needed to encode the fake player frames)')
    assert shutil.which(ffmpeg) or os.path.isfile(ffmpeg)
    FakePlayer.instances.clear()
    sent, cmds = [], []
    real_video_msg, real_popen = ep_pc.ep.video_msg, ep_pc.subprocess.Popen

    def video_msg(au, pts, key):
        sent.append(pts)
        return real_video_msg(au, pts, key)

    def popen(cmd, **k):
        cmds.append((cmd, k.get('stdin')))
        return real_popen(cmd, **k)
    monkeypatch.setattr(ep_pc.ep, 'video_msg', video_msg)
    ep_pc.size_lines_supported(ffmpeg)   # L2b: the real probe's answer, asked before the Popen spy (review R2)
    monkeypatch.setattr(ep_pc.subprocess, 'Popen', popen)
    rx = Receiver(20.0)
    lines = []
    n = 40
    args = SimpleNamespace(source='desktop', mbit=20, display=0, keyframe_seconds=1, frames=n,
                           host='127.0.0.1', port=rx.port, headtrack=True, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, play360='pano.mp4', fov360=70.0,
                           predict360_ms='auto', play360_info='known', play360_pos=1.5,
                           player360_factory=lambda *a, **k: FakePlayer(*a, n=n, **k))
    r = ep_pc.session(args, ffmpeg, PIPE360, 'libx264', 50)
    assert len(FakePlayer.instances) == 1
    p = FakePlayer.instances[0]
    assert (p.started, p.stopped, p.start_pos, p.fov, p.fps, p.info) == (1, 1, 1.5, 70.0, 50, 'known')
    assert p.predict_ms == ep_pc.PREDICT360_DEFAULT_MS
    cmd, stdin = cmds[0]
    assert stdin == ep_pc.subprocess.PIPE and 'pipe:0' in cmd and 'ddagrab' not in ' '.join(cmd)
    assert args.play360_pos == 2.5                       # the next encoder goes on from the player's position
    assert len(sent) >= n - 2, (r, len(sent))
    assert sent == p.times[:len(sent)], 'pts is not the render time of each frame'
