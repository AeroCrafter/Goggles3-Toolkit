"""No /proc/<pid>/ file is ever given to tr on the goggles (live gate 4, 2026-12-02, defect A).

toybox tr 0.7.6 on the goggles spins forever at ~94 % of a core when the process behind /proc/<pid>/cmdline
exits between the shell's open and tr's read; WD_STOP hung that way for 20 minutes. Every scan now reads
the file with the command substitution of cat inside a case. The shell drops the NUL bytes, so the words
arrive glued (`sh /x/y.sh` -> `sh/x/y.sh`) and every pattern is written without a separator. The cases
below give the fake command lines NUL separated, as the kernel does."""
import re
import subprocess
from pathlib import Path

import pytest

import deploy_goggles3 as dg
from watchdog_harness import WD_PID_OTHER, Goggles, drop_client_at, find_sh

REPO = Path(__file__).resolve().parents[1]
# tr reading a /proc file or $PROC (the watchdog's /proc in the harness) by redirect, or fed by a pipe from it
TR_ON_PROC = (re.compile(r'\btr\b[^;|&\n]*<\s*["\']?(/proc|\$\{?PROC)'),
              re.compile(r'(/proc|\$\{?PROC)[^;\n]*\|\s*tr\b'))

needs_sh = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')


def _sources():
    yield from sorted((REPO / 'orchestrator').glob('*.py'))
    yield from sorted((REPO / 'goggles-mods' / 'dist').glob('*.sh'))


def test_no_proc_file_is_given_to_tr():
    found = []
    for path in _sources():
        for n, line in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            if line.lstrip().startswith('#'):
                continue
            if any(rx.search(line) for rx in TR_ON_PROC):
                found.append(f'{path.relative_to(REPO)}:{n}: {line.strip()}')
    for name in ('WD_STOP', 'UI_STATE', 'WD_STOP_REQUEST', 'WD_ALIVE'):
        text = getattr(dg, name, '')
        if any(rx.search(text) for rx in TR_ON_PROC):
            found.append(f'deploy_goggles3.{name}')
    assert found == []


@needs_sh
def test_wd_stop_kills_only_our_watchdog_with_nul_separated_cmdlines(tmp_path):
    proc = tmp_path / 'proc'
    lines = {
        '11': b'sh\0/data/local/tmp/natartos_watchdog.sh\0',                  # ours, as setsid sh starts it
        '12': b'sh\0-c\0cat /data/local/tmp/natartos_watchdog.sh\0',          # a foreign adb shell
        '13': b'sh\0-c\0' + dg.WD_STOP.encode() + b'\0',                      # another copy of this stop
        '15': b'/system/bin/sh\0/data/local/tmp/natartos_watchdog.sh\0',      # ours, full path of sh
        '16': b'sh\0/data/local/tmp/natartos_watchdog.sh.old\0',              # not our file
    }
    for pid, data in lines.items():
        (proc / pid).mkdir(parents=True)
        (proc / pid / 'cmdline').write_bytes(data)
    (tmp_path / 'pidof_sh').write_text('11 12 13 14 15 16\n')                # 14 exited: no /proc entry
    root = tmp_path.as_posix()
    prelude = (f'R={root}; pidof() {{ cat "$R/pidof_$1"; }}; '
               'kill() { echo "kill $*" >> "$R/kills"; return 1; }; ')
    script = prelude + dg.WD_STOP.replace('/proc/', f'{root}/proc/')
    r = subprocess.run([find_sh(), '-c', script], capture_output=True, text=True, timeout=60)
    assert 'watchdog_stopped' in r.stdout, r.stderr
    kills = (tmp_path / 'kills').read_text().splitlines()
    assert kills == ['kill -9 11 15']


@needs_sh
def test_watchdog_kills_only_the_real_inject_loop_with_glued_cmdlines(tmp_path):
    g = Goggles(tmp_path)
    g.proc_entry('701', 'sh\0-c\0cat /vendor/natartos/inject.sh\0')         # a foreign adb shell
    g.proc_entry('703', 'sh\0/vendor/natartos/inject.sh.bak\0')
    g.put('sim/pidof_sh', '700\n701\n702\n703\n')                            # 702 exited: no /proc entry
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0, r.stderr
    kills = [c for c in g.calls() if c.startswith('kill -9')]
    assert kills == ['kill -9 700'], g.calls()


@needs_sh
def test_foreign_process_in_the_pid_file_is_not_taken_for_a_watchdog(tmp_path):
    g = Goggles(tmp_path)
    g.proc_entry(WD_PID_OTHER, 'sh\0-c\0cat /data/local/tmp/natartos_watchdog.sh\0')
    g.put('tmp/natartos_watchdog.pid', WD_PID_OTHER + '\n')
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert 'another watchdog runs' not in g.log()
