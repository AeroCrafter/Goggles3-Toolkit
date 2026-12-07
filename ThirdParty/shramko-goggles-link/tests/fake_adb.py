"""Fake adb for tests: answers shell commands from a model of the goggles, records every call.

Never starts adb and never touches a device. Used in place of deploy_goggles3.Adb.

Model:
  mem       {physical address: byte} read/written by `busybox devmem ADDR 8|32 [VALUE]`
  props     {name: value} returned by `getprop`
  dump      bytes returned by `exec-out busybox dd if=/dev/mem ...` (structural search input)
  stuck     set of addresses whose byte writes are ignored (read-back mismatch)
  enforcing True until the enforcing byte of `selinux_addr` reads 0
  files     {remote path: sha256} set by `push` (local file read), answered by `sha256sum`,
            moved by `mv -f A B`, dropped by `rm -f A`
  corrupt   set of local file names whose pushed copy gets a wrong hash
  ui        {'svc': init.svc.dji_glasses, 'loop': [pid], 'ours': [pid], 'stock': [pid]} answered to
            deploy_goggles3.UI_STATE; `kill -9 <loop>` ends the loop, `kill <ours>` ends that
            dji_glasses (unless 'stubborn': then only kill -9), `start dji_glasses` starts the stock one
            (unless 'no_start'). Default: the stock dji_glasses runs, nothing of ours.
            Optional 'bridge': [pid] answers `echo pid=$(pidof eyepiece_bridge)` (default none: `pid=`).
"""
import hashlib
import re
from pathlib import Path

# /proc/<watchdog pid>/cgroup on fw 01.00.1400 (t2-s-live H7 layout) after and before the move
WD_CGROUP_OUTSIDE = '4:memory:/\n3:cpuset:/\n2:cpuacct:/\n1:cpu:/\n0::/\n'
WD_CGROUP_INSIDE = '4:memory:/\n3:cpuset:/\n2:cpuacct:/uid_0/pid_5009\n1:cpu:/\n0::/\n'


