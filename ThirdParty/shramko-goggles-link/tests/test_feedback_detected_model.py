"""u161-ux S2 item 5: the report's goggles model is the model the run DETECTED, not the last model name found in the
log (report A-20261205-0005: an Integra session was reported as "DJI Goggles 3", a name the program's own texts use)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))

import feedback as fb  # noqa: E402

START = ('Shramko Goggles Link 1.6.1: mirrors this PC into DJI Goggles 3 over USB.',
         'DJI Goggles Integra / Goggles 2 path (Goggles 2: experimental). The goggles keep their firmware;')


def _model(tmp_path, lines):
    log = tmp_path / 'run.log'
    log.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return fb.collect(log, 'user', release='1.6.1', exit_class='stopped').groups[3]['goggles']['model']


def test_an_integra_is_reported_as_the_integra_its_identity_named(tmp_path):
    lines = list(START) + ["[bridge] {'event': 'ready', 'model': 'DJI Goggles Integra', 'identity': 'E3T ZV901'}",
                           'READY: the first frame was sent to the goggles',
                           '360 videos with head tracking need DJI Goggles 3.']   # a later text names Goggles 3
    assert _model(tmp_path, lines) == 'DJI Goggles Integra'


def test_a_goggles_2_identity_wins_over_any_name_in_the_texts(tmp_path):
    lines = list(START) + ["[bridge] {'event': 'ready', 'model': 'DJI Goggles 2', 'identity': 'E3T ZV900 AC SIM'}",
                           'Problem: DJI Goggles 3 only']
    assert _model(tmp_path, lines) == 'DJI Goggles 2'


def test_a_bridge_run_without_an_identity_is_not_called_goggles_3(tmp_path):
    lines = list(START) + ['Waiting for DJI Virtual Flight on the goggles', 'Stopped.']
    assert _model(tmp_path, lines) == fb.BRIDGE_UNIDENTIFIED


def test_the_goggles_3_path_keeps_the_model_named_in_its_log(tmp_path):
    lines = [START[0], 'Goggles: DJI Goggles 3 (zv902) firmware 01.02.0300', 'Stopped.']
    assert _model(tmp_path, lines) == 'zv902'
    assert _model(tmp_path, [START[0]]) == 'DJI Goggles 3'
    assert _model(tmp_path, ['Stopped.']) == ''
