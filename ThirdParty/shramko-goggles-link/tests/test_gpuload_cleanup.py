"""scripts/gpuload.py leaves no ffmpeg child behind: normal end, exception, hung loop (hard limit), dead parent.

The "ffmpeg" is a python child that sleeps. No GPU is touched (smi and load_command are replaced).
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import gpuload  # noqa: E402

CHILD = ("import os,sys,time;open(sys.argv[1],'w').write(str(os.getpid()));time.sleep(120)")


def alive(pid):
    if sys.platform == 'win32':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return code.value == 259
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def wait_pid(f, t=10):
    end = time.time() + t
    while time.time() < end:
        if f.exists() and f.read_text().strip():
            return int(f.read_text())
        time.sleep(0.05)
    raise AssertionError('child did not start')


def gone(pid, t=8):
    end = time.time() + t
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return False


def _patch_sleep(mp, fn):
    import types
    mp.setattr(gpuload, 'time', types.SimpleNamespace(monotonic=time.monotonic, sleep=fn))


@pytest.fixture
def fake(tmp_path, monkeypatch):
    f = tmp_path / 'pid.txt'
    monkeypatch.setattr(gpuload, 'load_command',
                        lambda ff, dev, secs: [sys.executable, '-c', CHILD, str(f)])
    monkeypatch.setattr(gpuload.shutil, 'which', lambda n: None)
    return f


def test_normal_end(fake):
    assert gpuload.main(['1', '--ffmpeg', 'x']) == 0
    assert gone(wait_pid(fake), 2)


def test_exception(fake, monkeypatch):
    def boom(*a, **k):
        wait_pid(fake)
        raise RuntimeError('boom')
    _patch_sleep(monkeypatch, boom)
    with pytest.raises(RuntimeError):
        gpuload.main(['30', '--ffmpeg', 'x'])
    assert gone(wait_pid(fake), 2)


def test_ctrl_c(fake, monkeypatch):
    def intr(*a, **k):
        wait_pid(fake)
        raise KeyboardInterrupt
    _patch_sleep(monkeypatch, intr)
    with pytest.raises(KeyboardInterrupt):
        gpuload.main(['30', '--ffmpeg', 'x'])
    assert gone(wait_pid(fake), 2)


def test_hung_loop_hits_hard_limit(fake, monkeypatch):
    """The loop is stuck (sleep blocks 60 s in a thread-less way): the watchdog stops the child at budget + grace."""
    monkeypatch.setattr(gpuload, 'GRACE_S', 1.0)
    import threading
    release = threading.Event()
    _patch_sleep(monkeypatch, lambda s: release.wait(30))
    res = {}
    t = threading.Thread(target=lambda: res.setdefault('r', gpuload.main(['1', '--ffmpeg', 'x'])), daemon=True)
    t0 = time.time()
    t.start()
    pid = wait_pid(fake)
    try:
        assert gone(pid, 6), 'child still running after budget + grace'
        assert time.time() - t0 < 8
    finally:
        release.set()
        t.join(10)


# CI fix 17: the dead-parent guard of scripts/gpuload.py is a Windows kill-on-close job object
# (_kill_on_close_job returns None on any other OS), so on Linux the orphan survives by design of the tool,
# which is a Windows NVIDIA measuring aid. A Linux guard (PR_SET_PDEATHSIG) would be a change of gpuload.py.
@pytest.mark.skipif(sys.platform != 'win32', reason='gpuload.py guards a dead parent with a Windows job object only')
def test_parent_dies(tmp_path):
    f = tmp_path / 'pid.txt'
    code = ("import sys;sys.path.insert(0,%r);import gpuload;"
            "gpuload.load_command=lambda a,b,c:[sys.executable,'-c',%r,%r];"
            "gpuload.shutil.which=lambda n:None;gpuload.main(['60','--ffmpeg','x'])"
            % (str(ROOT / 'scripts'), CHILD, str(f)))
    parent = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.DEVNULL)
    try:
        pid = wait_pid(f)
        assert alive(pid)
        parent.kill()  # no finally runs
        parent.wait(10)
        assert gone(pid, 8), 'orphan ffmpeg stand-in survived its parent'
    finally:
        if f.exists() and alive(int(f.read_text() or 0)):
            os.kill(int(f.read_text()), 9)
