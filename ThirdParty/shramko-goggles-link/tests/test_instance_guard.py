"""Lane p131-a, stage 1: one running copy per PC. The guard is an OS object the kernel frees when its owner dies
(named mutex on Windows, flock elsewhere), so a killed copy leaves no stale lock. Real child processes; no USB,
no adb. Each test uses its own guard name, never the product's, so a real running copy is not disturbed."""
import os
import subprocess
import sys
import time
import uuid

import pytest

import instance_guard as ig

HERE = os.path.dirname(os.path.abspath(ig.__file__))

HOLDER = r'''
import sys, time
sys.path.insert(0, sys.argv[1])
import instance_guard as ig
g = ig.acquire(sys.argv[2])
print('HELD' if g is not None else 'NONE', flush=True)
if g is not None:
    hold = float(sys.argv[3])
    if hold > 0:
        time.sleep(hold)
    else:
        sys.stdin.readline()
'''


def fresh_name():
    return 'ShramkoGogglesLinkTest-%s' % uuid.uuid4().hex[:12]


def start(name, hold=0.0):
    p = subprocess.Popen([sys.executable, '-c', HOLDER, HERE, name, str(hold)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True)
    return p, p.stdout.readline().strip()


def finish(p):
    if p.poll() is None:
        p.kill()
    p.wait(10)
    p.stdout.close()
    p.stdin.close()


def test_second_copy_gets_none_and_a_killed_copy_frees_the_guard():
    name = fresh_name()
    first, said = start(name)
    try:
        assert said == 'HELD'
        second, said2 = start(name)
        finish(second)
        assert said2 == 'NONE'
        first.kill()                 # killed program, no cleanup code runs
        first.wait(10)
        third, said3 = start(name)   # stale-lock case: the next start must get the guard
        finish(third)
        assert said3 == 'HELD'
    finally:
        finish(first)


def test_wait_free_returns_a_guard_once_the_holder_exits():
    name = fresh_name()
    holder, said = start(name, hold=1.5)
    calls = []
    try:
        assert said == 'HELD'
        t0 = time.monotonic()
        g = ig.wait_free(20, lambda: calls.append(1), name=name, poll_s=0.2)
        assert g is not None and calls == [1]
        assert time.monotonic() - t0 < 15
        g.release()
    finally:
        finish(holder)


def test_wait_free_times_out_and_ctrl_c_ends_the_wait():
    name = fresh_name()
    holder, said = start(name)
    try:
        assert said == 'HELD'
        calls = []
        assert ig.wait_free(0.5, lambda: calls.append(1), name=name, poll_s=0.1) is None
        assert calls == [1]

        def interrupt(s):
            raise KeyboardInterrupt
        assert ig.wait_free(600, lambda: None, name=name, sleep=interrupt) is None
    finally:
        finish(holder)


def test_wait_free_free_guard_does_not_wait():
    calls = []
    g = ig.wait_free(600, lambda: calls.append(1), name=fresh_name())
    assert g is not None and calls == []
    g.release()


def test_guard_is_kept_referenced_until_release():
    g = ig.acquire(fresh_name())
    try:
        assert g is not None and g in ig._HELD
    finally:
        g.release()
    assert g not in ig._HELD
    g.release()                      # second release is harmless


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex')
def test_windows_mutex_is_global():
    g = ig.acquire(fresh_name())
    try:
        assert g.name.startswith('Global\\')
    finally:
        g.release()
    assert ig.mutex_name() == 'Global\\ShramkoGogglesLink-1'


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX lock file')
def test_posix_lock_file_name():
    assert os.path.basename(ig.lock_path()) == 'shramko-goggles-link.lock'


class FakeKernel32:
    """Shape of instance_guard._Kernel32. deny: names whose CreateMutexW fails with access denied."""

    def __init__(self, deny=(), state=ig.WAIT_OBJECT_0):
        self.deny, self.state, self.created, self.closed = set(deny), state, [], []

    def create_mutex(self, name):
        self.created.append(name)
        if name in self.deny:
            return None, ig.ERROR_ACCESS_DENIED
        return 100 + len(self.created), 0

    def wait(self, handle):
        return self.state

    def close(self, handle):
        self.closed.append(handle)


def test_default_name_is_the_global_mutex():
    k = FakeKernel32()
    g = ig.acquire(kernel32=k)
    assert k.created == ['Global\\ShramkoGogglesLink-1'] and g.name == 'Global\\ShramkoGogglesLink-1'
    g.release()
    assert k.closed == [101]


def test_global_access_denied_is_another_copy_and_no_other_object_is_taken():
    # Review a r1 finding 1: access denied on the existing Global mutex = another copy holds it (another user,
    # or an elevated window seen from a non-elevated one). Never fall back to an empty Local\ mutex.
    k, lines = FakeKernel32(deny={'Global\\ShramkoGogglesLink-1'}), []
    assert ig.acquire(log=lines.append, kernel32=k) is None
    assert k.created == ['Global\\ShramkoGogglesLink-1']
    assert len(lines) == 1 and 'Global\\ShramkoGogglesLink-1' in lines[0]


# Port of review-131/test_a_adversary_r1.py. A child holds Global\<name>-1 with an empty DACL ("D:"): the kernel
# result (ERROR_ACCESS_DENIED on an existing, held Global mutex) of a mutex made in another security context.
FOREIGN_HOLDER = r'''
import ctypes, sys, time
from ctypes import wintypes
k = ctypes.WinDLL('kernel32', use_last_error=True)
a = ctypes.WinDLL('advapi32', use_last_error=True)
class SA(ctypes.Structure):
    _fields_ = [('nLength', wintypes.DWORD), ('lpSecurityDescriptor', wintypes.LPVOID),
                ('bInheritHandle', wintypes.BOOL)]
sd = wintypes.LPVOID()
assert a.ConvertStringSecurityDescriptorToSecurityDescriptorW('D:', 1, ctypes.byref(sd), None)
sa = SA(ctypes.sizeof(SA), sd, False)
k.CreateMutexW.argtypes = (ctypes.POINTER(SA), wintypes.BOOL, wintypes.LPCWSTR)
k.CreateMutexW.restype = wintypes.HANDLE
h = k.CreateMutexW(ctypes.byref(sa), True, sys.argv[1])
print('held' if h else 'fail %d' % ctypes.get_last_error(), flush=True)
time.sleep(60)
'''


def _foreign_holder(name):
    p = subprocess.Popen([sys.executable, '-c', FOREIGN_HOLDER, ig.mutex_name(name, 'Global')],
                         stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == 'held'
    return p


def _kill(p):
    p.kill()
    p.wait(10)
    p.stdout.close()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex security')
def test_global_mutex_held_in_another_security_context_blocks_this_copy():
    name = fresh_name()
    p = _foreign_holder(name)
    try:
        lines = []
        g = ig.acquire(name, log=lines.append)
        if g is not None:
            g.release()
        assert g is None, 'second copy got %s while Global is held; log %r' % (g.name, lines)
    finally:
        _kill(p)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex security')
def test_uninstall_wait_does_not_pass_while_global_is_held_elsewhere():
    name = fresh_name()
    p = _foreign_holder(name)
    try:
        waited, t = [], [0.0]
        g = ig.wait_free(3, lambda: waited.append(1), name=name, poll_s=1,
                         sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        if g is not None:
            g.release()
        assert g is None and waited == [1]
    finally:
        _kill(p)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex security')
def test_our_mutex_lets_every_authenticated_user_wait_on_it():
    # The mutex this copy creates must carry MUTEX_SDDL, so a copy of another user or a non-elevated window
    # after an elevated one can open it for SYNCHRONIZE and sees "taken" instead of access denied.
    import ctypes
    from ctypes import wintypes
    name = fresh_name()
    g = ig.acquire(name)
    assert g is not None
    try:
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        a = ctypes.WinDLL('advapi32', use_last_error=True)
        k.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        k.OpenMutexW.restype = wintypes.HANDLE
        h = k.OpenMutexW(0x00020000, False, g.name)                   # READ_CONTROL
        assert h, ctypes.get_last_error()
        a.GetSecurityInfo.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, wintypes.LPVOID,
                                      wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID,
                                      ctypes.POINTER(wintypes.LPVOID))
        sd = wintypes.LPVOID()
        assert a.GetSecurityInfo(h, 6, 4, None, None, None, None, ctypes.byref(sd)) == 0   # SE_KERNEL_OBJECT, DACL
        s = wintypes.LPWSTR()
        a.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), wintypes.LPVOID)
        assert a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, ctypes.byref(s), None)
        dacl = s.value
        k.CloseHandle(h)
        assert '(A;;0x100000;;;AU)' in dacl or '(A;;SY;;;AU)' in dacl, dacl
    finally:
        g.release()


def test_abandoned_mutex_counts_as_ours():
    g = ig.acquire(kernel32=FakeKernel32(state=ig.WAIT_ABANDONED))
    assert g is not None
    g.release()


def test_taken_mutex_is_closed_and_gives_none():
    k = FakeKernel32(state=ig.WAIT_TIMEOUT)
    assert ig.acquire(kernel32=k) is None
    assert k.closed == [101]


def test_other_create_error_gives_none():
    class Broken(FakeKernel32):
        def create_mutex(self, name):
            self.created.append(name)
            return None, 87
    k, lines = Broken(), []
    assert ig.acquire(log=lines.append, kernel32=k) is None
    assert k.created == ['Global\\ShramkoGogglesLink-1'] and len(lines) == 1


def test_guard_module_touches_no_device():
    src = open(ig.__file__, encoding='utf-8').read()
    for word in ('adb', 'usb', 'deploy', 'goggles_usb', 'winpnp', 'subprocess'):
        assert ('import %s' % word) not in src
