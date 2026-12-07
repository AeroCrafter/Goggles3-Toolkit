#!/usr/bin/env python3
"""Run the lane/CI gates G1-G6 and the relative-link check; one line per gate.

  python -X utf8 scripts/gates.py                       # all gates
  python -X utf8 scripts/gates.py --only G1,G4          # a subset
  python -X utf8 scripts/gates.py --skip G2 --base origin/main

G1 DUML self-check, G2 sender self-test (needs ffmpeg), G3 simulated waiting scenes,
G4 unit tests, G5 ruff, G6 injection scan of BASE...HEAD, LINKS relative links in
the top-level and docs/ Markdown files (docs/wip/ excluded).
G9 (opt-in, --with-g9) latency probe on the fake target: segment A p95 <= 40 ms; needs a desktop session
and a GPU, so not on hosted CI runners. It opens no USB device.
G7 (build) and G8 (live goggles) are the lead's and are not run here. Nothing here opens USB
devices or calls adb against a device. Full output of each gate goes to logs/gates/<gate>.log.
Exit code 0 only when every selected gate passed. A failed gate also prints its failed tests (pytest's
FAILED/ERROR lines) and the last lines of its log; a gate longer than --timeout (default 900 s) is ended
with its whole process tree and names the last test it started.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def gate_commands(base: str) -> dict[str, list[str]]:
    return {
        'G1': [PY, '-X', 'utf8', 'orchestrator/duml.py'],
        'G2': [PY, '-X', 'utf8', 'eyepiece-pc/selftest.py', '--source', 'test', '--frames', '300',
               '--encoder', 'libx264'],
        'G3': [PY, '-X', 'utf8', 'scripts/simulate_waiting.py'],
        # -v: the log names each test as it starts (a time limit then names the hung one); a test longer
        # than 300 s also dumps every thread's stack into the log (faulthandler_timeout)
        'G4': [PY, '-X', 'utf8', '-m', 'pytest', '-v', '-o', 'faulthandler_timeout=300', 'tests'],
        'G5': [PY, '-m', 'ruff', 'check', '.'],
        'G6': [PY, '-X', 'utf8', 'scripts/scan_injection.py', '--diff', f'{base}...HEAD'],
        # G9 is opt-in (--with-g9 or --only G9): needs a desktop session and a GPU, fake receiver only.
        'G9': [PY, '-X', 'utf8', 'tools/latprobe/latprobe.py', '--target', 'fake', '--seconds', '20',
               '--max-p95', '40'],
    }


_LINK = re.compile(r'\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')


def markdown_files() -> list[Path]:
    files = sorted(ROOT.glob('*.md'))
    files += sorted(p for p in (ROOT / 'docs').rglob('*.md')
                    if 'wip' not in p.relative_to(ROOT / 'docs').parts)
    return files


def check_links() -> tuple[int, list[str]]:
    """Return (rc, report lines): rc 1 when a relative link points at a missing path."""
    missing = []
    for md in markdown_files():
        text = md.read_text(encoding='utf-8', errors='replace')
        text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
        for m in _LINK.finditer(text):
            target = m.group(1)
            if re.match(r'^[a-z][a-z0-9+.-]*:', target, re.IGNORECASE) or target.startswith('#'):
                continue
            path = target.split('#', 1)[0].split('?', 1)[0]
            if not path:
                continue
            dest = (ROOT / path.lstrip('/')) if path.startswith('/') else (md.parent / path)
            if not dest.exists():
                missing.append(f'{md.relative_to(ROOT).as_posix()}: {target}')
    return (1 if missing else 0), missing


def last_line(text: str) -> str:
    for ln in reversed(text.strip().splitlines()):
        if ln.strip():
            return ln.strip()[:100]
    return ''


_NODE = re.compile(r'^(\S+\.py::\S+)')
_FAILED = re.compile(r'^(FAILED|ERROR) \S')
TAIL_LINES = 15


def failed_tests(text: str) -> list[str]:
    """The 'FAILED x::y - why' / 'ERROR x::y' lines of pytest's short summary, each cut to 200 characters."""
    return [ln.rstrip()[:200] for ln in text.splitlines() if _FAILED.match(ln)]