class FakeAdb:
    def __init__(self, mem=None, props=None, dump=b'', stuck=(), selinux_addr=None, handlers=None,
                 files=None, corrupt=(), ui=None):
        self.ui = dict(ui or {'svc': 'running', 'loop': [], 'ours': [], 'stock': ['900']})
        self.files = dict(files or {})
        self.corrupt = set(corrupt)
        self.mem = dict(mem or {})
        self.props = dict(props or {})
        self.dump = dump
        self.stuck = set(stuck)
        self.selinux_addr = selinux_addr
        self.handlers = list(handlers or [])   # [(regex, callable(match) -> str)] tried first
        self.calls = []                        # every shell / exec_out / push / forward, in order
        self.serial = 'FAKE'
        self.watchdog, self.wd_restore, self.wd_stop_requests, self.wd_starts = None, None, 0, 0

    # -- what tests look at --------------------------------------------------------------
    def devmem_writes(self):
        return [c for c in self.calls if re.search(r'busybox devmem 0x[0-9A-Fa-f]+ \d+ 0x', c)]

    # -- model ---------------------------------------------------------------------------
    def _word(self, addr, width):
        n = width // 8
        return sum(self.mem.get(addr + i, 0) << (8 * i) for i in range(n))

    def _enforcing(self):
        if self.selinux_addr is None:
            return True
        return self.mem.get(self.selinux_addr + 1, 1) != 0

    def _devmem(self, m):
        addr, width, value = int(m.group(1), 16), int(m.group(2)), m.group(3)
        if value is None:
            if addr not in self.mem:
                return ''
            return f'0x{self._word(addr, width):0{width // 4}X}\n'
        if addr not in self.stuck:
            v = int(value, 16)
            for i in range(width // 8):
                self.mem[addr + i] = (v >> (8 * i)) & 0xFF
        return ''

    def _ui(self, cmd):
        u = self.ui
        if cmd.startswith('echo svc=$(getprop init.svc.dji_glasses)'):
            return ''.join([f'svc={u["svc"]}\n'] + [f'loop={p}\n' for p in u['loop']]
                           + [f'ours={p}\n' for p in u['ours']] + [f'stock={p}\n' for p in u['stock']])
        m = re.match(r'kill( -9)? ([\d ]+?)(?: 2>/dev/null)?(?:;|$)', cmd)
        if m:
            pids = m.group(2).split()
            u['loop'] = [p for p in u['loop'] if p not in pids]
            if m.group(1) or not u.get('stubborn'):
                u['ours'] = [p for p in u['ours'] if p not in pids]
            rest = re.match(r'rm -f (\S+)$', cmd[m.end():].strip())
            if rest:
                self.files.pop(rest.group(1), None)
            return ''
        if cmd == 'echo pid=$(pidof eyepiece_bridge)':
            # a real shell always prints the pid= line; ui['bridge'] lists running receiver pids
            return 'pid=' + ' '.join(u.get('bridge', [])) + '\n'
        if cmd == 'start dji_glasses':
            if not u.get('no_start'):
                u['svc'], u['stock'] = 'running', ['901']
            return ''
        return None

    def _watchdog_acts(self):
        """What natartos_watchdog.sh act() does (set wd_stuck to make it never finish): bridge gone,
        stock dji_glasses, restore file used once (4 bytes must read 0x01000000, one byte write of 1,
        counted in self.wd_writes), state 'done', or 'blocked' when its write did not read back or the
        state already said 'blocked' (the PC's own write did not read back)."""
        self.ui.update(loop=[], ours=[], svc='running', stock=self.ui['stock'] or ['902'])
        end = 'blocked' if self.watchdog == 'blocked' else 'done'
        if self.wd_restore:
            addr, byte, _want = (int(v, 16) for v in self.wd_restore.split())
            if self._word(addr, 32) == 0x01000000:
                if byte not in self.stuck:      # a stuck byte: the write does not read back
                    self.mem[byte] = 1
                else:
                    end = 'blocked'
                self.wd_writes = getattr(self, 'wd_writes', 0) + 1
        self.wd_restore, self.watchdog = None, end

    def _watchdog(self, cmd):
        """The dead-man watchdog (t1-d): `setsid sh .../natartos_watchdog.sh` starts it (unless
        'watchdog_fails'), deploy_goggles3.WD_STOP ends it, `touch ...stop` is a stop request, `echo '...' >
        ...restore` writes the restore file. State in self.watchdog ('watching' or None), self.wd_restore,
        self.wd_stop_requests, self.wd_starts."""
        if 'setsid sh /data/local/tmp/natartos_watchdog.sh' in cmd:
            self.wd_starts += 1
            if not getattr(self, 'watchdog_fails', False):
                self.watchdog = 'watching'
            return ''
        if '/cgroup' in cmd and 'natartos_watchdog.pid' in cmd:
            # deploy_goggles3.WD_CGROUP_CMD (read-only): self.wd_cgroup is the text of /proc/<pid>/cgroup,
            # or a list of texts answered in turn (the last one repeats); default: outside adbd's group
            if self.watchdog is None:
                return 'cg_nopid\n'
            ans = getattr(self, 'wd_cgroup', WD_CGROUP_OUTSIDE)
            if isinstance(ans, list):
                ans = ans.pop(0) if len(ans) > 1 else ans[0]
            return ans
        if cmd.startswith('cat /data/local/tmp/natartos_watchdog.state'):
            return (self.watchdog or '') + '\n'
        if cmd.endswith('echo watchdog_stopped'):
            # WD_STOP leaves the state file: a finished one ('done'/'blocked') still reads so afterwards
            self.watchdog = self.watchdog if self.watchdog in ('done', 'blocked') else None
            self.wd_restore = None
            return 'watchdog_stopped\n'
        if cmd == 'echo blocked > /data/local/tmp/natartos_watchdog.state':
            self.watchdog = 'blocked'
            return ''
        if cmd == 'touch /data/local/tmp/natartos_watchdog.stop':
            self.wd_stop_requests += 1
            if self.watchdog == 'watching' and not getattr(self, 'wd_stuck', False):
                self._watchdog_acts()
            return ''
        if cmd.endswith('touch /data/local/tmp/natartos_watchdog.alive'):
            self.wd_alive = getattr(self, 'wd_alive', 0) + 1
            return ''
        m = re.match(r"echo '([^']*)' > /data/local/tmp/natartos_watchdog.restore$", cmd)
        if m:
            self.wd_restore = m.group(1)
            return ''
        if cmd == 'rm -f /data/local/tmp/natartos_watchdog.restore':
            self.wd_restore = None
            return ''
        if 'rm -f' in cmd and 'natartos_watchdog.pid' in cmd:
            # natartos_watchdog.sh: once its pid file is gone the watchdog exits WITHOUT acting
            self.watchdog, self.wd_restore = None, None
            return ''
        return None

    # -- Adb interface -------------------------------------------------------------------
    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        for rx, fn in self.handlers:
            m = re.search(rx, cmd)
            if m:
                return fn(m)
        wd = self._watchdog(cmd)
        if wd is not None:
            return wd
        ui = self._ui(cmd)
        if ui is not None:
            return ui
        m = re.search(r'busybox devmem (0x[0-9A-Fa-f]+) (8|16|32)(?: (0x[0-9A-Fa-f]+))?', cmd)
        if m:
            return self._devmem(m)
        m = re.match(r'sha256sum (\S+)', cmd)
        if m:
            h = self.files.get(m.group(1))
            return f'{h}  {m.group(1)}\n' if h else ''
        m = re.match(r'mv -f (\S+) (\S+)$', cmd)
        if m and m.group(1) in self.files:
            self.files[m.group(2)] = self.files.pop(m.group(1))
            return ''
        m = re.match(r'rm -f (\S+)$', cmd)
        if m:
            self.files.pop(m.group(1), None)
            return ''
        if cmd.startswith('getenforce'):
            return 'Enforcing\n1\n' if self._enforcing() else 'Permissive\n0\n'
        if cmd.startswith('getprop'):
            parts = cmd.split()
            if len(parts) > 1 and not parts[1].startswith('2>'):
                return self.props.get(parts[1], '') + '\n'
            return ''.join(f'[{k}]: [{v}]\n' for k, v in self.props.items())
        return ''

    def exec_out(self, cmd, timeout=120):
        self.calls.append('exec-out ' + cmd)
        if 'if=/dev/mem' in cmd:
            return self.dump
        return b''

    def push(self, local, remote):
        self.calls.append(f'push {local} {remote}')
        data = Path(local).read_bytes()
        if Path(local).name in self.corrupt:
            data += b'\0'
        self.files[remote] = hashlib.sha256(data).hexdigest()

    def forward(self, port):
        self.calls.append(f'forward {port}')

    def find_goggles(self):
        return self.serial

    def online(self):
        return True
