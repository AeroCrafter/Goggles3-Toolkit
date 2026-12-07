"""Find Chrome or Edge, start it with its own profile folder and a random debugging port, close it cleanly.

The debugging port is chosen by the browser itself (`--remote-debugging-port=0`) and read from the
`DevToolsActivePort` file in our profile folder; it listens on 127.0.0.1 only. We never touch the user's own
browser profile and never kill a process we did not start: "ours" means started by us, or carrying our
profile folder in its command line.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

from . import cdp_ws

_WIN = os.name == 'nt'
_NOWINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def find_browser():
    """Path of Chrome, else Edge, else None."""
    cands = []
    if _WIN:
        # machine-wide installs first (not writable by the user); a per-user Chrome only when there is none
        roots = [r for r in (os.environ.get(k) for k in ('PROGRAMFILES', 'PROGRAMFILES(X86)')) if r]
        for r in roots:
            cands.append(os.path.join(r, 'Google', 'Chrome', 'Application', 'chrome.exe'))
        for r in roots:
            cands.append(os.path.join(r, 'Microsoft', 'Edge', 'Application', 'msedge.exe'))
        local = os.environ.get('LOCALAPPDATA')
        if local:
            cands.append(os.path.join(local, 'Google', 'Chrome', 'Application', 'chrome.exe'))
            cands.append(os.path.join(local, 'Microsoft', 'Edge', 'Application', 'msedge.exe'))
    else:
        for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge'):
            p = shutil.which(n)
            if p:
                cands.append(p)
        if sys.platform == 'darwin':
            cands += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                      '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


# u164-fix F4 (owner 06.12: "why does Chrome open some new page where I am not logged in?"). Head tracking needs a
# browser the program starts with a debugging port, and Chrome 136+ refuses that on the person's own profile, so the
# program has its own profile folder. Nothing of the program deletes it or its cookies: `launch` removes only
# DevToolsActivePort (and, off Windows, the Singleton* locks of an ended instance), `mark_clean_exit` edits two keys
# of Preferences, `close` quits by CDP Browser.close (Chromium writes its cookie store on a clean quit). A forced end
# (`end_now`, `end_left_behind`) loses at most what Chromium had not written yet; logins written before stay.
PROFILE_DIR_NAME = 'web360-profile'


def default_profile_dir():
    """The program's own browser profile: %LOCALAPPDATA%/ShramkoGogglesLink/web360-profile (= web360.session's
    default; the home folder when LOCALAPPDATA is not set)."""
    return os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'ShramkoGogglesLink',
                        PROFILE_DIR_NAME)


def profile_used(profile_dir=None):
    """True once the program's browser has run on this profile (Chromium wrote <profile>/Default/Preferences). The
    window's line "sign in here once, it remembers you" is shown until then."""
    return os.path.isfile(os.path.join(profile_dir or default_profile_dir(), 'Default', 'Preferences'))


def cmdline_has_profile(cmdline, profile_dir):
    """True when the command line carries exactly `--user-data-dir=<profile_dir>` (optionally quoted), followed by
    a quote, a space or the end: `...-profile-old`, an editor or a backup tool with the path never match.
    When the whole argument is quoted (`"--user-data-dir=<path>"`, list2cmdline and shortcuts), the path ends at
    the closing quote: a space inside the quotes is part of the path (`web360-profile - Copy` is not ours)."""
    if not cmdline:
        return False
    path = re.escape(os.path.abspath(profile_dir))
    pat = (r'"--user-data-dir=' + path + r'"(?=\s|$)'
           r'|(?:^|\s)--user-data-dir=("?)' + path + r'\1(?=["\s]|$)')
    return re.search(pat, cmdline, re.IGNORECASE if _WIN else 0) is not None


