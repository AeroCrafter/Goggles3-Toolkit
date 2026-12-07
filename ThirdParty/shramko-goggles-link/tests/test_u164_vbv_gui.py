"""Lane u164-vbv m1 (review 34): the window shows the buffer the encoder really uses (250 ms), not the preset's pictures."""
import json
import os
from types import SimpleNamespace

import pytest

import eyepiece_pc
from gui import home

UI = os.path.join(os.path.dirname(__file__), '..', 'gui', 'ui')


def _plan(frames_set=False, enc='h264_nvenc', frames=2):
    pipe = SimpleNamespace(encoder=enc)
    return SimpleNamespace(preset='latency', fps=100, mbit=30.0, vbv_frames=frames, vbv_frames_set=frames_set,
                           pipelines=[pipe], encoder_preset={}, source='static')


def test_row_shows_250_ms_when_the_encoder_uses_the_default():
    r = home.plan_row(_plan())
    assert r['vbv_ms'] == eyepiece_pc.VBV_DEFAULT_MS == 250.0


@pytest.mark.parametrize('enc', ['h264_amf', 'h264_videotoolbox', 'h264_vaapi'])
def test_row_keeps_pictures_where_the_encoder_has_the_old_buffer_or_none(enc):
    assert home.plan_row(_plan(enc=enc))['vbv_ms'] is None


def test_row_shows_the_users_pictures_when_chosen():
    r = home.plan_row(_plan(frames_set=True, frames=1))
    assert r['vbv_ms'] is None and r['vbv_frames'] == 1


@pytest.mark.parametrize('lang', ['en', 'pl', 'ru', 'tr', 'uk'])
def test_new_strings_in_every_language(lang):
    with open(os.path.join(UI, 'i18n', lang + '.json'), encoding='utf-8') as f:
        t = json.load(f)
    assert '{n}' in t['picture.part_buffer_ms'] and '{n}' in t['picture.part_ms']


def test_u164_hz_row_shows_the_buffer_after_the_1_mib_cut():
    """Lane u164-hz F2: 'Sharpest: 50 Mbit/s, picture buffer: 250 ms' was untrue: the 1 MiB rule gives ~151 ms."""
    plan = _plan()
    plan.mbit = 50.0
    r = home.plan_row(plan)
    bits = eyepiece_pc.vbv_size(50.0, 100, encoder='h264_nvenc')[0]
    assert r['vbv_cut'] is True and r['vbv_ms'] == round(bits * 1000.0 / 50e6, 1) == 151.0
    assert home.plan_row(_plan())['vbv_cut'] is False          # 30 Mbit/s: 250 ms fits under the cut


def test_u164_hz_running_window_resizes_the_buffer_on_a_bitrate_step():
    from gui import stream
    ev = stream.Events.__new__(stream.Events)
    ev._now, ev._change, ev._buffer_for, ev._steps = dict.fromkeys(stream.SETTINGS_KEYS), None, None, stream.STEPS
    sent = []
    ev._emit = lambda name, payload: sent.append(payload)
    plan = _plan()
    plan.mbit = 50.0
    ev.plan_settings(plan, 'ddagrab', 'h264_nvenc', 60)
    assert (sent[-1]['vbv_ms'], sent[-1]['vbv_cut']) == (151.0, True)
    ev._settings({'why': 'step_down'}, fps=60, mbit=30.0)
    assert (sent[-1]['vbv_ms'], sent[-1]['vbv_cut']) == (250.0, False)


@pytest.mark.parametrize('lang', ['en', 'pl', 'ru', 'tr', 'uk'])
def test_u164_hz_cut_strings_in_every_language(lang):
    with open(os.path.join(UI, 'i18n', lang + '.json'), encoding='utf-8') as f:
        t = json.load(f)
    assert '{n}' in t['picture.part_buffer_ms_cut'] and '{n}' in t['picture.part_ms_cut']
    assert any(m in t['picture.part_ms_cut'] for m in ('1 MiB', '1 МиБ', '1 МіБ'))


def test_screens_read_vbv_ms_first():
    for name, needle in (('home.html', "s.vbv_ms"), ('picture.html', 'r.vbv_ms')):
        with open(os.path.join(UI, 'screens', name), encoding='utf-8') as f:
            assert needle in f.read()