def last_test(text: str) -> str:
    """The last test node id pytest -v started (on a time limit: the test that hung, or the one before it)."""
    for ln in reversed(text.splitlines()):
        m = _NODE.match(ln.strip())
        if m:
            return m.group(1)
    return ''


def _kill_tree(p: subprocess.Popen) -> None:
    """End the gate process and every child it started (a hung test may own its own children)."""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], check=False, capture_output=True,
                           timeout=30)
        else:
            import signal
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        p.kill()
        p.wait(10)
    except (OSError, subprocess.SubprocessError):
        pass


def run_gate(cmd: list[str], log: Path, env: dict, timeout: float) -> tuple[int, str, bool]:
    """Run one gate with its output in `log` (a file, not a pipe: a grandchild that keeps a pipe open could
    hold the gate forever). Returns (rc, output, timed_out); on the time limit the whole tree is ended, rc 124."""
    with open(log, 'w', encoding='utf-8', errors='replace') as f:
        kw = {} if os.name == 'nt' else {'start_new_session': True}
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=env, **kw)
        try:
            rc, timed_out = p.wait(timeout), False
        except subprocess.TimeoutExpired:
            _kill_tree(p)
            rc, timed_out = 124, True
    return rc, log.read_text(encoding='utf-8', errors='replace'), timed_out


def failure_report(name: str, out: str, timed_out: bool, timeout: float) -> list[str]:
    """Lines printed under a failed gate: the time limit with the running test, the failed tests, the tail."""
    lines = []
    if timed_out:
        t = last_test(out)
        lines.append(f'  {name} hit its time limit of {timeout:g} s' + (f'; last test started: {t}' if t else ''))
    lines += ['  ' + ln for ln in failed_tests(out)]
    tail = [ln.rstrip()[:200] for ln in out.rstrip().splitlines()[-TAIL_LINES:]]
    lines.append(f'  --- last {len(tail)} lines of logs/gates/{name}.log ---')
    lines += ['  | ' + ln for ln in tail]
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--only', help='comma list, e.g. G1,G4,LINKS')
    ap.add_argument('--skip', default='', help='comma list of gates to skip')
    ap.add_argument('--with-g9', action='store_true', help='also run G9 (latprobe, fake target; needs desktop + GPU)')
    ap.add_argument('--base', default='origin/main', help='base ref for G6 (default origin/main)')
    ap.add_argument('--timeout', type=float, default=900.0,
                    help='time limit of one gate in seconds (default 900); the gate fails with the last test named')
    a = ap.parse_args(argv)

    cmds = gate_commands(a.base)
    names = [n for n in cmds if n != 'G9' or a.with_g9] + ['LINKS']
    if a.only and 'G9' in a.only.upper().split(','):
        names = [n for n in cmds] + ['LINKS']
    if a.only:
        names = [n for n in names if n in a.only.upper().split(',')]
    skip = set(a.skip.upper().split(',')) - {''}
    logdir = ROOT / 'logs' / 'gates'
    logdir.mkdir(parents=True, exist_ok=True)
    # unbuffered: on a time limit the log already holds the node id of the test that hung
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1')

    failed = []
    for name in names:
        if name in skip:
            print(f'{name:<5} SKIP')
            continue
        t0 = time.time()
        timed_out = False
        log = logdir / f'{name}.log'
        if name == 'LINKS':
            rc, report = check_links()
            out = '\n'.join(report) + f'\n{len(report)} missing relative link(s)\n'
            log.write_text(out, encoding='utf-8')
        else:
            rc, out, timed_out = run_gate(cmds[name], log, env, a.timeout)
        verdict = 'PASS' if rc == 0 else 'FAIL'
        if rc:
            failed.append(name)
        print(f'{name:<5} {verdict} rc={rc} {time.time() - t0:4.1f}s  {last_line(out)}', flush=True)
        if rc:
            print('\n'.join(failure_report(name, out, timed_out, a.timeout)), flush=True)
    ran = len([n for n in names if n not in skip])
    tail = (' (' + ', '.join(failed) + ')') if failed else ''
    print(f'gates: {ran} run, {len(failed)} failed{tail}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