def process_ids_with_profile(profile_dir):
    """Pids of running processes started with our profile folder (browser and its helpers), exact argument."""
    needle = os.path.abspath(profile_dir)
    try:
        if _WIN:
            ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
                  "$_.CommandLine.Contains($env:W360_NEEDLE) } | ForEach-Object { [string]$_.ProcessId + "
                  "[char]9 + ($_.CommandLine -replace '[\\r\\n]', ' ') }")
            out = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps],
                                 capture_output=True, text=True, timeout=30, creationflags=_NOWINDOW,
                                 env=dict(os.environ, W360_NEEDLE=needle)).stdout
            rows = [ln.split('\t', 1) for ln in out.splitlines() if '\t' in ln]
        else:
            out = subprocess.run(['ps', '-eo', 'pid=,args='], capture_output=True, text=True, timeout=15).stdout
            rows = [ln.strip().split(None, 1) for ln in out.splitlines() if ln.strip()]
        return sorted(int(r[0]) for r in rows
                      if len(r) == 2 and r[0].strip().isdigit() and cmdline_has_profile(r[1], needle)
                      and int(r[0]) != os.getpid())
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def end_left_behind(profile_dir, wait=5.0):
    """Before a launch: end browsers of OUR profile folder left by an earlier run that was killed (else Chrome
    hands our URL to that instance and exits with code 0). Returns how many processes were ended."""
    left = process_ids_with_profile(profile_dir)
    for pid in left:
        Browser._kill_tree(pid)
    end = time.monotonic() + wait
    while left and time.monotonic() < end and process_ids_with_profile(profile_dir):
        time.sleep(0.2)
    if left and not _WIN:
        for n in ('SingletonLock', 'SingletonSocket', 'SingletonCookie'):   # stale locks of the ended instance
            try:
                os.remove(os.path.join(profile_dir, n))
            except OSError:
                pass
    return len(left)


# Fix D8 (live 21c): a session whose browser the dead-man step ended by a kill leaves the profile marked "crashed";
# every later start then showed "Restore pages? Chrome didn't shut down correctly" over the 360 picture. Two layers,
# both only on OUR profile folder: the profile's last exit is marked clean before the launch (Chromium reads
# `profile.exit_type` from `<profile>/Default/Preferences`; the same file and key in Chrome and Edge), and the
# Chromium switch that hides the crash-restore bubble is on the command line (a browser that does not know a
# switch ignores it).
HIDE_RESTORE_SWITCH = '--hide-crash-restore-bubble'
# u164-q Q1 (lead 33, owner 06.12: "if the browser can be started on the powerful card automatically, always do that;
# do not make the user change anything"). On a laptop with two GPUs (Optimus: the screen on Intel, the RTX without a
# monitor) Chromium draws on the screen's low-power GPU and DeoVR stutters in the goggles. Measured by the laptop
# tester (Chrome 140): without the switch ANGLE Intel UHD D3D11, with it ANGLE NVIDIA RTX 3070 Laptop D3D11. Chromium's
# own switch kForceHighPerformanceGPU is spelled with hyphens (`force-high-performance-gpu`, what the flags page of
# Chrome 158 sets, measured Q1c); the underscore spelling below is what the laptop tester measured on Chrome 140. Passed on every launch and every OS: with one GPU it changes nothing. No setting, no adapter LUID.
HIGH_GPU_SWITCH = '--force_high_performance_gpu'
# u164-q Q1d (lead 33): the flags page of Chrome 158 sets the hyphen spelling (measured, Q1c); the laptop tester measured
# the underscore one on Chrome 140. Both go to our browser: a switch Chromium does not know is ignored.
HIGH_GPU_SWITCH_FLAGS = '--force-high-performance-gpu'

# Tester switches (lead 33, 06.12): the laptop tester measured DeoVR 8K HEVC decoded in hardware on the RTX but shown
# 49.9 of 60 per second, unevenly (16/31 ms), the same in plain Chrome: Chrome's output to a screen on the Intel GPU.
# `--disable-gpu-vsync --disable-frame-rate-limit` gave 59.9/s, even. Before that becomes a default it is measured on
# the goggles with the camera, so testers turn it on with SHRAMKO_BROWSER_SWITCHES (space or comma separated). Only
# the switches below are taken; anything else is ignored and named in the log. Default: nothing added.
TESTER_SWITCHES_ENV = 'SHRAMKO_BROWSER_SWITCHES'
TESTER_SWITCHES = ('--disable-gpu-vsync', '--disable-frame-rate-limit')


def tester_switches(environ=None):
    """(taken, ignored) from SHRAMKO_BROWSER_SWITCHES: taken = allowed switches in TESTER_SWITCHES order, no repeats."""
    raw = (os.environ if environ is None else environ).get(TESTER_SWITCHES_ENV, '') or ''
    words = [w for w in raw.replace(',', ' ').split() if w]
    taken = [s for s in TESTER_SWITCHES if s in words]
    ignored = [w for w in words if w not in TESTER_SWITCHES]
    return taken, ignored

