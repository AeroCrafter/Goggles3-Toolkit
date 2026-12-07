"""Review 29, lane u161-quality stage B1, round 2: review + goggles-safety adversary tests (fix e864289..2b27e53).

All tests here are GUARDS of the round-1 majors (they pass on 2b27e53); a failure is a regression of M1, M2 or A.
- M1: the sender's ffmpeg encoder arguments are byte-identical to e864289 (old module loaded from git, own grid +
  seeded fuzz, independent of the worker's 12,672-input scratch check), and the sender diff touches only
  `encoder_words` / `_encoder_args`.
- A: a chip's flags leave the window only with `--goggles <bus name>` that the launcher's own `winpnp.pick_device`
  resolves to that bridge device; a Goggles 3 alone at launch is never taken (the bridge's wait keeps waiting), a
  selected Goggles 3 or a stale selection gets no chip flag.
- M2: the new texts exist in en/ru/uk/pl with the same placeholders.

Fakes only (tests/fake_pnp nodes, a fake session, a temp settings file). No launcher run, no adb, no USB, no goggles.

Copied into the lane's tests in stage B2 (from review-29/quality/test_u161_quality_r2.py, names kept): ROOT is this
checkout (GGL_LANE still overrides it, e.g. for a negative control on an older clone).

  C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider tests/test_gui_u161_quality_r2.py
"""
import ast
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get('GGL_LANE') or Path(__file__).resolve().parents[1])
OLD = os.environ.get('GGL_OLD_REF', 'e864289')
sys.path[:0] = [str(ROOT), str(ROOT / 'orchestrator'), str(ROOT / 'eyepiece-pc'), str(ROOT / 'tests')]

import shramko_goggles_link  # noqa: E402,F401  (import only: puts orchestrator/ and eyepiece-pc/ on sys.path)
import bridge_goggles2 as bridge  # noqa: E402
import device_profiles  # noqa: E402
import eyepiece_pc  # noqa: E402
import settings as settings_mod  # noqa: E402
import winpnp  # noqa: E402
from fake_pnp import stock_mode  # noqa: E402
from gui import home, i18n  # noqa: E402
from test_gui_goggles import INTEGRA_BUS, integra_nodes, make_api  # noqa: E402
from test_gui_u161_integra import _home  # noqa: E402

G3_BUS = 'Goggles3-753XN9N702FSPF'
CHIP = ['--fps=60', '--bridge-bitrate-mbps=24']          # BRIDGE_CHIPS['quality']


def g3_nodes():
    return stock_mode('753XN9N702FSPF', G3_BUS, 'a1')


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    real = settings_mod.settings_path()
    before = real.stat().st_mtime_ns if real.exists() else None
    base = tmp_path / 'ggl-settings'
    real_i18n = i18n.settings_path
    monkeypatch.setattr(i18n, 'settings_path', lambda b=None: real_i18n(base if b is None else b))
    monkeypatch.setattr(settings_mod, 'settings_path', lambda: base / i18n.SETTINGS_FILE)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    yield base / i18n.SETTINGS_FILE
    after = real.stat().st_mtime_ns if real.exists() else None
    assert after == before, 'the owner settings file was touched by this test'


# -- M1: the sender's arguments ----------------------------------------------------------------------------------

# lead 29: guards of review 29's commit range (e864289..lane head), not product rules: after the train absorbs main
# any legitimate sender change trips them. Run them on a re-review: set GGL_REVIEW_GUARDS=1.
REVIEW_RANGE = pytest.mark.skipif(not os.environ.get('GGL_REVIEW_GUARDS'), reason='review-range guard (GGL_REVIEW_GUARDS=1)')


def _git(*args):
    return subprocess.run(['git', '-C', str(ROOT)] + list(args), capture_output=True, check=True).stdout


