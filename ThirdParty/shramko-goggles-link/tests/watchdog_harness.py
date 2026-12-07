"""Runs goggles-mods/dist/natartos_watchdog.sh in a POSIX shell against a made-up goggles (lane t1-d).

Nothing here touches a device. The goggles are a folder:
  proc/net/tcp, proc/<pid>/{cmdline,io,maps}   what the script reads (WD_PROC)
  tmp/                                         /data/local/tmp (WD_TMP)
  sim/                                         the model: pidof lists, init service, memory, mount, calls
                                               (sim/bridge_hung: pkill -9 leaves the receiver's pid)
  bin/                                         stubs found first on PATH: busybox (pkill, devmem), pidof,
                                               getprop, start, mount, sleep; kill comes through WD_KILL
`sleep` is the clock: each call is one tick (1 s on the goggles); it runs sim/hook.sh <tick> first, so a
test changes the world at a given tick (a client goes away, frames stop). The memory model: 4 bytes of
the SELinux state at ADDR (word read with `devmem ADDR 32`, the enforcing byte at ADDR+1).
"""
import os
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'goggles-mods' / 'dist' / 'natartos_watchdog.sh'
ADDR, BYTE = '0x17B6648', '0x17B6649'
PERMISSIVE, ENFORCING = '0x01000000', '0x01000100'
WD_PID_OTHER = '555'

STUB = r'''#!/bin/sh
# one stub for every command; $0 says which
S="$ROOT/sim"
n=$(basename "$0")
echo "$n $*" >> "$S/calls"
case "$n" in
sleep)
    t=$(cat "$S/tick"); t=$((t + 1)); echo $t > "$S/tick"
    # set -- first: dash (Ubuntu's /bin/sh) ignores arguments given to '.', so the hook would see $1 = 1
    set -- "$t"
    [ -f "$S/hook.sh" ] && . "$S/hook.sh"
    [ -f "$S/kernel.sh" ] && . "$S/kernel.sh"
    [ $t -gt "${WD_MAX_TICKS:-200}" ] && { echo "tick limit" >> "$S/calls"; kill -9 $PPID; }
    exit 0;;
pidof)
    cat "$S/pidof_$1" 2>/dev/null; exit 0;;
getprop)
    cat "$S/svc" 2>/dev/null; exit 0;;
start)
    echo running > "$S/svc"
    mkdir -p "$ROOT/proc/901"; echo "/system/lib/libc.so" > "$ROOT/proc/901/maps"
    echo 901 >> "$S/pidof_dji_glasses"; exit 0;;
mount)
    if [ "$1" = -o ]; then [ -f "$S/ro_fails" ] || echo ro > "$S/vendor"; exit 0; fi
    echo "/dev/block/mmcblk0p15 on /vendor type ext4 ($(cat "$S/vendor"),seclabel,relatime)"; exit 0;;
kill)
    if [ "$1" = -0 ]; then [ -d "$ROOT/proc/$2" ]; exit $?; fi
    [ "$1" = -9 ] && shift
    for p in "$@"; do
        rm -rf "$ROOT/proc/$p"
        for f in "$S"/pidof_*; do grep -v "^$p\$" "$f" > "$f.n"; mv "$f.n" "$f"; done
    done
    exit 0;;
busybox)
    case "$1" in
    pkill) [ -f "$S/bridge_hung" ] || : > "$S/pidof_eyepiece_bridge"; exit 0;;
    devmem)
        if [ -z "$4" ]; then
            if [ "$2" = "$(cat "$S/addr")" ] && [ "$3" = 32 ]; then cat "$S/word"; exit 0; fi
            if [ "$3" = 8 ]; then cat "$S/byte"; exit 0; fi
            exit 1
        fi
        [ -f "$S/stuck" ] && exit 0
        # fix-tmp-order A2: what the folder held when enforcing came back (closed to the root shell from then on)
        if [ "$4" = 0x01 ]; then
            cat "$ROOT/tmp/natartos_watchdog.state" > "$S/state_at_enforcing" 2>/dev/null
            ls "$ROOT/tmp" > "$S/tmp_at_enforcing"
        fi
        echo "$4" > "$S/byte"
        [ "$4" = 0x01 ] && echo 0x01000100 > "$S/word"
        exit 0;;
    esac;;
esac
exit 0
'''

TCP_HEAD = '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n'
LISTEN = '   2: 0100007F:A5B4 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 351165 1\n'
CLIENT = '   3: 0100007F:A5B4 0100007F:9C40 01 00000000:00000000 00:00000000 00000000     0        0 351166 1\n'