# u164-q Q1b: which GPU the page really draws on, one log line per browser start (CDP SystemInfo.getInfo on the browser
# target). devices[0] is Chromium's primary GPU, not always the one that draws (an Optimus laptop lists Intel and
# NVIDIA); the drawing adapter is named in auxAttributes.glRenderer ("ANGLE (NVIDIA, NVIDIA GeForce RTX 4090 (0x...)
# Direct3D11 ...)", measured on Chrome 158 here), so the device named there is the active one.
GPU_VENDORS = {0x10de: 'NVIDIA', 0x8086: 'Intel', 0x1002: 'AMD', 0x1022: 'AMD', 0x1414: 'Microsoft', 0x106b: 'Apple',
               0x5143: 'Qualcomm', 0x13b5: 'ARM'}
GPU_LINE = 'web360 gpu: %s'
GPU_INFO_S = 5.0        # SystemInfo.getInfo waits for the GPU process's full info; a slower answer is "unknown"


def gpu_summary(info):
    """(log line, short GPU name or None) from a SystemInfo.getInfo reply. Never raises: a reply without a device
    gives `web360 gpu: unknown (<reason>)`."""
    try:
        gpu = (info or {}).get('gpu') or {}
        devices = [d for d in gpu.get('devices') or () if isinstance(d, dict)]
        aux = gpu.get('auxAttributes') or {}
        renderer = str(aux.get('glRenderer') or '').strip()
        low = renderer.lower()
        active = next((d for d in devices if d.get('deviceString') and str(d['deviceString']).lower() in low), None)
        if active is None:
            active = next((d for d in devices if GPU_VENDORS.get(d.get('vendorId'), '?').lower() in low), None)
        if active is None and devices and not renderer:
            active = devices[0]     # no renderer string: the primary device is the best guess
        if active is None and devices:      # u164-q m4: the renderer names none (SwiftShader...): say it, no GPU name
            return GPU_LINE % ('unknown (the browser draws on: %s)' % renderer), None
        if active is None:
            return GPU_LINE % ('unknown (no GPU in the browser reply%s)' % (': ' + renderer if renderer else '')), None
        vid = active.get('vendorId')
        vendor = (GPU_VENDORS.get(vid) or str(active.get('driverVendor') or active.get('vendorString') or '').strip()
                  or ('0x%04x' % vid if isinstance(vid, int) else '?'))
        device = str(active.get('deviceString') or '').strip() or ('0x%04x' % active.get('deviceId', 0))
        driver = str(active.get('driverVersion') or '').strip() or '?'
        name = device if device.lower().startswith(vendor.lower()) else '%s %s' % (vendor, device)
        extra = []
        if renderer:
            extra.append(renderer)
        if len(devices) > 1:
            extra.append('%d GPUs' % len(devices))
        return (GPU_LINE % ('%s %s %s%s' % (vendor, device, driver, ' (%s)' % '; '.join(extra) if extra else '')),
                name)
    except Exception as e:  # noqa: BLE001 - a strange reply is a log line, never a stop
        return GPU_LINE % ('unknown (%s: %s)' % (type(e).__name__, str(e)[:80])), None


def mark_clean_exit(profile_dir):
    """Mark the last exit of OUR profile clean (`profile.exit_type` "Normal", `profile.exited_cleanly` true), atomic.
    Returns None when done or nothing to do (no Preferences yet: a fresh profile has no bubble); a short reason when
    the file could not be read or written (cut, not JSON, locked): the launch goes on anyway."""
    path = os.path.join(profile_dir, 'Default', 'Preferences')
    try:
        with open(path, encoding='utf-8') as f:
            prefs = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        return '%s: %s' % (type(e).__name__, str(e)[:80])
    if not isinstance(prefs, dict):
        return 'not a JSON object'
    prof = prefs.get('profile')
    if not isinstance(prof, dict):
        prof = prefs['profile'] = {}
    if prof.get('exit_type') == 'Normal' and prof.get('exited_cleanly') is True:
        return None
    prof['exit_type'], prof['exited_cleanly'] = 'Normal', True
    tmp = path + '.ggl-tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(prefs, f, separators=(',', ':'))
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return '%s: %s' % (type(e).__name__, str(e)[:80])
    return None


