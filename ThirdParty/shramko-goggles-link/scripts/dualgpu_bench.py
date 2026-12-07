"""R33 dual-GPU table: 90 s per row, idle and under scripts/gpuload.py, three pipelines, output to -f null.

Usage: python -X utf8 scripts/dualgpu_bench.py OUT.json [--seconds 90] [--ffmpeg PATH] [--load-ffmpeg FULL_PATH]
       [--only NAME,...] [--cool-c 75] [--stop-c 90] [--foreign-cpu 25]

Per row: wait until the RTX is below --cool-c, record the CPU load of the whole PC (2 s), count ffmpeg
processes (tasklist) before and after, run the pipeline for --seconds, read nvidia-smi once a second, stop at
--stop-c and mark the row. The pipelines are the sender's own `encoder_command` argv, never the launcher.
A row whose PC CPU load before the run is above --foreign-cpu is marked `foreign` (other agents run tests).
Our own tool: no goggles, no adb, no USB. The load generator needs the "full" ffmpeg build (libplacebo).
"""
import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'eyepiece-pc'))

PIPES = {
    'qsv-zero-copy': dict(encoder='h264_qsv', gpu_path=True, owner_scale=''),
    'nvenc-cpu-path': dict(encoder='h264_nvenc', gpu_path=False, owner_scale=''),
    'owner-scale-nvenc': dict(encoder='h264_nvenc', gpu_path=False, owner_scale='intel'),
}


def smi():
    q = 'temperature.gpu,utilization.gpu,utilization.encoder,clocks.sm'
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=' + q, '--format=csv,noheader,nounits'],
                           capture_output=True, text=True, timeout=5).stdout.strip().splitlines()[0]
        return [int(float(x)) for x in r.split(',')]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _times():
    class FT(ctypes.Structure):
        _fields_ = [('lo', ctypes.c_uint32), ('hi', ctypes.c_uint32)]
    i, k, u = FT(), FT(), FT()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    v = [(x.hi << 32) | x.lo for x in (i, k, u)]
    return v[0], v[1] + v[2]       # idle, busy+idle (kernel includes idle)


def cpu_pct(seconds):
    i0, t0 = _times()
    time.sleep(seconds)
    i1, t1 = _times()
    return round(100.0 * (1 - (i1 - i0) / max(1, t1 - t0)), 1)


def ffmpeg_count():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ffmpeg.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True).stdout
    return out.lower().count('ffmpeg.exe')


def wait_cool(limit, max_s=600):
    t0 = time.time()
    while time.time() - t0 < max_s:
        s = smi()
        if s is None or s[0] < limit:
            return round(time.time() - t0), s[0] if s else None
        time.sleep(5)
    return round(time.time() - t0), None


def build(ff, name, secs):
    import eyepiece_pc as E
    p = PIPES[name]
    c = E.encoder_command(ff, 'desktop', 100, 30, 0, 1, frames=0, encoder=p['encoder'], capture='ddagrab',
                          out='null', gpu_path=p['gpu_path'], owner_scale=p['owner_scale'], framing='annexb')
    c[c.index('-loglevel') + 1] = 'info'
    c[1:1] = ['-benchmark', '-stats']
    k = len(c) - 3                                   # before "-f null -"
    assert c[k:] == ['-f', 'null', '-'], c[-5:]
    c[k:k] = ['-t', str(secs)]
    return c


def run_row(ff, name, secs, load, a):
    row = dict(pipeline=name, load=load)
    waited, t_start = wait_cool(a.cool_c)
    row['cool_wait_s'] = waited
    row['rtx_c_start'] = t_start
    lp = None
    if load:
        lp = subprocess.Popen([sys.executable, '-X', 'utf8', str(HERE / 'gpuload.py'), str(secs + 25),
                               '--ffmpeg', a.load_ffmpeg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(10)                               # load running before the measured run
    row['rtx_c_before_run'] = (smi() or [None])[0]
    row['pc_cpu_before_pct'] = cpu_pct(2)
    row['ffmpeg_before'] = ffmpeg_count()
    cmd = build(ff, name, secs)
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                            errors='replace')
    import threading
    chunks = []
    th = threading.Thread(target=lambda: chunks.append(proc.stderr.read()), daemon=True)
    th.start()
    samples = []
    i0, t_0 = _times()
    stopped = False
    while proc.poll() is None and time.time() - t0 < secs + 20:
        s = smi()
        if s:
            samples.append(s)
            if s[0] >= a.stop_c:
                stopped = True
                break
        time.sleep(1)
    i1, t_1 = _times()
    if proc.poll() is None:
        proc.kill()
    proc.wait()
    th.join(5)
    if lp is not None:
        lp.kill()
        lp.wait()
    err = chunks[0] if chunks else ''
    row['pc_cpu_during_pct'] = round(100.0 * (1 - (i1 - i0) / max(1, t_1 - t_0)), 1)
    row['stopped_at_90c'] = stopped
    row['rc'] = proc.returncode
    frames = re.findall(r'frame=\s*(\d+)', err)
    bench = re.findall(r'bench: utime=([\d.]+)s stime=([\d.]+)s rtime=([\d.]+)s', err)
    if bench and frames:
        u, s_, rt = map(float, bench[-1])
        row['frames'] = int(frames[-1])
        row['rtime_s'] = rt
        row['send_fps'] = round(int(frames[-1]) / rt, 1)
        row['cpu_cores'] = round((u + s_) / rt, 2)
    else:
        row['error'] = ' | '.join(l for l in err.splitlines() if l.strip())[:300]
    if samples:
        row['rtx_c_max'] = max(x[0] for x in samples)
        row['rtx_c_end'] = samples[-1][0]
        row['rtx_load_pct_avg'] = round(sum(x[1] for x in samples) / len(samples))
        row['rtx_enc_pct_avg'] = round(sum(x[2] for x in samples) / len(samples))
        row['rtx_mhz_min'] = min(x[3] for x in samples)
        row['samples'] = len(samples)
    row['ffmpeg_after'] = ffmpeg_count()
    row['wall_s'] = round(time.time() - t0, 1)
    row['foreign'] = row['pc_cpu_before_pct'] > a.foreign_cpu
    return row


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--seconds', type=int, default=90)
    ap.add_argument('--ffmpeg', default='C:/dev/_tools/ffmpeg-1.2.0/ffmpeg.exe')
    ap.add_argument('--load-ffmpeg', default=os.environ.get('GPULOAD_FFMPEG', ''))
    ap.add_argument('--only', default='')
    ap.add_argument('--cool-c', type=int, default=75)
    ap.add_argument('--stop-c', type=int, default=90)
    ap.add_argument('--foreign-cpu', type=float, default=25.0)
    a = ap.parse_args(argv)
    todo = []
    for load in (False, True):
        for name in PIPES:
            if not a.only or ('%s@%s' % (name, 'load' if load else 'idle')) in a.only.split(','):
                todo.append((name, load))
    rows = []
    for name, load in todo:
        r = run_row(a.ffmpeg, name, a.seconds, load, a)
        rows.append(r)
        print(json.dumps(r), flush=True)
        Path(a.out).write_text(json.dumps(rows, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
