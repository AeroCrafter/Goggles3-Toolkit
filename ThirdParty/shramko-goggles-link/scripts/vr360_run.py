"""Developer entry of the 360 player (no goggles, never the launcher).

  --make-test-clip OUT [--size 3840x1920] [--seconds 6] [--fps 30] [--codec h264|hevc]
      colour-cell equirect + time marker + 1 kHz beep each second (vr360/clipgen.py)
  --decode-bench FILE [--cap 3840] [--seconds 10] [--hwaccel pick|auto|cuda|none]
      decodes FILE to capped NV12 through the pipe as fast as it goes; prints decoded fps and MB/s
  --make-sweep-trace OUT [--seconds 4]
      writes a head-sweep pose trace (yaw +-90, pitch +-25, roll +-8) as JSON (vr360/trace.py)
  --play FILE --out OUT.h264 [--pose-trace TRACE.json] [--seconds N] [--fps 50] [--fov 60] [--predict-ms 0]
         [--encoder libx264] [--mbit 20] [--frame-log FRAMES.csv] [--gpu discrete|default] [--audio] [--keys]
      Player360 with a recorded head pose (default: the sweep) -> real ffmpeg encoder with the product's
      `_encoder_args` -> raw H.264 file. Prints the 360 status line every second and a summary.
"""
import argparse
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

from vr360 import clipgen  # noqa: E402
from vr360 import decode as d  # noqa: E402
from vr360 import trace as tr  # noqa: E402


def find_ffmpeg():
    import shutil
    ff = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')
    if not ff:
        raise SystemExit('ffmpeg not found; set SHRAMKO_FFMPEG')
    return ff


def decode_bench(ff, path, cap, seconds, hwaccel):
    info = d.probe(path, ff)
    dec = d.VideoDecoder(info, ff, cap_w=cap, hwaccel=hwaccel)
    n, t0, t_first = 0, time.perf_counter(), None
    for _n, _t, _mv in dec.frames():
        if t_first is None:
            t_first = time.perf_counter()
        n += 1
        if time.perf_counter() - t0 > seconds:
            break
    t1 = time.perf_counter()
    steady = (n - 1) / (t1 - t_first) if n > 1 else 0.0
    mbs = steady * dec.frame_bytes / 1e6
    print('decode-bench: %s' % info.describe())
    print('decode-bench: out %dx%d nv12 (%.1f MB/frame), %d frames in %.2f s, first frame after %.2f s'
          % (dec.out_w, dec.out_h, dec.frame_bytes / 1e6, n, t1 - t0, (t_first or t1) - t0))
    print('decode-bench: decoded %.1f fps, pipe %.0f MB/s, hwaccel: %s'
          % (steady, mbs, '%s: %s' % (dec.hwaccel or 'off', dec.hwaccel_used or '-')))
    return steady, mbs


def encoder_argv(ff, input_args, encoder, fps, mbit, out, keyframe_s=1):
    """The sender's encoder command with the player's rawvideo input instead of a grabber (contract 15)."""
    import eyepiece_pc as epc
    return ([ff, '-hide_banner', '-nostdin', '-loglevel', 'error'] + list(input_args) +
            ['-fps_mode', 'vfr', '-an'] + epc._encoder_args(encoder, fps, mbit, keyframe_s) +
            ['-flush_packets', '1', '-f', 'h264', out])


def p95(values):
    s = sorted(values)
    return s[min(len(s) - 1, int(0.95 * len(s)))] if s else 0.0


