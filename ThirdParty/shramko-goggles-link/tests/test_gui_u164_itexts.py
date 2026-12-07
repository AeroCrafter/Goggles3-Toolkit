"""Train 164, lane u164-itexts I4: the Simulator tab's Integra "before Start" hint also stays after a Stop (state
'ended'), so the second Start has the same guidance. The page's own 'state' handler is cut out of sim.html and run in
node with stubs (skipped without node); nothing touches goggles."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SIM = Path(__file__).resolve().parent.parent / 'gui' / 'ui' / 'screens' / 'sim.html'
NODE = shutil.which('node')

DRIVER = """
const els = {};
const $ = id => els[id] || (els[id] = {textContent: '', hidden: true});
let handler = null; let g3ready = false;
const ggl = {on: (n, fn) => { if (n === 'state') handler = fn; }};
%s
const out = [];
for (const ev of %s) { handler(ev); out.push([$('sim-hint-text').textContent, $('sim-hint').hidden]); }
console.log(JSON.stringify(out));
"""
BEFORE = 'Before Start: open More > DJI Virtual Flight on the goggles.'
READY = {'state': 'ready', 'status': {'path': 'bridge', 'risk': False, 'before': BEFORE, 'device': 'DJI Goggles Integra'}}


def _handler_source():
    html = SIM.read_text(encoding='utf-8')
    m = re.search(r"(let bridgeBefore = '';\s*ggl\.on\('state'.*?\n    \}, true\);)", html, re.S)
    assert m, 'the state handler of sim.html moved'
    return m.group(1)


def _run(events):
    r = subprocess.run([NODE, '-e', DRIVER % (_handler_source(), json.dumps(events))], capture_output=True,
                       text=True, encoding='utf-8', timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_i4_integra_hint_stays_after_a_stop_and_goes_while_it_runs():
    out = _run([READY,
                {'state': 'starting', 'status': {}},
                {'state': 'picture', 'status': {}},
                {'state': 'ended', 'status': {'text': 'Stopped.'}},
                {'state': 'starting', 'status': {}}])
    assert out[0] == [BEFORE, False]                    # ready: as before
    assert out[1][1] is True and out[2][1] is True      # a running session: no hint
    assert out[3] == [BEFORE, False]                    # after the Stop: the same guidance
    assert out[4][1] is True


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_i4_no_hint_after_a_stop_when_the_goggles_were_not_an_integra():
    out = _run([{'state': 'ready', 'status': {'path': None, 'device': 'DJI Goggles 3'}},
                {'state': 'ended', 'status': {'text': 'Stopped.'}}])
    assert out[1][1] is True
