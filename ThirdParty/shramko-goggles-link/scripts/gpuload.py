"""Load the NVIDIA GPU shader cores (stand-in for a simulator) and print GPU load and temperature once a second.

Usage: python scripts/gpuload.py [seconds=60] [--ffmpeg PATH] [--device NAME] [--no-load] [--stop-at-c N]

The load is a libplacebo EWA upscale to 8K on the NVIDIA Vulkan device (measured on the RTX 3070 Laptop:
86 % GPU, 80 C, P0). Output: one CSV row per second `t_s,gpu_pct,temp_c,clock_mhz,power_w` read from
nvidia-smi (empty fields when unreadable). `--no-load` only logs (idle rows). `--stop-at-c N` ends the
load early once the temperature reaches N. Needs an ffmpeg build with libplacebo and Vulkan (the "full" build; the "essentials" build fails with
"Device creation failed"): pass it with --ffmpeg. Our own tool: does not touch goggles, USB or adb.
"""
import argparse
import shutil
import signal
import subprocess
import sys
import threading
import time

GRACE_S = 5.0   # hard limit for the child: budget + GRACE_S

QUERY = 'utilization.gpu,temperature.gpu,clocks.sm,power.draw'


def smi(exe, index=None):
    """One reading as 4 strings, or None."""
    cmd = [exe, '--query-gpu=name,' + QUERY, '--format=csv,noheader,nounits']
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [r.strip() for r in out.splitlines() if r.strip()]
    if not rows:
        return None
    return [c.strip() for c in rows[0].split(',')]


def load_command(ff, device, secs):
    hw = 'vulkan=vk:' + device if device else 'vulkan=vk'
    return [ff, '-hide_banner', '-loglevel', 'error',
            '-init_hw_device', hw, '-filter_hw_device', 'vk',
            '-f', 'lavfi', '-i', 'color=gray:s=1920x1080:r=1000',
            '-vf', 'libplacebo=w=7680:h=4320:upscaler=ewa_lanczossharp:downscaler=ewa_lanczossharp:format=yuv420p',
            '-t', str(secs), '-f', 'null', '-']


def _kill_on_close_job():
    """Windows: a job object that kills its processes when this process ends, however it ends.
    Returns the handle (keep it alive) or None (other OS or failure)."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.OpenProcess.restype = wintypes.HANDLE

        class Basic(ctypes.Structure):
            _fields_ = [('a', ctypes.c_int64), ('b', ctypes.c_int64), ('LimitFlags', wintypes.DWORD),
                        ('c', ctypes.c_size_t), ('d', ctypes.c_size_t), ('e', wintypes.DWORD),
                        ('f', ctypes.c_size_t), ('g', wintypes.DWORD), ('h', wintypes.DWORD)]

        class IoC(ctypes.Structure):
            _fields_ = [('x', ctypes.c_uint64 * 6)]

        class Ext(ctypes.Structure):
            _fields_ = [('Basic', Basic), ('Io', IoC), ('p', ctypes.c_size_t), ('j', ctypes.c_size_t),
                        ('pm', ctypes.c_size_t), ('pk', ctypes.c_size_t)]
        job = k.CreateJobObjectW(None, None)
        if not job:
            return None
        info = Ext()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        return (k, job)
    except Exception:
        return None


def _assign_to_job(jobh, proc):
    if not jobh:
        return
    try:
        from ctypes import wintypes
        k, job = jobh
        k.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(proc._handle)))
    except Exception:
        pass


def stop_child(proc):
    """Terminate, wait 5 s, then kill. Safe to call twice."""
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            pass
    except OSError:
        pass


def _on_signal(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('seconds', nargs='?', type=float, default=60)
    ap.add_argument('--ffmpeg', default=shutil.which('ffmpeg') or 'ffmpeg')
    ap.add_argument('--device', default=None, help='Vulkan device name (default: the NVIDIA name from nvidia-smi)')
    ap.add_argument('--no-load', action='store_true')
    ap.add_argument('--stop-at-c', type=int, default=0)
    a = ap.parse_args(argv)
    exe = shutil.which('nvidia-smi')
    first = smi(exe) if exe else None
    if first is None:
        print('# nvidia-smi not readable: temperatures empty', file=sys.stderr)
    device = a.device or (first[0] if first else None)
    proc = None
    watchdog = None
    jobh = _kill_on_close_job()
    for name in ('SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
            try:
                signal.signal(getattr(signal, name), _on_signal)
            except (ValueError, OSError):
                pass
    if not a.no_load:
        proc = subprocess.Popen(load_command(a.ffmpeg, device, a.seconds))
        _assign_to_job(jobh, proc)
        # hard limit even if the loop is stuck: budget + GRACE_S
        watchdog = threading.Timer(a.seconds + GRACE_S, stop_child, (proc,))
        watchdog.daemon = True
        watchdog.start()
    print('t_s,gpu_pct,temp_c,clock_mhz,power_w', flush=True)
    t0 = time.monotonic()
    try:
        while time.monotonic() - t0 < a.seconds:
            r = smi(exe) if exe else None
            vals = r[1:5] if r else ['', '', '', '']
            print('%d,%s' % (round(time.monotonic() - t0), ','.join(vals)), flush=True)
            if a.stop_at_c and vals[1].isdigit() and int(vals[1]) >= a.stop_at_c:
                print('# stop: %s C reached' % vals[1], file=sys.stderr)
                break
            if proc is not None and proc.poll() is not None:
                break
            time.sleep(max(0.0, 1 - ((time.monotonic() - t0) % 1)))
    finally:
        if watchdog is not None:
            watchdog.cancel()
        stop_child(proc)
    return 0


if __name__ == '__main__':
    sys.exit(main())
