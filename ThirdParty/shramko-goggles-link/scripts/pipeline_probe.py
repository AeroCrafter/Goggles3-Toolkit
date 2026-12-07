"""Pipeline probe (t2-a stage 1): run ONE sender pipeline for N seconds with -debug_ts and say where the time goes.

It starts ffmpeg only (never the launcher, never a device). It prints, to the console, one summary line and writes
the full report next to it. Per stage of ffmpeg's own `latency(...)` breakdown it gives p50/p95: demux-decode,
decode-filter, filter, filter-encode. A stage with no samples is "no stage data", never a p95 and never "no queue".
It also gives the AU rate on stdout, stderr bytes, CPU cores per frame and the GPU temperature (once a second).

  python scripts/pipeline_probe.py --seconds 10 --encoder h264_nvenc --capture ddagrab --out probe.txt
  python scripts/pipeline_probe.py --seconds 10 --out probe.txt -- ffmpeg -f lavfi -i ... (own command)

Exit code: 0 ok, 1 the stage lines expected for the command shape are absent (or the pipeline made no output),
2 bad arguments.
"""
import argparse
import os
import re
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGES = ('demux-decode', 'decode-filter', 'filter', 'filter-encode', 'encode')
NO_DATA = 'no stage data'

_LAT = re.compile(r'latency\(([^)]*)\)')
_ITEM = re.compile(r'([a-z]+(?:-[a-z]+)?)[: ]\s*([0-9.]+)ms')


def parse_debug_ts(text):
    """{stage: [ms, ...]} from the `latency(...)` fields of -debug_ts muxer lines. `total` is kept as 'total'."""
    out = {}
    for line in text.splitlines():
        m = _LAT.search(line)
        if not m:
            continue
        for name, val in _ITEM.findall(m.group(1)):
            try:
                out.setdefault(name, []).append(float(val))
            except ValueError:
                pass
    return out


def percentile(values, q):
    s = sorted(values)
    return s[min(len(s) - 1, max(0, int(round(q / 100.0 * len(s) + 0.4999999) - 1)))]


def summarize(stages):
    """{stage: 'p50 X p95 Y ms (n)' or 'no stage data'} for every known stage and 'total'."""
    res = {}
    for name in ('total',) + STAGES:
        v = stages.get(name)
        if not v:
            res[name] = NO_DATA
        else:
            res[name] = 'p50 %.1f p95 %.1f ms (n=%d)' % (percentile(v, 50), percentile(v, 95), len(v))
    return res


def expected_stages(cmd):
    """Groups of stage names; each group needs at least one member present. By command shape:
    an input (-i: lavfi, gdigrab, ...) is a demuxer -> demux-decode, decode-filter; no input (source filter in
    one -filter_complex graph) -> filter-encode or encode only: measured (t2-a stage 2), ffmpeg starts the
    latency clock of a source-filter frame at the graph output, so it never prints `filter` there and the
    capture->filter time of that shape is not in -debug_ts at all (latprobe A covers it)."""
    if '-i' in cmd:
        return [('demux-decode',), ('decode-filter',)]
    return [('filter-encode', 'encode')]


def missing_stages(stages, cmd):
    return ['/'.join(g) for g in expected_stages(cmd) if not any(stages.get(n) for n in g)]


def gpu_temp():
    """GPU temperature in C: t2-b's gpu_probe.gpu_temps() when importable, else nvidia-smi; None if neither."""
    try:
        sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
        import gpu_probe  # type: ignore
        t = gpu_probe.gpu_temps()
        if isinstance(t, dict):
            t = list(t.values())
        if t:
            return float(max(t))
    except Exception:
        pass
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=temperature.gpu', '--format=csv,noheader'],
                             capture_output=True, text=True, timeout=3).stdout.split()
        return float(out[0]) if out else None
    except Exception:
        return None


