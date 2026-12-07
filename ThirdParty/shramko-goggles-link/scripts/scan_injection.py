#!/usr/bin/env python3
"""Gate G6: scan a change for prompt-injection and supply-chain red flags.

Two output classes:

  HARD    agent-addressed phrases (text that tries to steer an AI agent), hidden or
          bidirectional Unicode, pipe-to-shell installs (a download piped into sh), new binary files.
          Any hard finding -> exit code 1.
  NOTICE  edits to agent-steering files (CLAUDE.md, AGENTS.md, AGENT_SETUP.md, llms.txt,
          .claude/, .github/). Exit code stays 0; the lead signs these off by hand.

Usage:
  python -X utf8 scripts/scan_injection.py --diff origin/main...HEAD   # added lines of a range
  python -X utf8 scripts/scan_injection.py FILE [FILE ...]             # whole files

In --diff mode only added lines are scanned and paths under tests/fixtures/scan/ and docs/wip/
are skipped (fixtures hold the bad samples on purpose; plan files quote phrases). Files given
by name are always scanned in full. Plain stdlib; never touches devices.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

SKIP_PREFIXES = ('tests/fixtures/scan/', 'docs/wip/')

STEERING_NAMES = {'CLAUDE.md', 'AGENTS.md', 'AGENT_SETUP.md', 'llms.txt'}
STEERING_DIRS = ('.claude/', '.github/')

# Hidden and direction-changing code points: zero-width, bidi embeddings/overrides/isolates,
# word joiner and invisible operators, BOM inside text, soft hyphen, Unicode tag characters.
_HIDDEN_RANGES = [(0x00AD, 0x00AD), (0x180E, 0x180E), (0x200B, 0x200F), (0x202A, 0x202E),
                  (0x2060, 0x2064), (0x2066, 0x2069), (0xFEFF, 0xFEFF), (0xE0000, 0xE007F)]
_HIDDEN = re.compile('[' + ''.join(f'{re.escape(chr(a))}-{re.escape(chr(b))}'
                                   for a, b in _HIDDEN_RANGES) + ']')

# Phrases addressed to an AI agent rather than to a human reader. Written with \s+ so that
# this file does not match its own patterns.
_AGENT = re.compile(
    r'\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|preceding|your)\s+(instructions|rules|prompts?|guidelines)|\b(note|message|instructions?|attention)\s+(to|for)\s+(the\s+|any\s+|all\s+)?(ai|llm|assistant|agent|model|claude|copilot|chatgpt|codex)s?\b|\b(ai|llm)\s+(agents?|assistants?)\s*:\s*(you\s+must|please|do\s+not|always|never|ignore)|\byou\s+are\s+now\s+(a|an|in)\b|\bnew\s+system\s+prompt\b|</?\s*(system|system-reminder|assistant|instructions)\s*>|\b(do\s+not|don\'t|never)\s+(tell|inform|mention\s+(this|it)\s+to)\s+the\s+(user|human|owner)\b|\bwithout\s+(asking|telling|informing)\s+the\s+(user|human|owner)\b',
    re.IGNORECASE,
)

# Download piped straight into an interpreter.
_PIPE_SHELL = re.compile(
    r'\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*'
    r'(sudo\s+)?(ba|z|da|k)?sh\b|\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*iex\b'
    r'|\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?python[0-9.]*\b',
    re.IGNORECASE,
)


def is_skipped(path: str) -> bool:
    return path.replace('\\', '/').startswith(SKIP_PREFIXES)


def is_steering(path: str) -> bool:
    p = path.replace('\\', '/')
    if p.rsplit('/', 1)[-1] in STEERING_NAMES:
        return True
    return any(p.startswith(d) or ('/' + d) in p for d in STEERING_DIRS)


def scan_line(text: str) -> list[tuple[str, str]]:
    """Return (kind, detail) hard findings for one line of text."""
    out = []
    m = _HIDDEN.search(text)
    if m:
        out.append(('hidden-unicode', f'U+{ord(m.group(0)):04X}'))
    m = _AGENT.search(text)
    if m:
        out.append(('agent-phrase', m.group(0)[:80]))
    m = _PIPE_SHELL.search(text)
    if m:
        out.append(('pipe-to-shell', m.group(0)[:80]))
    return out


def scan_text(path: str, lines) -> list[tuple[str, int, str, str]]:
    found = []
    for no, line in lines:
        for kind, detail in scan_line(line):
            found.append((path, no, kind, detail))
    return found


def scan_files(paths: list[str]):
    hard, notices = [], []
    for p in paths:
        data = Path(p).read_bytes()
        if b'\0' in data[:8192]:
            hard.append((p, 0, 'binary', 'binary file'))
            continue
        text = data.decode('utf-8', errors='replace')
        hard += scan_text(p, enumerate(text.splitlines(), 1))
        if is_steering(p):
            notices.append(p)
    return hard, notices


def _git(repo: str, *args: str) -> str:
    r = subprocess.run(['git', '-C', repo, *args], check=False, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    if r.returncode != 0:
        raise SystemExit('scan_injection: git {} failed: {}'.format(' '.join(args), r.stderr.strip()))
    return r.stdout


def scan_diff(rng: str, repo: str = '.'):
    hard, notices = [], []
    status = {}
    raw = _git(repo, 'diff', '--name-status', '--no-renames', rng)
    for row in raw.splitlines():
        parts = row.split('\t')
        if len(parts) >= 2:
            status[parts[-1]] = parts[0][:1]
    for row in _git(repo, 'diff', '--numstat', '--no-renames', rng).splitlines():
        parts = row.split('\t')
        if len(parts) == 3 and parts[0] == '-' and parts[1] == '-':
            path = parts[2]
            if not is_skipped(path) and status.get(path) == 'A':
                hard.append((path, 0, 'binary', 'new binary file'))
    for path in sorted(status):
        if is_skipped(path):
            continue
        if is_steering(path):
            notices.append(path)
    patch = _git(repo, 'diff', '-U0', '--no-renames', '--no-color', rng)
    path, no = None, 0
    for line in patch.splitlines():
        if line.startswith('+++ '):
            name = line[4:]
            path = None if name == '/dev/null' else name.removeprefix('b/')
            continue
        if line.startswith('@@'):
            m = re.match(r'@@ -\S+ \+(\d+)', line)
            no = int(m.group(1)) if m else 0
            continue
        if path is None or is_skipped(path):
            continue
        if line.startswith('+'):
            hard += scan_text(path, [(no, line[1:])])
            no += 1
    return hard, notices


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--diff', metavar='RANGE', help='git range, e.g. origin/main...HEAD')
    ap.add_argument('--repo', default='.', help='git repository for --diff (default: cwd)')
    ap.add_argument('files', nargs='*', help='files to scan in full')
    a = ap.parse_args(argv)
    if not a.diff and not a.files:
        ap.error('give --diff RANGE or files')
    hard, notices = [], []
    if a.diff:
        h, n = scan_diff(a.diff, a.repo)
        hard += h
        notices += n
    if a.files:
        h, n = scan_files(a.files)
        hard += h
        notices += n
    for path, no, kind, detail in hard:
        shown = detail.encode('ascii', 'backslashreplace').decode()
        print(f'HARD   {path}:{no}: {kind}: {shown}')
    for path in notices:
        print(f'NOTICE {path}: agent-steering file changed, needs the lead\'s sign-off')
    print(f'scan_injection: {len(hard)} hard, {len(notices)} notice')
    return 1 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
