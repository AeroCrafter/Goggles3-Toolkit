"""Review of the gate-4 fix: WD_STOP waits for an acting watchdog, patterns with or without a separator."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for sub in ('orchestrator', 'tests'):
    p = str(REPO / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import deploy_goggles3 as dg                      # noqa: E402
from watchdog_harness import find_sh               # noqa: E402

needs_sh = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell')


def _wd_stop_in_fake(root, state='acting'):
    """WD_STOP against a fake /proc and state file; kill/sleep/rm are recorded, nothing real is touched.
    The third sleep turns the state to 'done'. Reading /proc/17/cmdline removes pid 17 (a short-lived fork)."""
    r = root.as_posix()
    (root / 'state').write_text(state + '\n')
    prelude = (
        f'R={r}; '
        'pidof() { command cat "$R/pidof_$1"; }; '
        'rm() { :; }; '
        'sleep() { echo s >> "$R/sleeps"; n=$(( $(wc -l < "$R/sleeps") )); '
        '[ "$n" -ge 3 ] && echo done > "$R/state"; return 0; }; '
        'kill() { if [ "$1" = -0 ]; then shift; for x in "$@"; do [ -d "$R/proc/$x" ] || return 1; done; '
        'return 0; fi; n=0; [ -f "$R/sleeps" ] && n=$(( $(wc -l < "$R/sleeps") )); '
        'echo "kill $* after $n" >> "$R/kills"; return 0; }; '
        'cat() { command cat "$@"; rc=$?; case "$1" in "$R/proc/17/cmdline") command rm -rf "$R/proc/17";; esac; '
        'return $rc; }; ')
    script = prelude + dg.WD_STOP.replace(dg.WD_STATE, f'{r}/state').replace('/proc/', f'{r}/proc/')
    return subprocess.run([find_sh(), '-c', script], capture_output=True, text=True, timeout=60)


def _kills(root):
    f = root / 'kills'
    return f.read_text().splitlines() if f.exists() else []


@needs_sh
def test_wd_stop_waits_while_the_watchdog_acts_even_if_a_fork_of_it_exits(tmp_path):
    for pid in ('11', '17'):
        (tmp_path / 'proc' / pid).mkdir(parents=True)
        (tmp_path / 'proc' / pid / 'cmdline').write_bytes(b'sh\0/data/local/tmp/natartos_watchdog.sh\0')
    (tmp_path / 'pidof_sh').write_text('11 17\n')
    r = _wd_stop_in_fake(tmp_path)
    assert 'watchdog_stopped' in r.stdout, r.stderr
    kills = _kills(tmp_path)
    assert kills and all(int(k.rsplit(' ', 1)[1]) >= 3 for k in kills), kills


@needs_sh
@pytest.mark.parametrize('cmd, hit', [
    (b'sh /data/local/tmp/natartos_watchdog.sh', True),        # the shell keeps a separator
    (b'sh/data/local/tmp/natartos_watchdog.sh', True),         # NULs dropped, words glued
    (b'sh -c cat /data/local/tmp/natartos_watchdog.sh', False),
    (b'sh-ccat /data/local/tmp/natartos_watchdog.sh', False),
])
def test_wd_stop_finds_our_watchdog_glued_or_with_a_separator(tmp_path, cmd, hit):
    (tmp_path / 'proc' / '11').mkdir(parents=True)
    (tmp_path / 'proc' / '11' / 'cmdline').write_bytes(cmd)
    (tmp_path / 'pidof_sh').write_text('11\n')
    r = _wd_stop_in_fake(tmp_path, state='watching')
    assert 'watchdog_stopped' in r.stdout, r.stderr
    assert [k.rsplit(' after', 1)[0] for k in _kills(tmp_path)] == (['kill -9 11'] if hit else [])


WD_TEXT = (REPO / 'goggles-mods/dist/natartos_watchdog.sh').read_text(encoding='utf-8')


def _case_pattern(func):
    m = re.search(func + r'\(\) \{.*?case "\$\(cmdline "\$[p1]"\)" in (\S+)\)', WD_TEXT, re.S)
    assert m, func
    return m.group(1)


@needs_sh
@pytest.mark.parametrize('func, cmd, hit', [
    ('inject_loops', b'sh /vendor/natartos/inject.sh', True),
    ('inject_loops', b'sh/vendor/natartos/inject.sh', True),
    ('inject_loops', b'sh -c cat /vendor/natartos/inject.sh', False),
    ('is_watchdog', b'sh /data/local/tmp/natartos_watchdog.sh', True),
    ('is_watchdog', b'sh/data/local/tmp/natartos_watchdog.sh', True),
    ('is_watchdog', b'sh -c cat /data/local/tmp/natartos_watchdog.sh', False),
])
def test_watchdog_patterns_match_glued_or_with_a_separator(tmp_path, func, cmd, hit):
    f = tmp_path / 'c'
    f.write_bytes(cmd)
    script = f'case "$(cat {f.as_posix()})" in {_case_pattern(func)}) echo hit;; *) echo miss;; esac'
    r = subprocess.run([find_sh(), '-c', script], capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == ('hit' if hit else 'miss')


DOCS = ['README.md', 'SECURITY.md', 'docs/FAQ.md', 'docs/releases/1.3.0.md', 'docs/warnings.md']


def _sentences(path):
    t = re.sub(r'\s+', ' ', (REPO / path).read_text(encoding='utf-8'))
    return re.split(r'(?<=[.!?])\s', t)


def test_a_pc_crash_is_not_put_with_the_killed_process():
    """A PC crash is the lost-link case (about a minute), not tried live; only a killed process took ~24 s."""
    bad = [f'{p}: {s[:160]}' for p in DOCS for s in _sentences(p)
           if 'half a minute' in s and re.search(r'crash', s, re.I)]
    assert bad == []


def test_unmeasured_cases_are_not_called_measured():
    """Measured live: closed window, killed program, lost link. Not: pulled cable, sleeping PC, PC crash."""
    bad = [f'{p}: {s[:160]}' for p in DOCS for s in _sentences(p)
           if re.search(r'measured', s, re.I) and re.search(r'pulled cable|cable pulled|sleeping PC|crash', s)
           and not re.search(r'\bnot\b', s)]
    assert bad == []


@needs_sh
def test_wd_stop_does_not_wait_when_every_watchdog_pid_is_gone(tmp_path):
    (tmp_path / 'proc' / '17').mkdir(parents=True)
    (tmp_path / 'proc' / '17' / 'cmdline').write_bytes(b'sh\0/data/local/tmp/natartos_watchdog.sh\0')
    (tmp_path / 'pidof_sh').write_text('17\n')
    r = _wd_stop_in_fake(tmp_path)
    assert 'watchdog_stopped' in r.stdout, r.stderr
    assert [k.rsplit(' ', 1)[1] for k in _kills(tmp_path)] == ['0']