class Browser:
    """One browser process tree of ours. Use `Browser.launch(...)`; `close()` is safe to call twice."""

    def __init__(self, proc, profile_dir, port, exe, own_profile):
        self.proc, self.profile_dir, self.port, self.exe = proc, profile_dir, port, exe
        self._own_profile = own_profile
        self.closed = False
        self.left_ended = 0     # processes of an earlier killed run ended before this launch
        self.profile_note = None    # why the profile's last exit could not be marked clean (D8), else None

    @classmethod
    def launch(cls, profile_dir, url='about:blank', headless=False, exe=None, window_size=None,
               extra_args=(), start_timeout=20.0, stop=None):
        """`stop`: a threading.Event; when set during the start, the browser is ended and RuntimeError raised."""
        exe = exe or find_browser()
        if not exe:
            raise FileNotFoundError('neither Chrome nor Edge found')
        profile_dir = os.path.abspath(profile_dir)
        os.makedirs(profile_dir, exist_ok=True)
        left = end_left_behind(profile_dir)
        if stop is not None and stop.is_set():
            raise RuntimeError('stopped before the browser start')
        port_file = os.path.join(profile_dir, 'DevToolsActivePort')
        if os.path.exists(port_file):
            os.remove(port_file)
        profile_note = mark_clean_exit(profile_dir)     # after end_left_behind: nothing of ours writes it now
        args = [exe, '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
                '--user-data-dir=' + profile_dir, HIDE_RESTORE_SWITCH, HIGH_GPU_SWITCH, HIGH_GPU_SWITCH_FLAGS,
                '--no-first-run',
                '--no-default-browser-check',
                '--autoplay-policy=no-user-gesture-required', '--disable-backgrounding-occluded-windows',
                '--disable-renderer-backgrounding', '--disable-background-timer-throttling']
        if headless:
            args.append('--headless=new')
        if window_size:
            args.append('--window-size=%d,%d' % window_size)
        switches, ignored = tester_switches()
        args += switches
        args += list(extra_args)
        args.append(url)
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=_NOWINDOW if headless else 0)
        b = cls(proc, profile_dir, None, exe, False)
        b.left_ended = left
        b.profile_note = profile_note
        b.tester_switches, b.tester_ignored = switches, ignored
        try:
            b.port = b._wait_port(port_file, start_timeout, stop)
        except BaseException:
            b.close()
            raise
        return b

    def _wait_port(self, port_file, timeout, stop=None):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if stop is not None and stop.is_set():
                raise RuntimeError('stopped during the browser start')
            if self.proc.poll() is not None:
                raise RuntimeError('browser exited at start (code %s)' % self.proc.returncode)
            try:
                with open(port_file, encoding='ascii') as f:
                    port = int(f.readline().strip())
                cdp_ws.http_json(port, '/json/version', timeout=2.0)
                return port
            except (OSError, ValueError):
                time.sleep(0.05)
        raise RuntimeError('browser did not open its debugging port in %.0f s' % timeout)

    def connect_page(self):
        return cdp_ws.connect_page(self.port)

    def system_info(self, timeout=GPU_INFO_S):
        """CDP SystemInfo.getInfo on the browser target (its own connection, closed after the answer)."""
        c = cdp_ws.connect_browser(self.port, timeout=timeout)
        try:
            return c.send('SystemInfo.getInfo', timeout=timeout)
        finally:
            c.close()

    def pids(self):
        return process_ids_with_profile(self.profile_dir)

    def close(self, timeout=8.0):
        """Ask the browser to quit; whatever of ours is left after `timeout` is ended by process tree."""
        if self.closed:
            return
        self.closed = True
        if not self.port:
            timeout = min(timeout, 1.0)     # never reachable: no clean quit to wait for, end it
        if self.port and self.proc.poll() is None:
            try:
                c = cdp_ws.connect_browser(self.port, timeout=3.0)
                try:
                    c.send('Browser.close', timeout=3.0)
                except cdp_ws.CDPError:
                    pass
                c.close()
            except Exception:
                pass
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            pass
        end = time.monotonic() + timeout
        while time.monotonic() < end and process_ids_with_profile(self.profile_dir):
            time.sleep(0.2)
        left = process_ids_with_profile(self.profile_dir)
        if self.proc.poll() is None:
            left = sorted(set(left) | {self.proc.pid})
        for pid in left:
            self._kill_tree(pid)
        try:
            self.proc.wait(3)
        except subprocess.TimeoutExpired:
            pass

    def end_now(self):
        """Dead-man step (fix 21 D2): the program ends within seconds, so no clean quit: our own process tree, by
        the pid we started (the handle we hold keeps that pid ours), never by name. What a cut step leaves is
        ended by the next start (`end_left_behind`, by our profile folder)."""
        if self.proc.poll() is None:
            self._kill_tree(self.proc.pid)

    @staticmethod
    def _kill_tree(pid):
        try:
            if _WIN:
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=15,
                               creationflags=_NOWINDOW)
            else:
                os.kill(pid, 9)
        except (OSError, subprocess.SubprocessError):
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