def run_to_file(path, out, pose_fn, seconds, fps=50, fov=60.0, predict_ms=0.0, encoder='libx264', mbit=20,
                ffmpeg=None, gpu='discrete', audio=False, keys=False, frame_log_path=None, log=print,
                status_every_s=1.0, view_factory=None, cap_w=d.DEFAULT_CAP_W):
    """Play `path` for `seconds` with head poses from `pose_fn` into the encoder; the H.264 goes to `out`.
    Returns a dict: frames, capture_us, frame_log, rc, stderr, status, render_p95, budget_p95, renderer."""
    from vr360.player import Player360
    ff = ffmpeg or find_ffmpeg()
    player = Player360(path, fps, fov, predict_ms, pose_fn, log, ffmpeg=ff, gpu=gpu, audio=audio,
                       frame_log_path=frame_log_path, view_factory=view_factory, cap_w=cap_w)
    cmd = encoder_argv(ff, player.input_args(), encoder, fps, mbit, out)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = []
    drain = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    drain.start()
    status = ''      # a TracePose starts its clock on the first call, from the render thread
    try:
        player.start(proc.stdin, keys=keys)
        t0 = time.monotonic()
        next_status = t0 + status_every_s
        while time.monotonic() - t0 < seconds and player.alive and not player.quit_requested.is_set():
            time.sleep(0.01)
            if time.monotonic() >= next_status:
                status = player.status_line()
                log(status)
                next_status += status_every_s
        status = player.status_line()
    finally:
        player.stop()
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            rc = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
        drain.join(timeout=5)
    n = player.frames_written
    caps = [player.capture_time(i) for i in range(max(0, n - 4000), n)]
    return {'frames': n, 'capture_us': caps, 'frame_log': list(player.frame_log), 'rc': rc,
            'stderr': b''.join(e or b'' for e in err).decode('utf-8', 'replace'), 'status': status,
            'render_p95': p95(player._render_ms), 'budget_p95': p95(player.budget_ms),
            'renderer': player.renderer, 'error': player.error, 'player': player}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--make-test-clip', metavar='OUT')
    ap.add_argument('--size', default='3840x1920')
    ap.add_argument('--seconds', type=float, default=None)
    ap.add_argument('--fps', type=int, default=None)
    ap.add_argument('--codec', choices=('h264', 'hevc'), default='h264')
    ap.add_argument('--decode-bench', metavar='FILE')
    ap.add_argument('--cap', type=int, default=d.DEFAULT_CAP_W)
    ap.add_argument('--hwaccel', default='pick')
    ap.add_argument('--make-sweep-trace', metavar='OUT')
    ap.add_argument('--play', metavar='FILE')
    ap.add_argument('--out', metavar='OUT.h264')
    ap.add_argument('--pose-trace', metavar='TRACE.json')
    ap.add_argument('--fov', type=float, default=60.0)
    ap.add_argument('--predict-ms', type=float, default=0.0)
    ap.add_argument('--encoder', default='libx264')
    ap.add_argument('--mbit', type=int, default=20)
    ap.add_argument('--frame-log', metavar='FRAMES.csv')
    ap.add_argument('--gpu', choices=('discrete', 'default'), default='discrete')
    ap.add_argument('--audio', action='store_true')
    ap.add_argument('--keys', action='store_true')
    a = ap.parse_args(argv)
    if a.make_sweep_trace:
        import json
        pts = tr.sweep_points(seconds=a.seconds or 4.0)
        with open(a.make_sweep_trace, 'w', encoding='utf-8') as f:
            json.dump({'rate_hz': 100, 'points': [list(p) for p in pts]}, f)
        print('sweep trace: %s (%d points, %.1f s)' % (a.make_sweep_trace, len(pts), pts[-1][0]))
        return 0
    ff = find_ffmpeg()
    if a.make_test_clip:
        w, h = (int(v) for v in a.size.lower().split('x'))
        t = time.perf_counter()
        clipgen.make_clip(ff, a.make_test_clip, w, h, int(a.seconds or 6), a.fps or 30, a.codec)
        print('test clip: %s (%dx%d %s, %.1f s to make)' % (a.make_test_clip, w, h, a.codec, time.perf_counter() - t))
    elif a.decode_bench:
        decode_bench(ff, a.decode_bench, a.cap, a.seconds or 10, a.hwaccel)
    elif a.play:
        if not a.out:
            ap.error('--play needs --out')
        if a.pose_trace:
            pts, rate = tr.load_trace(a.pose_trace)
        else:
            pts, rate = tr.sweep_points(), 100.0
        pose = tr.TracePose(pts, rate)
        try:
            r = run_to_file(a.play, a.out, pose, a.seconds or pose.duration + 0.5, a.fps or 50, a.fov,
                            a.predict_ms, a.encoder, a.mbit, ff, a.gpu, a.audio, a.keys, a.frame_log,
                            cap_w=a.cap)
        except d.Refused as e:
            print(str(e))
            return 3
        print('play: %d frames -> %s, encoder rc %d, GL_RENDERER %s' % (r['frames'], a.out, r['rc'], r['renderer']))
        print('play: render p95 %.2f ms, pose -> encoder input p95 %.2f ms' % (r['render_p95'], r['budget_p95']))
        if r['stderr'].strip():
            print('play: encoder stderr: %s' % r['stderr'].strip()[-400:])
        if r['error'] is not None:
            print('play: player error: %s' % r['error'])
            return 1
        return 0 if r['rc'] == 0 else 1
    else:
        ap.print_help()
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
