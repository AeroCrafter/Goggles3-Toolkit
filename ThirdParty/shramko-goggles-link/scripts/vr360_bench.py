"""Bench of the 360 GPU view renderer (dev tool, no goggles, no adb, no USB).

Runs the real `vr360.gl_view.GLView` on the default GL adapter at the encoder rate (default 100 Hz):
a pose thread publishes a yaw sweep at 100 Hz (as `reader_loop` does with `stats['pose']`), the render loop
takes the newest pose every tick, uploads a new source frame at the source rate (3840x1920 NV12, 30 fps),
renders 1920x1080 NV12 and reads it back into one reused buffer, then writes it into a real ffmpeg encoder
stdin with the product's `_encoder_args` (the "encode handoff"; `--encoder none` skips it).

Prints GL_RENDERER, p50/p95 per step and the PC-side budget line of the owner latency requirement:
  pose age + upload + render + readback + handoff <= 15 ms p95   (lane file, "Owner requirement")
Pose age here is the sampling age only (newest pose at render time, poses at 100 Hz); USB transit and
reader_loop time are not in it (not measurable without goggles).
`--v360` also times ffmpeg's own `v360` filter on one 8K equirect frame (the rejected alternative).

Usage: python -X utf8 scripts/vr360_bench.py [--frames 1000] [--hz 100] [--encoder h264_nvenc|libx264|none]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

from vr360 import gl_view  # noqa: E402

RENDER_P95_MS = 6.0
BUDGET_P95_MS = 15.0


def pct(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))] if s else float('nan')


def source_frames(w, h):
    """Two different NV12 frames (vertical stripes, shifted), so every upload really changes the texture."""
    out = []
    for shift in (0, 37):
        row = bytes(16 + ((x + shift) // 16 * 7) % 220 for x in range(w))
        uv_row = bytes(((x // 2 + shift) * 3) % 256 for x in range(w))
        out.append(row * h + uv_row * (h // 2))
    return out


class PoseFeed(threading.Thread):
    """Publishes (pose, monotonic time) at `hz`, a +-90 deg yaw sweep with some pitch."""

    def __init__(self, hz=100.0):
        super().__init__(daemon=True)
        self.dt = 1.0 / hz
        self.lock = threading.Lock()
        self.latest = ((0.0, 0.0, 0.0), time.monotonic())
        self.stop = threading.Event()
        self.fresh = threading.Event()   # set on every new pose (render-on-pose mode)

    def run(self):
        t0 = time.monotonic()
        nxt = t0
        while not self.stop.is_set():
            now = time.monotonic()
            ph = (now - t0) % 4.0
            yaw = -90.0 + 180.0 * (ph / 2.0 if ph < 2.0 else (4.0 - ph) / 2.0)
            with self.lock:
                self.latest = ((yaw, 10.0 * (ph - 2.0) / 2.0, 0.0), now)
            self.fresh.set()
            nxt += self.dt
            time.sleep(max(0.0, nxt - time.monotonic()))

    def get(self):
        with self.lock:
            return self.latest


def gpu_temp():
    """NVIDIA GPU temperature in C via nvidia-smi, None when not available (best effort, for the record)."""
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=temperature.gpu', '--format=csv,noheader'],
                             capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        return int(out[0]) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def encoder_proc(ffmpeg, encoder, hz, w, h):
    import eyepiece_pc
    enc = eyepiece_pc._encoder_args(encoder, int(hz), 20, 1)
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'nv12',
           '-video_size', '%dx%d' % (w, h), '-framerate', str(int(hz)), '-i', 'pipe:0'] + enc + ['-f', 'h264',
                                                                                              'pipe:1']
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def bench(args):
    gpu_temp_start = gpu_temp()
    view = gl_view.GLView(gpu=args.gpu)
    sw, sh = args.src
    frames = source_frames(sw, sh)
    feed = PoseFeed(args.pose_hz)
    feed.start()
    proc = None
    if args.encoder != 'none':
        import eyepiece_pc
        proc = encoder_proc(eyepiece_pc.find_ffmpeg(), args.encoder, args.hz, view.width, view.height)
    buf = view.new_buffer()
    view.upload_nv12(frames[0], sw, sh)
    rec = {k: [] for k in ('age', 'upload', 'render', 'readback', 'rr', 'handoff', 'budget', 'late')}
    period = 1.0 / args.hz
    src_period = 1.0 / args.src_fps
    t_start = time.perf_counter()
    next_tick = t_start
    next_src = t_start + src_period
    n_src = 0
    warm = 20
    try:
        for i in range(args.frames + warm):
            if args.on_pose:
                # render as soon as a pose arrives (the clock is the pose stream, ~100 Hz)
                feed.fresh.wait(0.05)
                feed.fresh.clear()
                next_tick = time.perf_counter()
            else:
                now = time.perf_counter()
                if now < next_tick:
                    time.sleep(next_tick - now)
            t0 = time.perf_counter()
            rec['late'].append((t0 - next_tick) * 1000.0)
            next_tick += period
            up = 0.0
            if t0 >= next_src:
                n_src += 1
                view.upload_nv12(frames[n_src % 2], sw, sh)
                next_src += src_period
                up = (time.perf_counter() - t0) * 1000.0
            pose, pose_t = feed.get()
            age = (time.monotonic() - pose_t) * 1000.0
            t1 = time.perf_counter()
            view.render(pose, args.fov)
            t2 = time.perf_counter()
            view.read_into(buf)
            t3 = time.perf_counter()
            if proc is not None:
                proc.stdin.write(buf)
            t4 = time.perf_counter()
            if i < warm:
                rec = {k: [] for k in rec}
                continue
            r, rb, ho = (t2 - t1) * 1000.0, (t3 - t2) * 1000.0, (t4 - t3) * 1000.0
            rec['age'].append(age)
            rec['upload'].append(up)
            rec['render'].append(r)
            rec['readback'].append(rb)
            rec['rr'].append(r + rb)
            rec['handoff'].append(ho)
            rec['budget'].append(age + up + r + rb + ho)
        wall = time.perf_counter() - t_start
    finally:
        feed.stop.set()
        enc_err = ''
        if proc is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                enc_err = proc.stderr.read().decode('utf-8', 'replace').strip()[-300:]
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        renderer = view.renderer
        view.release()
    res = {'gl_renderer': renderer, 'gpu': args.gpu, 'rtx_temp_c': [gpu_temp_start, gpu_temp()],
           'on_pose': args.on_pose, 'frames': args.frames, 'hz': args.hz, 'src': '%dx%d' % (sw, sh),
           'src_fps': args.src_fps, 'encoder': args.encoder, 'wall_s': round(wall, 2),
           'out_fps': round((args.frames + warm) / wall, 1), 'encoder_stderr': enc_err}
    for k, xs in rec.items():
        res[k] = {'p50': round(pct(xs, 50), 2), 'p95': round(pct(xs, 95), 2), 'max': round(max(xs), 2)}
    ups = [u for u in rec['upload'] if u > 0]
    res['upload_only_when_new'] = {'n': len(ups), 'p50': round(pct(ups, 50), 2), 'p95': round(pct(ups, 95), 2)}
    return res


def v360_numbers(ffmpeg):
    """Command list of ffmpeg's v360 filter and the time of one 8K equirect -> 1920x1080 remap."""
    h = subprocess.run([ffmpeg, '-hide_banner', '-h', 'filter=v360'], capture_output=True, text=True,
                       timeout=30).stdout
    # option lines: "   yaw    <float>    ..FV.....T. set yaw rotation"; T in the flags = runtime command
    flags = sorted({ln.split()[0] for ln in h.splitlines() if re.match(r'\s+\S+\s+<\w+>\s+[.\w]{11}\s', ln)
                    and 'T' in ln.split()[2]})
    res = {'v360_runtime_commands': flags}
    src = 'testsrc2=s=7680x3840:r=1'
    times = {}
    for name, vf in (('no_filter', 'null'),
                     ('v360', 'v360=e:flat:yaw=30:pitch=-5:h_fov=60:v_fov=35.4:w=1920:h=1080')):
        t0 = time.perf_counter()
        p = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-f', 'lavfi', '-i', src, '-frames:v', '1',
                            '-vf', vf, '-f', 'null', '-'], capture_output=True, text=True, timeout=300)
        times[name] = round((time.perf_counter() - t0) * 1000.0, 1)
        if p.returncode != 0:
            times[name + '_error'] = p.stderr.strip()[-200:]
    times['v360_remap_one_8k_frame_ms'] = round(times['v360'] - times['no_filter'], 1)
    res.update(times)
    has_zmq = subprocess.run([ffmpeg, '-hide_banner', '-filters'], capture_output=True, text=True,
                             timeout=30).stdout
    res['zmq_filter'] = bool(re.search(r'\szmq\s', has_zmq))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--frames', type=int, default=1000)
    ap.add_argument('--hz', type=float, default=100.0)
    ap.add_argument('--pose-hz', type=float, default=100.0)
    ap.add_argument('--src', type=lambda s: tuple(int(x) for x in s.lower().split('x')), default=(3840, 1920))
    ap.add_argument('--src-fps', type=float, default=30.0)
    ap.add_argument('--fov', type=float, default=60.0)
    ap.add_argument('--gpu', default=gl_view.GPU_DEFAULT, choices=(gl_view.GPU_DEFAULT, gl_view.GPU_DISCRETE))
    ap.add_argument('--on-pose', action='store_true',
                    help='render on every new pose instead of a fixed --hz clock (smaller pose age)')
    ap.add_argument('--encoder', default='h264_nvenc', help='h264_nvenc | h264_qsv | h264_amf | libx264 | none')
    ap.add_argument('--v360', action='store_true', help='also time ffmpeg v360 on one 8K frame')
    ap.add_argument('--json', help='write the result here')
    args = ap.parse_args(argv)
    try:
        res = bench(args)
    except gl_view.GLUnavailable as e:
        print('SKIP: %s' % e)
        return 2
    if args.v360:
        import eyepiece_pc
        res['v360'] = v360_numbers(eyepiece_pc.find_ffmpeg())
    print('GL_RENDERER: %s (gpu %s; NVIDIA temperature before/after: %s C)'
          % (res['gl_renderer'], res['gpu'], res['rtx_temp_c']))
    print('frames %d at %s (achieved %.1f fps), source %s at %.0f fps, encoder %s'
          % (res['frames'], 'each new pose' if args.on_pose else '%.0f Hz' % res['hz'], res['out_fps'],
             res['src'], res['src_fps'], res['encoder']))
    for k in ('age', 'upload', 'render', 'readback', 'rr', 'handoff', 'budget', 'late'):
        print('  %-9s p50 %6.2f  p95 %6.2f  max %7.2f ms' % (k, res[k]['p50'], res[k]['p95'], res[k]['max']))
    u = res['upload_only_when_new']
    print('  upload of a new source frame: n %d p50 %.2f p95 %.2f ms' % (u['n'], u['p50'], u['p95']))
    ok_r = res['rr']['p95'] < RENDER_P95_MS
    ok_b = res['budget']['p95'] <= BUDGET_P95_MS
    print('%s render+readback p95 %.2f ms (limit < %.0f)' % ('PASS' if ok_r else 'FAIL', res['rr']['p95'],
                                                              RENDER_P95_MS))
    print('%s PC-side budget p95 %.2f ms = pose age + upload + render + readback + handoff (limit <= %.0f)'
          % ('PASS' if ok_b else 'FAIL', res['budget']['p95'], BUDGET_P95_MS))
    if res['encoder_stderr']:
        print('encoder stderr: %s' % res['encoder_stderr'])
    if 'v360' in res:
        print('v360: %s' % json.dumps(res['v360']))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
    return 0 if ok_r and ok_b else 1


if __name__ == '__main__':
    sys.exit(main())