# cgroup layout read live on fw 01.00.1400 (eleventh lead chat, t2-s-live.md H7): the shell started from
# `adb shell` sits in adbd's cpuacct group, every other hierarchy at the root
CGROUP_1400 = '4:memory:/\n3:cpuset:/\n2:cpuacct:/uid_0/pid_5009\n1:cpu:/\n0::/\n'
CGROUP_ROOT = '4:memory:/\n3:cpuset:/\n2:cpuacct:/\n1:cpu:/\n0::/\n'
MOUNTS_1400 = ('rootfs / rootfs ro,seclabel 0 0\n'
               'tmpfs /dev tmpfs rw,seclabel,nosuid,relatime,mode=755 0 0\n'
               'proc /proc proc rw,relatime,gid=3009,hidepid=2 0 0\n'
               'none /acct cgroup rw,nosuid,nodev,noexec,relatime,cpuacct 0 0\n'
               'none /dev/cpuctl cgroup rw,nosuid,nodev,noexec,relatime,cpu 0 0\n'
               'none /dev/cpuset cgroup rw,nosuid,nodev,noexec,relatime,cpuset,noprefix,release_agent=/sbin/cpuset_release_agent 0 0\n'
               '/dev/block/mmcblk0p15 /vendor ext4 ro,seclabel,relatime 0 0\n')

# The kernel model of the cgroup move, sourced by the sleep stub after the test's hook: the move written into
# acct/cgroup.procs shows in proc/self/cgroup from the next tick on (on the goggles it is at once; the script
# accepts both, its read-back runs again before every next attempt). sim/deny_until N: acct/cgroup.procs is
# not visible before tick N (models enforcing, under which the root shell cannot see the file).
KERNEL = r'''K="$ROOT/acct/cgroup.procs"
if [ -f "$S/deny_until" ] && [ "$1" -ge "$(cat "$S/deny_until")" ] && [ ! -e "$K" ]; then : > "$K"; fi
if [ -f "$K" ] && [ -s "$K" ] && [ ! -f "$S/moved" ]; then
    sed 's#^\([0-9]*\):cpuacct:/uid_.*$#\1:cpuacct:/#' "$ROOT/proc/self/cgroup" > "$ROOT/proc/self/cgroup.n"
    mv "$ROOT/proc/self/cgroup.n" "$ROOT/proc/self/cgroup"
    echo "$1" > "$S/moved"
fi
'''


def find_sh():
    for c in (shutil.which('sh'), r'C:\Program Files\Git\bin\sh.exe', r'C:\Program Files\Git\usr\bin\sh.exe'):
        if c and os.path.isfile(c):
            return c
    return None


