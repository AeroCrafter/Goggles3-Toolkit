"""Latency probe on the goggles: drives ONLY the launcher's probe mode (contract 14).

  python -X utf8 tools/latprobe/run_goggles.py --seconds 60 [--lane NAME] [--holder NAME]
  python -X utf8 tools/latprobe/latprobe.py --target goggles --seconds 60     # the same

What it does, in this order:
1. Waits until no product stream is active: the lock file C:/dev/.goggles-lock does not exist AND no
   process holds a TCP connection to 127.0.0.1:42420 (read from the OS connection table, never by
   connecting). It never kills anything; a lock older than 2 h gets one message and is still waited for.
2. Creates the lock as holder (holder, lane, start time; exclusive create, so a racing tool loses).
3. Starts `shramko_goggles_link.py --latprobe N --latprobe-dir <run dir>`: a normal launcher session
   (device-profile gate, consent, health pause, stop hook). The env var GGL_LATPROBE_SESSION carries a
   fresh session id; the launcher writes it with its streaming pid into <run dir>/meta.json.
4. Draws the marker strip while the child runs. After the first EP_FRAME row it checks that the
   session serving 127.0.0.1:42420 is the child it started (meta.json session id and pid, and every
   client of the port inside the child's process tree). Otherwise: exit 1, nothing measured.
5. After the child has exited by itself (its on_stop stopped the bridge and restored stock state):
   writes presents.csv, decodes sent.h264 if the launcher wrote one (segment A), prints A, B, C,
   A+B+C, push intervals and the decode-time histogram (one hump or two: the shared-pts hypothesis).
6. Releases the lock in a finally (only a lock whose text is ours).

The probe never opens an adb forward, never starts the receiver and never connects to 127.0.0.1:42420.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import csv
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

import _lp_paths

LOCK = Path('C:/dev/.goggles-lock')
PORT = 42420
STALE_S = 2 * 3600
SESSION_ENV = 'GGL_LATPROBE_SESSION'
LAUNCHER = _lp_paths.REPO / 'shramko_goggles_link.py'
RUNS = _lp_paths.HERE / 'runs'


class Refused(Exception):
    """The session is not ours or did not start: exit 1, nothing measured."""


def read_lock(path):
    """None when there is no lock, else dict(text, age_s) (age from the start= line, else mtime)."""
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
        mtime = Path(path).stat().st_mtime
    except FileNotFoundError:
        return None
    except OSError as e:
        return dict(text='<unreadable: %s>' % e, start=time.time())
    start = mtime
    for line in text.splitlines():
        if line.startswith('start_epoch='):
            try:
                start = float(line.split('=', 1)[1])
            except ValueError:
                pass
    return dict(text=text.strip(), start=start)


def lock_text(holder, lane, now, session):
    return ('holder=%s\nlane=%s\nstart=%s\nstart_epoch=%.0f\npid=%d\nsession=%s\n'
            % (holder, lane, time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now)), now, os.getpid(), session))


def port_clients(port=PORT):
    """pids of processes with an ESTABLISHED TCP connection TO 127.0.0.1:<port> (the bridge's clients
    through the adb forward). Read from the OS table; the probe never connects itself."""
    import psutil
    pids = set()
    for c in psutil.net_connections(kind='tcp'):
        r = c.raddr
        if r and r.port == port and r.ip in ('127.0.0.1', '::1') and c.status == 'ESTABLISHED':
            pids.add(c.pid)
    return pids


def process_family(pid):
    """pid and all its descendants (the launcher may stream from a child process)."""
    import psutil
    try:
        p = psutil.Process(pid)
        return {pid} | {c.pid for c in p.children(recursive=True)}
    except psutil.Error:
        return set()


class GogglesProbe:
    """One goggles probe. Every outside effect is a method, so the tests replace them with fakes."""

    poll_s = 2.0
    first_frame_timeout_s = 180.0

    def __init__(self, seconds, run_dir=None, lock=LOCK, holder='latprobe', lane='t2-c-latprobe',
                 launcher=LAUNCHER, python=sys.executable, log=print, max_wait_s=None):
        self.seconds = seconds
        self.run_dir = Path(run_dir) if run_dir else RUNS / ('run-' + time.strftime('%Y%m%d-%H%M%S') + '-goggles')
        self.lock = Path(lock)
        self.holder, self.lane = holder, lane
        self.launcher, self.python = Path(launcher), python
        self.log = log
        self.max_wait_s = max_wait_s
        self.session = uuid.uuid4().hex
        self.lock_mine = None

    # --- outside world (replaced in tests) ---
    def now(self):
        return time.time()

    def clock(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def clients(self):
        return port_clients(PORT)

    def family(self, pid):
        return process_family(pid)

    def launcher_cmd(self):
        return [self.python, '-X', 'utf8', str(self.launcher), '--latprobe', '%g' % self.seconds,
                '--latprobe-dir', str(self.run_dir)]

    def spawn(self, cmd, env):
        import subprocess
        # Own console window: the lead answers consent prompts there, and a Ctrl+C meant for the launcher
        # does not also end the probe (which must keep the lock until the launcher has exited).
        flags = getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
        return subprocess.Popen(cmd, env=env, creationflags=flags)

    def draw(self, stop, presents):
        from marker import run_marker
        run_marker(stop, presents)

    def analyze(self, presents):
        return analyze_goggles_run(self.run_dir, presents, log=self.log)

    # --- steps ---
    def wait_free(self):
        """Block until there is no lock and no client on the port. Never kills. False on max_wait_s."""
        t0 = self.clock()
        last = None
        stale_told = False
        while True:
            lk = read_lock(self.lock)
            cl = self.clients()
            if lk is None and not cl:
                return True
            reasons = []
            if lk is not None:
                reasons.append('lock %s held: %s' % (self.lock, lk['text'].replace('\n', ', ')))
                if not stale_told and self.now() - lk['start'] > STALE_S:
                    stale_told = True
                    self.log('run_goggles: the lock is older than 2 h; it may be left over, but it is NOT '
                             'removed: waiting. Remove it by hand only if no live run is going.')
            if cl:
                reasons.append('a stream is active: pid %s connected to 127.0.0.1:%d'
                               % (','.join(str(p) for p in sorted(cl, key=str)), PORT))
            msg = '; '.join(reasons)
            if msg != last:
                self.log('run_goggles: waiting (never kills a stream): ' + msg)
                last = msg
            if self.max_wait_s is not None and self.clock() - t0 > self.max_wait_s:
                self.log('run_goggles: gave up after %.0f s of waiting, nothing measured' % self.max_wait_s)
                return False
            self.sleep(self.poll_s)

    def take_lock(self):
        text = lock_text(self.holder, self.lane, self.now(), self.session)
        try:
            fd = os.open(str(self.lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(text)
        self.lock_mine = text
        self.log('run_goggles: lock taken: ' + text.strip().replace('\n', ', '))
        return True

    def release_lock(self):
        if self.lock_mine is None:
            return
        try:
            if self.lock.read_text(encoding='utf-8') == self.lock_mine:
                self.lock.unlink()
                self.log('run_goggles: lock released')
            else:
                self.log('run_goggles: the lock file is not ours any more; left as it is')
        except FileNotFoundError:
            pass
        finally:
            self.lock_mine = None

    def first_frame(self):
        """True when frames.csv has a data row."""
        try:
            with open(self.run_dir / 'frames.csv', encoding='utf-8') as fh:
                return sum(1 for _ in zip(range(2), fh)) >= 2
        except OSError:
            return False

    def verify(self, child):
        """The session on the port must be the child we started. Raises Refused."""
        if child.poll() is not None:
            raise Refused('the launcher child is not running (exit %s)' % child.poll())
        fam = self.family(child.pid)
        if not fam:
            raise Refused('the launcher child is not running')
        try:
            meta = json.loads((self.run_dir / 'meta.json').read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            raise Refused('run dir has no readable meta.json (%s)' % e) from None
        if not isinstance(meta, dict):
            raise Refused('run dir meta.json is not an object (%s)' % type(meta).__name__)
        if meta.get('session_id') != self.session:
            raise Refused('run dir session id %r is not ours (%s)' % (meta.get('session_id'), self.session))
        if meta.get('pid') not in fam:
            raise Refused('run dir pid %r is not the launcher child %d or its descendant' % (meta.get('pid'), child.pid))
        cl = self.clients()
        if not cl:
            raise Refused('nobody is connected to 127.0.0.1:%d although frames arrive' % PORT)
        foreign = sorted(cl - fam, key=str)
        if foreign:
            raise Refused('a different session is on 127.0.0.1:%d: pid %s, not our launcher %d'
                          % (PORT, ','.join(str(p) for p in foreign), child.pid))

    def watch(self, child, stop, state):
        """Thread: first EP_FRAME, then verify, then wait for the child to end by itself."""
        try:
            t0 = self.clock()
            while not self.first_frame():
                if child.poll() is not None:
                    raise Refused('the launcher exited (code %s) before its first EP_FRAME' % child.poll())
                if self.clock() - t0 > self.first_frame_timeout_s:
                    raise Refused('no EP_FRAME after %.0f s' % self.first_frame_timeout_s)
                self.sleep(0.2)
            self.verify(child)
            self.log('run_goggles: session verified (launcher pid %d, session %s)' % (child.pid, self.session))
        except Refused as e:
            state['refused'] = str(e)
        except BaseException as e:  # noqa: BLE001
            state['error'] = e
        finally:
            stop.set()

    def run(self):
        """Exit code: 0 measured, 1 refused or nothing measured."""
        if not self.wait_free():
            return 1, None
        while not self.take_lock():          # lost a race: somebody took it between the check and us
            if not self.wait_free():
                return 1, None
        self.child = None
        try:
            return self._locked()
        finally:
            # The lock is held for as long as the launcher child lives: its stop hook (adb stop, /vendor
            # back to ro) must never run without it. On every exit path (exception, Ctrl+C, refusal,
            # watcher error) wait for the child, never kill it, and only then release.
            try:
                self.wait_child()
            finally:
                self.release_lock()

    def wait_child(self):
        """Block until the launcher child has exited. Never kills; a Ctrl+C here does not end the wait."""
        child = getattr(self, 'child', None)
        if child is None:
            return
        told = False
        while True:
            try:
                if child.poll() is not None:
                    return
                if not told:
                    told = True
                    self.log('run_goggles: waiting for the launcher (pid %s) to end; the lock stays held '
                             'until it has. It is never killed: stop it with Ctrl+C in the launcher\'s own '
                             'console window so its stop hook runs.' % child.pid)
                child.wait()
            except KeyboardInterrupt:
                told = False      # say it again, keep waiting: the stop hook may still be running

    def _locked(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env[SESSION_ENV] = self.session
        cmd = self.launcher_cmd()
        self.log('run_goggles: starting the launcher probe mode: ' + ' '.join(cmd))
        child = self.child = self.spawn(cmd, env)
        stop, state, presents = threading.Event(), {}, []
        w = threading.Thread(target=self.watch, args=(child, stop, state), daemon=True)
        w.start()
        self.draw(stop, presents)      # until verify ends; the strip stays up while the child streams
        w.join()
        if 'error' in state:
            raise state['error']
        if 'refused' in state:
            self.log('run_goggles: REFUSED: %s. Nothing measured. Waiting for the launcher to end by itself '
                     '(it is never killed; stop it with Ctrl+C in the launcher\'s own console window, not this one, '
                     'so its stop hook runs).'
                     % state['refused'])
            child.wait()
            return 1, None
        stop2 = threading.Event()
        waiter = threading.Thread(target=lambda: (child.wait(), stop2.set()), daemon=True)
        waiter.start()
        more = []
        self.draw(stop2, more)
        waiter.join()
        presents.extend(more)
        self.log('run_goggles: launcher exited with %s' % child.poll())
        return 0, self.analyze(presents)


def decode_histogram(d_ms, bin_ms=2.0, width=40):
    """Text histogram of the decode times and a verdict on the humps (the shared-pts hypothesis)."""
    if not d_ms:
        return 'decode time histogram: n=0'
    nb = int(max(d_ms) // bin_ms) + 1
    counts = [0] * nb
    for v in d_ms:
        counts[int(v // bin_ms)] += 1
    top = max(counts)
    lines = ['decode time histogram (%g ms bins, n=%d):' % (bin_ms, len(d_ms))]
    for i, c in enumerate(counts):
        if c:
            lines.append('  %5.1f-%5.1f ms %6d %s' % (i * bin_ms, (i + 1) * bin_ms, c, '#' * max(1, c * width // top)))
    lines.append('decode time: %s' % hump_verdict(counts))
    return '\n'.join(lines)


def hump_verdict(counts):
    """'one hump' or 'two humps': two local maxima of at least 10 % of all, with a dip below half the
    smaller one between them."""
    n = sum(counts)
    peaks = [i for i, c in enumerate(counts) if c >= 0.1 * n
             and (i == 0 or c >= counts[i - 1]) and (i == len(counts) - 1 or c >= counts[i + 1])]
    for a in range(len(peaks)):
        for b in range(a + 1, len(peaks)):
            lo = min(counts[peaks[a]:peaks[b] + 1])
            if lo < 0.5 * min(counts[peaks[a]], counts[peaks[b]]):
                return 'two humps (peaks at bins %d and %d)' % (peaks[a], peaks[b])
    return 'one hump'


def analyze_goggles_run(run_dir, presents, log=print, ffmpeg=None):
    """Write presents.csv (and decoded.csv from sent.h264 when the launcher wrote it), then analyse."""
    import latprobe
    from analyze import analyze_run
    run_dir = Path(run_dir)
    with open(run_dir / 'presents.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['k', 't_before_flush', 't_present'])
        w.writerows(presents)
    h264 = run_dir / 'sent.h264'
    if h264.exists():
        import eyepiece_pc
        latprobe.set_dpi_aware()
        W, H = eyepiece_pc.WIDTH, eyepiece_pc.HEIGHT
        sw, sh = latprobe.screen_size()
        s = min(W / sw, H / sh)
        geom = dict(screen=[sw, sh], scale=s, pad=[int((W - sw * s) / 2), int((H - sh * s) / 2)],
                    crop=[int(latprobe.NCELL * latprobe.CELL * s) // 2 * 2, int(latprobe.CELL * s) // 2 * 2])
        dec = latprobe.decode_markers(h264, ffmpeg or eyepiece_pc.find_ffmpeg(None), geom, run_dir / 'decode.err')
        latprobe._dump(run_dir, 'decoded.csv', ['i', 'k', 'white', 'black'], [(i,) + d for i, d in enumerate(dec)])
    else:
        log('run_goggles: no sent.h264 in the run dir: segment A (screen -> send) is not measured in this run')
    try:
        fps = json.loads((run_dir / 'meta.json').read_text(encoding='utf-8')).get('fps')
    except (OSError, ValueError, AttributeError):
        fps = None
    res, text = analyze_run(run_dir, fps=fps or 100)
    text = text + '\n' + decode_histogram(res['_D'])
    (run_dir / 'summary.txt').write_text(text, encoding='utf-8')
    log(text)
    res['run_dir'] = str(run_dir)
    res['text'] = text
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--seconds', type=float, default=60)
    p.add_argument('--run-dir', default=None)
    p.add_argument('--holder', default=os.environ.get('USERNAME', 'latprobe'))
    p.add_argument('--lane', default='t2-c-latprobe')
    p.add_argument('--max-wait', type=float, default=None, metavar='S',
                   help='give up (exit 1, nothing measured) after waiting this long for a free goggles')
    a = p.parse_args(argv)
    if a.seconds <= 0:
        p.error('--seconds must be > 0')
    probe = GogglesProbe(a.seconds, run_dir=a.run_dir, holder=a.holder, lane=a.lane, max_wait_s=a.max_wait)
    rc, _res = probe.run()
    return rc


if __name__ == '__main__':
    sys.exit(main())
