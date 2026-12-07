"""Latency probe for Shramko Goggles Link (no camera): segment A (screen -> send) and, with a receiver
that reports EP_FRAME, B (send -> receive) and C (receive -> display push).

It runs the product's own capture+encode command (eyepiece_pc.encoder_command, never its own ffmpeg
flags), the product's access-unit splitter and wire protocol. A marker strip is drawn in a top-most
window; the sent stream is written to a file and decoded after the run, so the decoder never loads the
machine while measuring. pts = QPC microseconds. EP_PING once per 50 ms for the clock fit.

  python -X utf8 tools/latprobe/latprobe.py --target fake --seconds 20
  python -X utf8 tools/latprobe/latprobe.py --target fake --seconds 20 --max-p95 40   # gate G9, exit 1 above
  python -X utf8 tools/latprobe/latprobe.py --analyze <run dir>

Needs a desktop session and a GPU (ddagrab). Library: measure(pipeline, seconds, target) returns the result
dict (res['A']['p95'] ...). The pipeline is a capture_base.Pipeline or the arguments gpu_path/owner_scale/framing (CLI: --gpu-path,
--owner-scale, --framing). `--target goggles --seconds 60` hands over to run_goggles.py (lock, launcher
probe mode `shramko_goggles_link.py --latprobe N --latprobe-dir DIR`, contract 14); no own forward or socket.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import csv
import ctypes
import json
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import _lp_paths  # noqa: F401
import ep_protocol as ep
from analyze import analyze_run, summary_line
from annexb import AccessUnitSplitter, is_idr
from fake_receiver import FakeBridge, qpc_us
from marker import CELL, NCELL, cell_centres, run_marker, set_dpi_aware

NO_WINDOW = 0x08000000 if sys.platform == 'win32' else 0
RUNS = _lp_paths.HERE / 'runs'


def screen_size():
    u = ctypes.windll.user32
    return u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def product_pipeline(ffmpeg, fps=100, mbit=40.0, keyframe_seconds=1.0, encoder='h264_nvenc',
                     capture='ddagrab', display=0, gpu_path=False, owner_scale='', framing='annexb',
                     stamp_epoch=0, pipeline=None):
    """The command the product builds for this pipeline: eyepiece_pc.encoder_command called with the
    same arguments, never own flags. `pipeline` is a contract-6 capture_base.Pipeline (its capture,
    encoder, monitor, scale and framing replace the matching arguments); else the arguments
    gpu_path, owner_scale, framing (and the stamp_epoch the session uses for flv) are handed on."""
    import eyepiece_pc
    if pipeline is not None:
        capture, encoder, display = pipeline.capture, pipeline.encoder, pipeline.monitor
        gpu_path, owner_scale, framing = pipeline.gpu_path, pipeline.owner_scale, pipeline.framing
    return eyepiece_pc.encoder_command(ffmpeg, 'desktop', fps, mbit, display, keyframe_seconds,
                                       encoder=encoder, capture=capture, gpu_path=gpu_path,
                                       owner_scale=owner_scale, framing=framing, stamp_epoch=stamp_epoch)


def session_epoch():
    """The Unix second the flv capture stamp counts from, chosen as the session does."""
    return int(time.time()) - 100000


def decode_command(ffmpeg, geom):
    cw, ch = geom['crop']
    px, py = geom['pad']
    return [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-flags', 'low_delay',
            '-f', 'h264', '-i', 'pipe:0', '-vf', 'crop=%d:%d:%d:%d,format=gray' % (cw, ch, px, py),
            '-fps_mode', 'passthrough', '-f', 'rawvideo', 'pipe:1']


def decode_markers(h264_path, ffmpeg, geom, err_path):
    """Read the counter of every picture of the sent stream. Returns [(k, white, black)]."""
    from marker import read_counter
    cw, ch = geom['crop']
    scale = geom['scale']
    xs = cell_centres(scale)
    cy = ch // 2
    n = cw * ch
    out = []
    with open(h264_path, 'rb') as fin, open(err_path, 'wb') as ferr:
        p = subprocess.Popen(decode_command(ffmpeg, geom), stdin=fin, stdout=subprocess.PIPE, stderr=ferr,
                             creationflags=NO_WINDOW)
        while True:
            buf = p.stdout.read(n)
            if not buf or len(buf) < n:
                break
            row = buf[cy * cw:(cy + 1) * cw]
            out.append(read_counter([row[x] for x in xs]))
        p.wait()
    return out


def _dump(out, name, header, rows):
    with open(out / name, 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def measure(pipeline, seconds, target='fake', fps=100, ffmpeg=None, out_dir=None, width=None, height=None,
            port=None, keep_h264=False, log=print, framing='annexb', stamp_epoch=0, encoder='h264_nvenc'):
    """Run one probe and return the result dict of analyze (res['A']['p95'], res['run_dir'], ...).

    pipeline: argv list, a callable returning it, or a capture_base.Pipeline (built with
    product_pipeline; its framing is used). For an argv list built with framing='flv' pass the same
    framing, stamp_epoch and encoder here: the stream is then read with the product's flvdemux and
    the wire pts is the capture time, as in the session. target: 'fake' (own loopback receiver) or a
    FakeBridge-like object with .port. Marker window on the main thread: call from the main thread."""
    import eyepiece_pc
    if target not in ('fake',) and not hasattr(target, 'port'):
        raise ValueError('target must be "fake" or an object with .port (goggles: stage 3, launcher probe mode)')
    ff = ffmpeg or eyepiece_pc.find_ffmpeg(None)
    W, H = width or eyepiece_pc.WIDTH, height or eyepiece_pc.HEIGHT
    if hasattr(pipeline, 'framing') and hasattr(pipeline, 'scale'):
        framing, encoder = pipeline.framing, pipeline.encoder
        if framing == 'flv' and not stamp_epoch:
            stamp_epoch = session_epoch()
        cmd = product_pipeline(ff, fps=fps, stamp_epoch=stamp_epoch, pipeline=pipeline)
    else:
        cmd = pipeline() if callable(pipeline) else list(pipeline)
    set_dpi_aware()     # before the first size query: an unaware process sees the scaled screen (bogus 18 s)
    out = Path(out_dir) if out_dir else RUNS / ('run-' + time.strftime('%Y%m%d-%H%M%S') + '-fake')
    out.mkdir(parents=True, exist_ok=True)
    sw, sh = screen_size()
    s = min(W / sw, H / sh)
    px, py = int((W - sw * s) / 2), int((H - sh * s) / 2)
    geom = dict(screen=[sw, sh], scale=s, pad=[px, py],
                crop=[int(NCELL * CELL * s) // 2 * 2, int(CELL * s) // 2 * 2])
    (out / 'meta.json').write_text(json.dumps(dict(args=dict(target=str(target), seconds=seconds, fps=fps, framing=framing),
                                                   geom=geom, enc_cmd=cmd, python=sys.version),
                                              indent=1, default=str))
    fake = FakeBridge() if target == 'fake' else target
    if target == 'fake':
        fake.start()
    sock = socket.create_connection(('127.0.0.1', port or fake.port), timeout=10)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(None)
    sock.sendall(ep.stream_msg(W, H, fps))

    presents, sends, frames, pongs = [], [], [], []
    send_of = {}      # wire pts -> send time (the key analyze joins on)
    stop = threading.Event()

    def reader():
        rd = ep.Reader()
        sock.settimeout(0.5)
        while not stop.is_set():
            try:
                d = sock.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                break
            if not d:
                break
            t_arr = qpc_us()
            for t, _f, p in rd.feed(d):
                if t == ep.EP_PONG:
                    t_pc, t_dev = struct.unpack('<QQ', p[:16])
                    pongs.append((t_pc, t_dev, t_arr))
                elif t == ep.EP_FRAME:
                    f = ep.parse_frame(p)
                    f['pts'] = send_of.pop(f['pts'], f['pts'])
                    frames.append((f['pts'], f['t_recv'], f['t_shown'], f['decode_us'], f['convert_us'],
                                   f['queue_depth'], f['dropped'], t_arr))
                elif t == ep.EP_LOG:
                    with open(out / 'goggles-log.txt', 'a', encoding='utf-8') as fh:
                        fh.write(p.decode('utf-8', 'replace').rstrip() + '\n')
        stop.set()

    threading.Thread(target=reader, daemon=True).start()
    h264_path = out / 'sent.h264'
    dfile = open(h264_path, 'wb')

    def sender():
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=open(out / 'enc-stderr.txt', 'wb'),
                                bufsize=0, creationflags=NO_WINDOW)
        flv = framing == 'flv'
        if flv:
            from eyepiece_pc import CaptureClock, STAMPED_ENCODERS
            from flvdemux import FlvDemuxer
            demux = FlvDemuxer()
            clock = CaptureClock(epoch=stamp_epoch if encoder in STAMPED_ENCODERS else None)
        else:
            sp = AccessUnitSplitter()
        t_end = time.monotonic() + seconds
        last_ping = 0
        i = 0
        try:
            while not stop.is_set() and time.monotonic() < t_end:
                chunk = proc.stdout.read(1 << 16)
                if not chunk:
                    break
                if flv:
                    aus = [(au, key, ts) for au, key, ts in demux.feed_timed(chunk)]
                else:
                    aus = [(au, is_idr(au), None) for au in sp.feed(chunk)]
                for au, key, ts in aus:
                    pts = qpc_us()
                    wire = pts
                    if ts is not None:
                        cap, _age = clock.capture(ts)
                        if clock.trusted:
                            wire = int(cap * 1e6)
                    send_of[wire] = pts
                    sock.sendall(ep.video_msg(au, wire, key))
                    sends.append((i, pts, wire, len(au), int(key)))
                    dfile.write(bytes(au))
                    i += 1
                    if pts - last_ping > 50_000:
                        sock.sendall(ep.ping_msg(qpc_us()))
                        last_ping = pts
        except OSError as e:
            (out / 'send-error.txt').write_text(str(e))
        finally:
            proc.kill()
            time.sleep(1.0)       # let the last FRAMEs arrive
            stop.set()

    st = threading.Thread(target=sender, daemon=True)
    st.start()
    run_marker(stop, presents)    # main thread (Tk) until stop
    st.join(5)
    dfile.close()
    decoded = decode_markers(h264_path, ff, geom, out / 'dec-stderr.txt')
    if not keep_h264:
        h264_path.unlink()
    try:
        sock.close()
    except OSError:
        pass
    if target == 'fake':
        fake.close()
    _dump(out, 'presents.csv', ['k', 't_before_flush', 't_present'], presents)
    _dump(out, 'sends.csv', ['i', 'pts', 't_read', 'bytes', 'key'], sends)
    _dump(out, 'frames.csv', ['pts', 't_recv', 't_shown', 'decode_us', 'convert_us', 'queue_depth',
                              'dropped', 't_pc_arrival'], frames)
    _dump(out, 'pongs.csv', ['t_pc', 't_dev', 't_pc_recv'], pongs)
    _dump(out, 'decoded.csv', ['i', 'k', 'white', 'black'], [(i,) + d for i, d in enumerate(decoded)])
    res, text = analyze_run(out, fps=fps)
    res['run_dir'] = str(out)
    res['text'] = text
    log(text)
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--target', choices=['fake', 'goggles'], default='fake',
                   help='fake = own loopback receiver; goggles = run_goggles.py: waits for free goggles, '
                        'takes the lock, drives the launcher probe mode (contract 14), never connects itself')
    p.add_argument('--seconds', type=float, default=20)
    p.add_argument('--fps', type=int, default=100)
    p.add_argument('--mbit', type=float, default=40.0)
    p.add_argument('--keyframe-seconds', type=float, default=1.0)
    p.add_argument('--encoder', default='h264_nvenc')
    p.add_argument('--capture', default='ddagrab')
    p.add_argument('--display', type=int, default=0)
    p.add_argument('--gpu-path', action='store_true', help='scale and encode on the GPU that owns the screen')
    p.add_argument('--owner-scale', default='', choices=['', 'intel', 'nvidia', 'amd'],
                   help='the screen owner scales, 1080p nv12 is downloaded')
    p.add_argument('--framing', default='annexb', choices=['annexb', 'flv'])
    p.add_argument('--ffmpeg', default=None)
    p.add_argument('--analyze', default=None, metavar='RUN_DIR', help='recompute the summary of a run dir')
    p.add_argument('--keep-h264', action='store_true')
    p.add_argument('--max-p95', type=float, default=None, metavar='MS',
                   help='exit 1 when segment A p95 is above this (gate form)')
    a = p.parse_args(argv)
    set_dpi_aware()
    if a.target == 'goggles' and not a.analyze:
        import run_goggles
        rc, res = run_goggles.GogglesProbe(a.seconds).run()
        if rc or res is None:
            return 1
        print('latprobe: ' + summary_line(res))
        return 0
    if a.analyze:
        res, text = analyze_run(a.analyze)
        print(text)
    else:
        import eyepiece_pc
        ff = eyepiece_pc.find_ffmpeg(a.ffmpeg)
        epoch = session_epoch() if a.framing == 'flv' else 0
        pipe = product_pipeline(ff, a.fps, a.mbit, a.keyframe_seconds, a.encoder, a.capture, a.display,
                                gpu_path=a.gpu_path, owner_scale=a.owner_scale, framing=a.framing,
                                stamp_epoch=epoch)
        res = measure(pipe, a.seconds, a.target, fps=a.fps, ffmpeg=ff, keep_h264=a.keep_h264,
                      framing=a.framing, stamp_epoch=epoch, encoder=a.encoder)
    line = summary_line(res)
    print('latprobe: ' + line)
    if a.max_p95 is not None:
        p95 = res['A']['p95']
        if not p95 == p95 or p95 > a.max_p95:    # nan counts as a failure
            print('latprobe: FAIL A p95 %.1f ms > limit %.1f ms' % (p95, a.max_p95))
            return 1
        print('latprobe: PASS A p95 %.1f ms <= limit %.1f ms' % (p95, a.max_p95))
    return 0


if __name__ == '__main__':
    sys.exit(main())
