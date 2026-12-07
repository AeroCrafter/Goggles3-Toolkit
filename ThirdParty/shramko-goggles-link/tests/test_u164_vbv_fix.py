"""Fix stage of lane u164-vbv (review 34): M1 the over-cap step shrinks the buffer, M2 AMF/VideoToolbox keep 1.6.3."""
import json
import os
from types import SimpleNamespace

import pytest

import eyepiece_pc
from eyepiece_pc import vbv_size, _encoder_args, plan_encoder_numbers, encoder_buffer_line

GOLDEN = os.path.join(os.path.dirname(__file__), 'fixtures', 'u164_vbv_legacy_commands_7a8552b.json')


def _golden():
    with open(GOLDEN, encoding='utf-8') as f:
        return json.load(f)


def test_golden_is_not_empty():
    assert len(_golden()) == 256


@pytest.mark.parametrize('row', _golden(), ids=lambda r: '%s-%dfps-%gM-f%d-ms%d' % tuple(r[:5]))
def test_amf_videotoolbox_command_is_byte_identical_to_7a8552b(row):
    enc, fps, mbit, frames, ms, old = row
    plan = SimpleNamespace(encoder_preset={}, vbv_frames=frames, vbv_frames_set=False)   # a preset's pictures
    _, vf = plan_encoder_numbers(plan, enc)
    assert _encoder_args(enc, fps, mbit, 1, 1, '', vf, ms) == old


@pytest.mark.parametrize('enc', ['h264_nvenc', 'h264_qsv', 'libx264'])
def test_measured_encoders_keep_the_250ms_default(enc):
    plan = SimpleNamespace(encoder_preset={}, vbv_frames=1, vbv_frames_set=False)
    assert plan_encoder_numbers(plan, enc)[1] == 0
    assert vbv_size(30, 100, 0, 0, enc) == (7_500_000, 'default', False)


def test_legacy_encoder_buffer_line_says_1_6_3():
    line = encoder_buffer_line(30, 50, 'h264_amf')
    assert '1.6.3' in line and 'chosen in the settings' not in line


def test_legacy_encoder_user_choice_still_wins():
    plan = SimpleNamespace(encoder_preset={}, vbv_frames=3, vbv_frames_set=True)
    assert plan_encoder_numbers(plan, 'h264_amf')[1] == 3
    assert vbv_size(30, 50, 0, 250, 'h264_amf')[1] == '--vbv-ms'


@pytest.mark.parametrize('enc', ['h264_nvenc', 'h264_qsv', 'libx264', 'h264_amf', 'h264_videotoolbox'])
@pytest.mark.parametrize('mbit', [60, 50, 40, 35])
def test_every_over_cap_event_shrinks_a_cut_buffer(enc, mbit):
    sizes = [vbv_size(mbit, 100, 3, 0, enc, n)[0] for n in range(0, 5)] if enc in eyepiece_pc.VBV_LEGACY_ENCODERS \
        else [vbv_size(mbit, 100, 0, 0, enc, n)[0] for n in range(0, 5)]
    if sizes[0] < eyepiece_pc.vbv_cap_bytes() * 8:
        pytest.skip('not cut at this bitrate')
    assert all(b < a for a, b in zip(sizes, sizes[1:]))


def test_cut_has_a_floor_and_never_grows_the_buffer():
    far = vbv_size(60, 100, 0, 0, 'h264_nvenc', 50)[0]
    assert far == int(eyepiece_pc.vbv_cap_bytes() * 8 * eyepiece_pc.VBV_CAP_FLOOR_SCALE)
    assert vbv_size(20, 100, 0, 0, 'h264_nvenc', 3)[0] == 5_000_000     # not cut: the steps do not touch it


def test_session_counts_over_cap_events():
    src = open(os.path.join(os.path.dirname(eyepiece_pc.__file__), 'eyepiece_pc.py'), encoding='utf-8').read()
    assert "args.idr_cap_steps = getattr(args, 'idr_cap_steps', 0) + 1" in src
    assert "cap_steps=getattr(args, 'idr_cap_steps', 0)" in src