def run_command(cmd, seconds, sample_temp=True):
    """Run cmd for `seconds`, return dict(stderr, au, stdout_bytes, cpu_s, temps)."""
    cmd = list(cmd)
    cmd = [('info' if c == 'error' else c) for c in cmd]
    if '-debug_ts' not in cmd and 'ffmpeg' in os.path.basename(cmd[0]).lower():
        cmd.insert(1, '-debug_ts')
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                         creationflags=0x08000000 if os.name == 'nt' else 0)
    err = []
    out = {'bytes': 0, 'au': 0, 'tail': b''}

    def drain_out():
        while True:
            d = p.stdout.read(1 << 16)
            if not d:
                break
            out['bytes'] += len(d)
            buf = out['tail'] + d
            out['au'] += buf.count(b'\x00\x00\x00\x01\x09')
            out['tail'] = buf[-4:]

    def drain_err():
        while True:
            d = p.stderr.read(1 << 16)
            if not d:
                break
            err.append(d)

    threads = [threading.Thread(target=drain_out, daemon=True), threading.Thread(target=drain_err, daemon=True)]
    for t in threads:
        t.start()
    temps = []
    cpu_s = None
    t_end = time.perf_counter() + seconds
    try:
        import psutil
        ps = psutil.Process(p.pid)
    except Exception:
        ps = None
    while time.perf_counter() < t_end and p.poll() is None:
        if sample_temp:
            v = gpu_temp()
            if v is not None:
                temps.append(v)
        time.sleep(max(0.0, min(1.0, t_end - time.perf_counter())))
    if ps is not None:
        try:
            ct = ps.cpu_times()
            cpu_s = ct.user + ct.system
        except Exception:
            pass
    if p.poll() is None:
        p.kill()
    p.wait(5)
    for t in threads:
        t.join(3)
    return {'stderr': b''.join(err).decode('utf-8', 'replace'), 'au': out['au'], 'bytes': out['bytes'],
            'cpu_s': cpu_s, 'temps': temps}


def report(cmd, seconds, res):
    """(summary line, full text, exit code)."""
    stages = parse_debug_ts(res['stderr'])
    summ = summarize(stages)
    missing = missing_stages(stages, cmd)
    au = res['au']
    cpu = res['cpu_s']
    per_frame = ('%.1f ms' % (cpu / au * 1000)) if (cpu is not None and au) else 'n/a'
    cores = ('%.2f' % (cpu / seconds)) if cpu is not None else 'n/a'
    temps = res['temps']
    temp = ('%.0f..%.0f C' % (min(temps), max(temps))) if temps else 'n/a'
    lines = ['command: ' + ' '.join(cmd), 'seconds: %g' % seconds,
             'AU: %d (%.1f/s), stdout bytes: %d, stderr bytes: %d' % (au, au / seconds, res['bytes'],
                                                                      len(res['stderr'].encode('utf-8'))),
             'CPU: %s cores, %s per frame' % (cores, per_frame), 'GPU temp: %s' % temp]
    for name in ('total',) + STAGES:
        lines.append('%-14s %s' % (name, summ[name]))
    if '-i' not in cmd:
        lines.append('capture->filter: not measured by ffmpeg for a source filter graph (use latprobe A)')
    if missing:
        lines.append('MISSING expected stages: ' + ', '.join(missing))
    code = 1 if (missing or not au) else 0
    dec = summ['decode-filter']
    short = 'AU %.1f/s, decode-filter %s, filter-encode %s, CPU %s cores, GPU %s%s' % (
        au / seconds, dec, summ['filter-encode'], cores, temp, ' [MISSING: %s]' % ', '.join(missing) if missing else '')
    return short, '\n'.join(lines) + '\n', code


def product_command(a):
    sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
    import eyepiece_pc
    ff = eyepiece_pc.find_ffmpeg(None)
    return eyepiece_pc.encoder_command(ff, 'desktop', a.fps, a.mbit, a.display, 1, encoder=a.encoder,
                                       capture=a.capture)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    own = []
    if '--' in argv:
        i = argv.index('--')
        argv, own = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seconds', type=float, default=10)
    ap.add_argument('--out', default='pipeline_probe.txt')
    ap.add_argument('--encoder', default='h264_nvenc')
    ap.add_argument('--capture', default='ddagrab')
    ap.add_argument('--fps', type=int, default=100)
    ap.add_argument('--mbit', type=int, default=40)
    ap.add_argument('--display', type=int, default=0)
    a = ap.parse_args(argv)
    if a.seconds <= 0:
        print('--seconds must be > 0', file=sys.stderr)
        return 2
    cmd = own or product_command(a)
    res = run_command(cmd, a.seconds)
    short, text, code = report(cmd, a.seconds, res)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write(text)
        f.write('\n--- stderr tail ---\n' + res['stderr'][-4000:])
    print(short)
    return code


if __name__ == '__main__':
    sys.exit(main())