class Goggles:
    """The made-up goggles in our state during a stream: bridge 300 (2 processes like the real one has
    only one here), inject loop 700, our dji_glasses 400, /vendor ro, SELinux permissive."""

    def __init__(self, root, client=True, word=PERMISSIVE, restore=True):
        self.root = Path(root)
        self.sim, self.tmp, self.proc, self.bin = (self.root / d for d in ('sim', 'tmp', 'proc', 'bin'))
        for d in (self.sim, self.tmp, self.proc / 'net', self.bin):
            d.mkdir(parents=True, exist_ok=True)
        for name in ('sleep', 'pidof', 'getprop', 'start', 'mount', 'kill', 'busybox', 'chmod'):
            p = self.bin / name
            p.write_bytes(STUB.encode())
            p.chmod(0o755)
        self.put('sim/tick', '0')
        self.put('sim/calls', '')
        self.put('sim/svc', 'stopped')
        self.put('sim/vendor', 'ro')
        self.put('sim/addr', ADDR)
        self.put('sim/word', word)
        self.put('sim/byte', '0x00' if word == PERMISSIVE else '0x01')
        self.proc_entry('300', 'eyepiece_bridge\0-l\0/data/local/tmp/eyepiece.log\0', io=1000)
        self.proc_entry('700', 'sh\0/vendor/natartos/inject.sh\0')
        self.proc_entry('400', '/system/bin/dji_glasses\0-g\0-f\0', maps='/vendor/natartos/natartos_loader.so\n')
        self.put('sim/pidof_eyepiece_bridge', '300\n')
        self.put('sim/pidof_sh', '700\n')
        self.put('sim/pidof_dji_glasses', '400\n')
        self.put('tmp/natartos_inject.pid', '700\n')
        self.tcp(client)
        if restore:
            self.put('tmp/natartos_watchdog.restore', f'{ADDR} {BYTE} {PERMISSIVE}\n')

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())

    def proc_entry(self, pid, cmdline, io=None, maps=''):
        self.put(f'proc/{pid}/cmdline', cmdline)
        self.put(f'proc/{pid}/maps', maps)
        if io is not None:
            self.put(f'proc/{pid}/io', f'rchar: {io}\nwchar: 0\n')

    def tcp(self, client):
        self.put('proc/net/tcp', TCP_HEAD + LISTEN + (CLIENT if client else ''))

    def state(self):
        """natartos_watchdog.state: watching / acting / done / blocked (round 5, rule B)."""
        return (self.read('tmp/natartos_watchdog.state') or '').strip()

    def service_group(self, cgroup=CGROUP_1400, mounts=MOUNTS_1400, target='file', deny=0):
        """The watchdog's own cgroup file and /proc/mounts (WD_PROC), and the fake /acct (WD_CGROOT):
        target 'file' (empty cgroup.procs), 'dir' (a directory: the write fails) or None (missing);
        deny N: the file is not visible for the first N attempts (start + N-1 ticks)."""
        if cgroup is not None:
            self.put('proc/self/cgroup', cgroup)
        if mounts is not None:
            self.put('proc/mounts', mounts)
        (self.root / 'acct').mkdir(exist_ok=True)
        if deny:
            self.put('sim/deny_until', str(deny))
        elif target == 'file':
            self.put('acct/cgroup.procs', '')
        elif target == 'dir':
            (self.root / 'acct' / 'cgroup.procs').mkdir()
        self.put('sim/kernel.sh', KERNEL)

    def hook(self, body):
        """Shell run at every tick with $1 = tick; $ROOT is the goggles folder."""
        self.put('sim/hook.sh', body)

    def run(self, timeout=120, **env):
        sh = find_sh()
        e = dict(os.environ, ROOT=self.root.as_posix(), WD_TMP=self.tmp.as_posix(), WD_PROC=self.proc.as_posix(),
                 WD_KILL=(self.bin / 'kill').as_posix(), WD_NOCLIENT='3', WD_GRACE='5', WD_STALL='4',
                 WD_ALIVE_LOST='8', WD_CGROOT=self.root.as_posix())
        e['PATH'] = str(self.bin) + os.pathsep + e.get('PATH', '')
        e.update({k: str(v) for k, v in env.items()})
        r = subprocess.run([sh, SCRIPT.as_posix()], env=e, capture_output=True, text=True, timeout=timeout)
        return r

    # -- what tests look at -------------------------------------------------------------------------
    def read(self, rel):
        p = self.root / rel
        return p.read_text(errors='replace') if p.exists() else None

    def calls(self):
        return [c for c in self.read('sim/calls').splitlines() if not c.startswith(('sleep', 'pidof', 'getprop'))]

    def writes(self):
        return [c for c in self.calls() if c.startswith('busybox devmem') and len(c.split()) == 5]

    def ticks(self):
        return int(self.read('sim/tick'))

    def log(self):
        return self.read('tmp/natartos_watchdog.log') or ''


# hooks: frames flow (rchar grows) on every tick while the client is there
FLOWING = 'r=$(sed -n "s/^rchar: //p" "$ROOT/proc/300/io" 2>/dev/null); [ -n "$r" ] && printf "rchar: %s\\n" $((r + 100)) > "$ROOT/proc/300/io"\n'
# the PC's keep-alive at every tick (the program runs and its main loop makes progress)
ALIVE = 'touch "$ROOT/tmp/natartos_watchdog.alive"\n'


def drop_client_at(tick):
    """Frames and keep-alives until `tick`, then the client and the keep-alive go together (window closed,
    process killed)."""
    return (FLOWING + f'if [ "$1" -ge {tick} ]; then head -2 "$ROOT/proc/net/tcp" > "$ROOT/proc/net/tcp.n"; '
            'mv "$ROOT/proc/net/tcp.n" "$ROOT/proc/net/tcp"; else ' + ALIVE.strip() + '; fi\n')


def bridge_gone_at(tick):
    """The receiver process ends by itself at `tick` (Back on the goggles with -b, a crash) and stays gone."""
    return (f'[ "$1" -eq {tick} ] && {{ : > "$ROOT/sim/pidof_eyepiece_bridge"; rm -rf "$ROOT/proc/300"; }}\n')


def bridge_back_at(tick):
    """The receiver process is there again from `tick` on (deploy starts it after killing the earlier one)."""
    return (f'[ "$1" -eq {tick} ] && {{ echo 300 > "$ROOT/sim/pidof_eyepiece_bridge"; mkdir -p "$ROOT/proc/300"; '
            'printf "rchar: 1000\\n" > "$ROOT/proc/300/io"; }\n')


def pc_blocked_at(tick):
    """The PC's own SELinux write did not read back at `tick`: deploy removes the restore file and writes
    'blocked' into the state file of the running watchdog (round 5, rule B)."""
    return (f'if [ "$1" -eq {tick} ]; then rm -f "$ROOT/tmp/natartos_watchdog.restore"; '
            'echo blocked > "$ROOT/tmp/natartos_watchdog.state"; fi\n')
