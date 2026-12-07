"""u161-quality B1, the page side: the real gui/ui/shell.html (with the real Quality and Home screens) in headless Edge
over a fake window.pywebview.api (u161_quality_fake_api.js next to this file). No goggles, no adb, no USB, no launcher.
home.quality_plan's answer is made by the real gui/home.py from the desktop fixture (one RTX 4080, 5120x1440).

Item 4: a click saves the chip (home.set_settings), the saved chip comes back at the start and reaches Start; a click
made before the saved answer arrives wins. Item 1: one line per chip, the Auto line with its reason, the difference
and what it leads to on a click; the bridge's encoder-test order. Item 2: the running session's settings and last
change. Item 5: the screen line.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest
from settings_guard import real_settings_untouched, real_settings_watch, temp_settings  # noqa: F401  (1.6.3 F5)

from gui import home

LANE = Path(__file__).resolve().parents[1]
UI = LANE / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u161_quality_fake_api.js'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'


@pytest.fixture(scope='module')
def shell():
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    from test_autotune_choice import _analysis
    tmp = Path(tempfile.mkdtemp(prefix='ggl-quality-'))
    with temp_settings(tmp / 'appdata'):           # the autotune's settings.json: none, in tmp on every OS (F5)
        plan = dict(home.receiver_plan((), analysis=_analysis('desktop')), path='receiver', problem='',
                    bridge=home.bridge_plan(), named=None)
        # B2: the manual block as home.quality_plan gives it (values and 'on' come from the fake's file)
        plan['manual'] = {'ranges': home.manual_ranges(plan.pop('encoders'))}
    ui = tmp / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    (ui / 'plan.js').write_text('window.__PLAN = %s;' % json.dumps(plan), encoding='utf-8')
    src = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in src
    (ui / 'shell.html').write_text(src.replace('<script>\n(function(){', '<script src="plan.js"></script>\n<script '
                                               'src="fake.js"></script>\n<script>\n(function(){', 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp, srv.server_address[1], plan
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)


def run(server, scen):
    tmp, port, _ = server
    url = 'http://127.0.0.1:%d/shell.html?scen=%s' % (port, scen)
    r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp / ('edge-' + scen)),
                        '--virtual-time-budget=10000', '--dump-dom', url],
                       capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'<pre id="adv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-500:] + r.stderr[-500:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>'))


# -- item 4 ---------------------------------------------------------------------------------------------------------

def test_item4_the_saved_chip_comes_back_at_the_start_and_reaches_start(shell):
    out = run(shell, 'restore')
    assert (out['chip'], out['prefs']) == ('quality', 'quality'), out
    starts = [c[1] for c in out['calls'] if c[0] == 'start']
    assert starts and starts[0]['preset'] == 'quality', out['calls']
    assert not [c for c in out['calls'] if c[0] == 'set_settings'], out['calls']   # restoring saves nothing


def test_item4_a_click_saves_the_chip(shell):
    out = run(shell, 'click')
    assert (out['chip'], out['prefs']) == ('quality', 'quality'), out
    assert ['set_settings', {'preset': 'quality'}] in out['calls'], out['calls']


def test_item4_a_click_before_the_saved_answer_wins(shell):
    out = run(shell, 'early')                       # saved 'fps' answers 1.5 s late; the person clicked Lowest latency
    assert (out['chip'], out['prefs']) == ('latency', 'latency'), out
    assert ['set_settings', {'preset': 'latency'}] in out['calls'], out['calls']


# -- items 1 and 5 ----------------------------------------------------------------------------------------------------

def test_item1_every_chip_line_and_the_difference_on_a_click(shell):
    out = run(shell, 'click')
    assert out['rows'] == [
        'Auto = Lowest latency on this PC (one graphics card draws the screen and runs games): 100 fps, 30 Mbit/s, '
        'picture buffer: 250 ms, encoder NVENC p1 ull.',
        # review 29 M1: the sender's words; u164-hz F2: 50 Mbit/s gets 151 ms under the 1 MiB rule, not 250
        "Sharpest: 100 fps, 50 Mbit/s, picture buffer: 151 ms (cut to the goggles' 1 MiB limit), encoder NVENC p4 ull",
        'Smooth: 100 fps, 30 Mbit/s, picture buffer: 250 ms, encoder NVENC p1 ull',
        'Lowest latency: 100 fps, 30 Mbit/s, picture buffer: 250 ms, encoder NVENC p1 ull'], out['rows']
    assert out['on_row'].startswith('Sharpest:'), out
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 3)', out     # m3: the device is named
    assert out['diff'] == ('Auto → Sharpest: 30 → 50 Mbit/s, encoder NVENC p1 ull → NVENC p4 ull.'), out
    assert out['led'] == ['Sharper on motion; more data over USB and more work for the encoder.'], out['led']   # u164-vbv: both 250 ms
    assert out['rule'] == ('While streaming, if this PC cannot keep the frame rate or the graphics card reaches 87 °C, '
                           'the program steps down to 50 fps by itself.'), out
    assert out['screen'] == ('Your screen is 5120x1440; the goggles show 1920x1080; the PC shrinks every picture and '
                             'adds black bars (the screen is not 16:9).'), out
    assert ['quality_plan', ''] in out['calls'], out['calls']
    assert not any(re.search(r'\d\s*ms\b', s) and 'delay' in s.lower() for s in out['rows'] + out['led'])  # no delay number


def test_item1_on_the_bridge_the_bridges_own_numbers(shell):
    out = run(shell, 'bridge')
    assert out['rows'] == ["Auto = the bridge's own numbers: 100 fps, 32 Mbit/s.", 'Sharpest: 60 fps, 24 Mbit/s',
                           'Smooth: 100 fps, 24 Mbit/s', 'Lowest latency: 100 fps, 32 Mbit/s'], out['rows']
    assert out['on_row'] == 'Sharpest: 60 fps, 24 Mbit/s', out
    assert out['rule'] == ('If this PC\'s encoder cannot start with these numbers, the bridge tries 60 fps, 16 Mbit/s '
                           'before it sends anything to the goggles.'), out
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 2 / Integra)', out


# review 29 M2: on the bridge Sharpest has fewer pictures with more data each (400,000 vs 320,000 bits): never "less sharp"
def test_r1_M2_bridge_sharpest_is_not_described_as_less_sharp(shell):
    out = run(shell, 'bridgeclick')                 # saved Lowest latency on an Integra, click Sharpest
    assert out['on_row'] == 'Sharpest: 60 fps, 24 Mbit/s', out
    assert out['diff'] and '100 → 60 fps' in out['diff'] and '32 → 24 Mbit/s' in out['diff'], out
    assert not any('less sharp' in s for s in out['led']), out['led']
    assert out['led'] == ['A new picture every 16.7 ms instead of 10 ms.',
                          'More data for each picture: sharper pictures.', 'Less data over USB each second.'], out['led']


# review 29 m2: a refused save puts back the chip the file holds and says why
def test_r1_m2_a_refused_save_shows_why_and_keeps_the_saved_chip(shell):
    out = run(shell, 'savefail')                    # saved Smooth; click Sharpest; the file cannot be written
    assert ['set_settings', {'preset': 'quality'}] in out['calls'], out['calls']
    assert out['save_err'] == 'The quality choice could not be saved: the file is locked', out
    assert (out['chip'], out['prefs']) == ('fps', 'fps'), out
    assert out['on_row'].startswith('Smooth:'), out


# review 29 m3: goggles plugged in while the screen is open: the rows switch to that device's numbers
def test_r1_m3_rows_follow_the_device_plugged_in_while_the_screen_is_open(shell):
    out = run(shell, 'replug')
    assert out['rows'] == ["Auto = the bridge's own numbers: 100 fps, 32 Mbit/s.", 'Sharpest: 60 fps, 24 Mbit/s',
                           'Smooth: 100 fps, 24 Mbit/s', 'Lowest latency: 100 fps, 32 Mbit/s'], out['rows']
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 2 / Integra)', out
    assert len([c for c in out['calls'] if c[0] == 'quality_plan']) >= 2, out['calls']


# -- item 2 -----------------------------------------------------------------------------------------------------------

def test_item2_the_running_settings_and_the_last_change(shell):
    out = run(shell, 'stream')
    change = ('Last change: 100 fps, 30 Mbit/s → 50 fps, 30 Mbit/s: the program stepped down (the PC could not keep '
              'the frame rate, or the graphics card got too hot).')
    chain = "ddagrab on the screen's graphics card, no copy"          # review 29 m4: the chain is shown too
    assert out['now'] == 'Now: 50 fps, 30 Mbit/s, picture buffer: 1, encoder NVENC p1 ull, capture %s. %s' % (
        chain, change), out
    assert out['sets'] == ['Quality choice', 'Lowest latency', 'Frames per second', '50', 'Bitrate', '30 Mbit/s',
                           'Picture buffer', '1', 'Encoder', 'NVENC p1 ull', 'Capture', chain], out
    assert out['sets_change'] == change, out


# -- round 2 minors (review 29) -----------------------------------------------------------------------------------------

def test_r2m1_a_plug_while_the_screen_is_hidden_reads_no_plan_until_the_next_visit(shell):
    out = run(shell, 'hidden')
    names = [c[0] if c[0] != 'mark' else c[1] for c in out['calls']]
    i, j = names.index('plugged'), names.index('visit')
    assert 'quality_plan' not in names[i:j], names           # Home shown: nothing reads GPUs and monitors
    assert 'quality_plan' in names[j:], names               # the visit reads the plan for the new device
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 2 / Integra)', out


def test_r2m2_a_bridge_device_without_a_usb_name_is_said_on_the_quality_screen(shell):
    out = run(shell, 'noname')
    assert out['noname'] == ('These goggles give no USB name: the Quality choice and the manual settings do not reach '
                             'them, the bridge starts with its own numbers.'), out
    assert run(shell, 'bridge')['noname'] is None


# -- B2: manual settings --------------------------------------------------------------------------------------------------

def test_b2_manual_settings_offer_only_the_ranges_warn_and_say_which_wins(shell):
    out = run(shell, 'click')
    man = out['man']
    assert sorted(man) == sorted(['pic-man-receiver-' + k for k in ('fps', 'mbit', 'vbv_frames', 'keyframe_s',
                                                                   'encoder', 'capture')]
                                 + ['pic-man-bridge-' + k for k in ('fps', 'mbit', 'encoder', 'capture')])
    assert man['pic-man-receiver-mbit']['options'] == ['Auto', '20', '22.5', '25', '30', '35', '40', '45', '50', '55',
                                                       '60']
    assert man['pic-man-receiver-encoder']['options'] == ['Auto', 'NVENC', 'x264']       # this PC's encoders only
    assert man['pic-man-bridge-mbit']['options'] == ['Auto', '8', '10', '12', '16', '20', '24', '30', '32', '40']
    assert man['pic-man-bridge-encoder']['options'] == ['Auto', 'NVENC']
    assert man['pic-man-bridge-capture']['options'] == ['Auto', 'ddagrab', 'gfxcapture']
    assert all(m['value'] == '' for m in man.values()), man                               # all Auto
    assert man['pic-man-receiver-keyframe_s']['label'] == 'Keyframe every, seconds'
    assert 'If a value is wrong the goggles may show nothing. Back to defaults returns the automatic settings.' in \
        out['man_text']
    assert 'Manual values win over the Quality choice; what you leave on Auto follows the Quality choice.' in \
        out['man_text']
    assert not re.search(r'56[,.]?000|frame cap|VBV', out['man_text']), out['man_text']
    assert (out['plan_manual'], out['home_manual']) == (None, None)
    # no free text (u162-res: the one checkbox of the 1920x1080 toggle is a choice, not text)
    inputs = re.findall(r'<input[^>]*>', (UI / 'screens' / 'picture.html').read_text(encoding='utf-8'))
    assert all('type="checkbox"' in i for i in inputs), inputs


def test_b2_save_sends_the_picked_values_and_home_marks_manual_settings_on(shell):
    out = run(shell, 'manual')
    sent = [c[1] for c in out['calls'] if c[0] == 'set_settings']
    assert sent == [{'manual': {'receiver': {'fps': None, 'mbit': 22.5, 'vbv_frames': None, 'keyframe_s': 2,
                                             'encoder': None, 'capture': None},
                                'bridge': {'fps': 100, 'mbit': 40, 'encoder': None, 'capture': None}}}], sent
    assert out['man_msg'] == 'Saved. Used at the next Start.', out
    assert out['home_manual'] and 'Manual settings on' in out['home_manual'], out
    assert out['plan_manual'] == ('Manual settings are on: they win over these choices, and the numbers above include '
                                  'them.'), out
    names = [c[0] for c in out['calls']]
    assert 'quality_plan' in names[names.index('set_settings'):], names                  # the rows are read again


def test_b2_a_refused_value_shows_the_reason_and_no_mark(shell):
    out = run(shell, 'manualfail')
    assert out['man_msg'] == 'This value is not one the window offers: 70.', out
    assert out['home_manual'] is None, out


def test_b2_values_set_by_hand_show_as_they_are_and_home_shows_the_mark_at_the_start(shell):
    out = run(shell, 'manualon')                    # the file holds 30 Mbit/s and a keyframe every 10 s (by hand)
    assert out['home_manual'] and 'Manual settings on' in out['home_manual'], out     # Home, Quality never visited
    assert out['man']['pic-man-receiver-mbit']['value'] == '30', out['man']
    kf = out['man']['pic-man-receiver-keyframe_s']
    assert kf['value'] == '10' and kf['options'][-1] == '10 (written into the file by hand)', kf
    assert out['plan_manual'], out


def test_b2_back_to_defaults_sends_null_and_the_mark_goes(shell):
    out = run(shell, 'manualreset')
    assert ['set_settings', {'manual': None}] in out['calls'], out['calls']
    assert out['man_msg'] == 'Back to the automatic settings. Used at the next Start.', out
    assert (out['home_manual'], out['plan_manual']) == (None, None), out
    assert all(m['value'] == '' for m in out['man'].values()), out['man']