@pytest.fixture(scope='module')
def old_sender(tmp_path_factory):
    f = tmp_path_factory.mktemp('old') / 'eyepiece_pc_old.py'
    f.write_bytes(_git('show', OLD + ':eyepiece-pc/eyepiece_pc.py'))
    spec = importlib.util.spec_from_file_location('eyepiece_pc_old_r2', f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert not hasattr(mod, 'encoder_words'), 'the old module must be the one before the fix'
    return mod


ENCODERS = ['h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_vaapi', 'h264_videotoolbox', 'libx264', 'h264_mf', '',
            None, 'H264_NVENC']
WORDS = ['', None, 0, 1, 3.5, True, False, 'p1', 'p1 ull', 'p4', 'p4 ull', 'p4 hq', 'p7 ll', 'p1 ull extra',
         '  p2   ull  ', 'p1\tull', 'p1\nll', 'p1\u00a0ull', 'p1\u3000ull', 'p1\x1cull', 'p1\x85ull', 'p1\u2028ull',
         'low_delay_brc', 'low_delay_brc low_delay_brc', 'medium low_delay_brc', 'low_delay_brc medium',
         'veryfast', 'faster slower', 'ultrafast zerolatency', 'x', 'X Y Z', '\t', ' ', 'p4 ', ['p1', 'ull'],
         ('p4',), b'p1 ull', '\u00e9 \u00fc', 'speed quality', 'ultralowlatency speed', 'LOW_DELAY_BRC']
NUMBERS = [(fps, mbit, kf, th, vbv) for fps in (50, 60, 100) for mbit in (1, 24, 30.5) for kf in (1, 2)
           for th in (1, 4) for vbv in (0, 1, 3)]


def _fuzz_words(n, seed=161):
    rnd = random.Random(seed)
    vocab = ['p1', 'p4', 'p7', 'ull', 'll', 'hq', 'lossless', 'low_delay_brc', 'veryfast', 'medium', 'x', '-',
             'ultrafast', 'zerolatency', '\u00e9']
    seps = [' ', '  ', '\t', '\n', '\u00a0', '\u3000', '\x1c', '\r\n', '']
    out = []
    for _ in range(n):
        k = rnd.randint(0, 5)
        s = rnd.choice(seps[:-1] + ['']).join(rnd.choice(vocab) for _ in range(k))
        out.append(rnd.choice(seps) + s + rnd.choice(seps))
    return out


def _call(mod, *a, **k):
    try:
        return ('ok', mod._encoder_args(*a, **k))
    except Exception as e:  # noqa: BLE001 - the same failure is part of "identical"
        return ('err', type(e).__name__, str(e))


@REVIEW_RANGE
def test_r2_m1_sender_encoder_args_byte_identical_to_e864289(old_sender, capsys):
    """Every encoder (the six branches, unknown, empty, None) x plan words (hand-picked odd values + 6,000 seeded
    fuzz strings with Unicode whitespace) x fps/Mbit/s/keyframe/threads/vbv: the same argv (or the same error)."""
    bad, n = [], 0
    cases = [(w, num) for w in WORDS for num in NUMBERS] + [(w, (100, 30, 1, 1, 0)) for w in _fuzz_words(6000)]
    for enc in ENCODERS:
        for w, (fps, mbit, kf, th, vbv) in cases:
            n += 1
            a = _call(old_sender, enc, fps, mbit, kf, th, preset=w, vbv_frames=vbv)
            b = _call(eyepiece_pc, enc, fps, mbit, kf, th, preset=w, vbv_frames=vbv)
            if a != b:
                bad.append((enc, w, fps, mbit, kf, th, vbv, a, b))
    with capsys.disabled():
        print('\n[M1] _encoder_args compared on %d inputs, %d differ' % (n, len(bad)))
    assert not bad, bad[:5]


@REVIEW_RANGE
def test_r2_m1_sender_diff_touches_only_encoder_words_and_encoder_args():
    """The fix changes nothing else the sender runs: every changed line of the sender, the launcher and the
    orchestrator lies inside `encoder_words` or `_encoder_args` of eyepiece_pc.py."""
    head = _git('rev-parse', 'HEAD').decode().strip()
    names = _git('diff', '--name-only', OLD, head, '--', 'eyepiece-pc', 'orchestrator', 'shramko_goggles_link.py',
                 'goggles-mods').decode().split()
    # stage B2 (lane: range checks in autotune.limits() for a hand-edited file, stage A section 4): autotune.py may
    # change only inside `limits` and its MAX_KEYFRAME_S constant
    # u161-quality B2 fix r1 (A1): settings.py may change only `_clean_option` and the `import math` it needs
    assert [n for n in names if n not in ('eyepiece-pc/autotune.py', 'eyepiece-pc/settings.py')] == ['eyepiece-pc/eyepiece_pc.py'], names
    if 'eyepiece-pc/settings.py' in names:
        def srest(rev):
            src = _git('show', '%s:eyepiece-pc/settings.py' % rev).decode('utf-8')
            return [ast.dump(n) for n in ast.parse(src).body
                    if not (isinstance(n, ast.FunctionDef) and n.name == '_clean_option')
                    and not (isinstance(n, ast.Import) and [x.name for x in n.names] == ['math'])]
        assert srest(OLD) == srest(head)
    if 'eyepiece-pc/autotune.py' in names:
        # by structure, not by line ranges: every top-level node outside `limits` and MAX_KEYFRAME_S is equal
        def rest(rev):
            src = _git('show', '%s:eyepiece-pc/autotune.py' % rev).decode('utf-8')
            return [ast.dump(n) for n in ast.parse(src).body
                    if not (isinstance(n, ast.FunctionDef) and n.name == 'limits')
                    and not (isinstance(n, ast.Assign) and [getattr(t, 'id', '') for t in n.targets] == ['MAX_KEYFRAME_S'])]
        assert rest(OLD) == rest(head)
    tree = ast.parse((ROOT / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8'))
    spans = [(f.lineno, f.end_lineno) for f in tree.body
             if isinstance(f, ast.FunctionDef) and f.name in ('encoder_words', '_encoder_args')]
    assert len(spans) == 2
    lo, hi = min(s[0] for s in spans), max(s[1] for s in spans)
    diff = _git('diff', '-U0', OLD, head, '--', 'eyepiece-pc/eyepiece_pc.py').decode('utf-8')
    for m in re.finditer(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', diff, re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        assert lo <= start and start + max(count, 1) - 1 <= hi + 1, (m.group(0), lo, hi)


def test_r2_m1_window_words_are_the_senders_helper():
    for enc in ENCODERS[:7]:
        for w in WORDS:
            if isinstance(w, str) or w is None:
                assert home.encoder_words(enc, w) == eyepiece_pc.encoder_words(enc, w or '')


# -- A: the pin ----------------------------------------------------------------------------------------------------

class _Stop(Exception):
    pass


def _launcher_takes(argv, nodes, monkeypatch):
    """What the launcher's bridge_path would get from PnP for `argv` with `nodes` on USB at launch: the device
    (path 'bridge'|'receiver'|...) or 'waits' (pinned name absent: wait_for_device loops, bridge_path never returns
    False). main() sets SHRAMKO_GOGGLES from --goggles (shramko_goggles_link.py main)."""
    if '--goggles' in argv:
        monkeypatch.setenv('SHRAMKO_GOGGLES', argv[argv.index('--goggles') + 1])
    else:
        monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    fake = type('W', (), {'pick_device': staticmethod(lambda: winpnp.pick_device(nodes))})
    ticks = []

    def sleep(_s):
        ticks.append(_s)
        if len(ticks) > 3:
            raise _Stop

    try:
        dev = bridge.wait_for_device(fake, lambda t: None, lambda t: None, sleep=sleep)
    except _Stop:
        return 'waits', None
    return device_profiles.dispatch(dev['code'], dev['verdict'], experimental=True), dev['bus_name']


def test_r2_a_goggles_screen_one_integra_pin_is_found_and_a_swapped_in_goggles3_is_never_taken(monkeypatch):
    home.save_preset('quality')
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True
    argv = s.calls[-1][1]
    assert argv == ['--experimental-bridge', '--goggles', INTEGRA_BUS] + CHIP, argv
    assert _launcher_takes(argv, integra_nodes(), monkeypatch) == ('bridge', INTEGRA_BUS)     # no endless wait
    assert _launcher_takes(argv, g3_nodes() + integra_nodes(), monkeypatch) == ('bridge', INTEGRA_BUS)
    assert _launcher_takes(argv, g3_nodes(), monkeypatch) == ('waits', None)   # never the 1.3.1 fall-through


def test_r2_a_home_one_integra_pin_is_found_and_a_swapped_in_goggles3_is_never_taken(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    assert api.start({'preset': 'quality'})['ok'] is True
    argv = s.calls[-1][1]
    assert argv == ['--experimental-bridge', '--goggles', INTEGRA_BUS] + CHIP, argv
    assert _launcher_takes(argv, integra_nodes(), monkeypatch) == ('bridge', INTEGRA_BUS)
    assert _launcher_takes(argv, g3_nodes(), monkeypatch) == ('waits', None)


def test_r2_a_home_auto_keeps_the_old_unpinned_argv(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    assert api.start({'preset': ''})['ok'] is True
    assert s.calls[-1] == ('bridge', ['--experimental-bridge'])


@pytest.mark.parametrize('selected,nodes', [
    (G3_BUS, lambda: g3_nodes() + integra_nodes()),        # the Goggles 3 row chosen, the bridge start pressed
    (INTEGRA_BUS, g3_nodes),                               # stale: the chosen Integra left, a Goggles 3 came
    ('Goggles3', lambda: g3_nodes() + integra_nodes()),    # a prefix that pick_device matches to the Goggles 3
])
def test_r2_a_a_selected_goggles3_or_stale_selection_never_gets_chip_flags(selected, nodes, monkeypatch):
    home.save_preset('quality')
    api, s = make_api(nodes())
    api._selected = selected
    assert api.start_bridge(True)['ok'] is True
    argv = s.calls[-1][1]
    assert not [a for a in argv if a.startswith(('--fps', '--bridge-bitrate'))], argv
    assert argv[1:3] == ['--goggles', selected], argv


def test_r2_a_every_pinned_start_names_a_bridge_row_of_the_fresh_listing(monkeypatch):
    """Whatever the listing, a start that carries chip flags carries `--goggles X` where X is a row the launcher
    resolves to the bridge path on the same nodes."""
    home.save_preset('fps')
    listings = [integra_nodes(), g3_nodes(), g3_nodes() + integra_nodes(),
                integra_nodes(bus='GogglesIntegra-1'), integra_nodes(bus=''),
                integra_nodes() + integra_nodes(inst_tail='6&9&0&4', bus='e3t-OTHERINTEGRA01', tag='c3')]
    for nodes in listings:
        for sel in (None, INTEGRA_BUS, G3_BUS):
            api, s = make_api(nodes)
            api._selected = sel
            r = api.start_bridge(True)
            if not r.get('ok'):
                continue
            argv = s.calls[-1][1]
            if any(a.startswith('--fps') for a in argv):
                assert '--goggles' in argv, argv
                assert _launcher_takes(argv, nodes, monkeypatch)[0] == 'bridge', (sel, argv)


# -- M2: texts in four languages -------------------------------------------------------------------------------------

M2_KEYS = ('picture.led_frame_time', 'picture.led_bits_up', 'picture.led_bits_down', 'picture.led_usb_up',
           'picture.led_usb_down', 'picture.for_g3', 'picture.for_bridge', 'picture.measured',
           'picture.part_capture', 'picture.chain_gpu', 'picture.chain_copy', 'home.set_capture')


def test_r2_m2_new_texts_in_four_languages_same_placeholders():
    langs = {l: json.loads((ROOT / 'gui' / 'ui' / 'i18n' / (l + '.json')).read_text(encoding='utf-8'))
             for l in ('en', 'ru', 'uk', 'pl')}
    ph = re.compile(r'\{(\w+)\}')
    for k in M2_KEYS:
        want = sorted(ph.findall(langs['en'][k]))
        for l, d in langs.items():
            assert d.get(k), (l, k)
            assert sorted(ph.findall(d[k])) == want, (l, k, d[k])
            if l != 'en' and k not in ('picture.for_g3', 'picture.for_bridge'):
                assert d[k] != langs['en'][k], (l, k)
    for l, d in langs.items():                 # bits_up never says "less sharp" in any language
        assert d['picture.led_bits_up'] != d['picture.led_mbit_down']
