"""Stage 5 of lane t2-b: linked limits and the preset table."""
import autotune as at

TABLE = {  # fps, Mbit/s, vbv frames, IDR s
    'latency': (100, 30, 1, 1),
    'fps': (100, 30, 2, 1),
    'quality': (100, 50, 2, 1),
}


def test_each_preset_equals_the_table():
    for name, (fps, mbit, vbv, idr) in TABLE.items():
        o = at.limits(at.Options(preset=name))
        assert (o.fps, o.mbit, o.vbv_frames, o.keyframe_s) == (fps, mbit, vbv, idr)
        assert o.notes == []


def test_bits_per_pixel_of_the_table():
    assert abs(at.limits(at.Options(preset='latency')).bpp - 0.145) < 0.002
    assert abs(at.limits(at.Options(preset='quality')).bpp - 0.24) < 0.002


def test_fps_50_keeps_30_mbit_cap_wins():
    o = at.limits(at.Options(preset='fps', fps=50))
    assert o.fps == 50 and o.mbit == 30
    assert abs(o.bpp - 0.29) < 0.002
    assert len(o.notes) == 1 and 'cap' in o.notes[0]


def test_mbit_80_becomes_60_with_a_log_line():
    o = at.limits(at.Options(preset='quality', mbit=80))
    assert o.mbit == 60
    assert len(o.notes) == 1 and '80' in o.notes[0]


def test_fps_above_100_capped():
    o = at.limits(at.Options(fps=240))
    assert o.fps == 100 and o.notes


def test_default_preset_by_hybrid():
    assert at.limits(at.Options(), hybrid=True).preset == 'fps'
    assert at.limits(at.Options(), hybrid=False).preset == 'latency'


def test_manual_encoder_and_capture_one_line_each():
    o = at.limits(at.Options(encoder='h264_nvenc'))
    assert o.encoder == 'h264_nvenc' and len(o.notes) == 1 and 'h264_nvenc' in o.notes[0]
    o = at.limits(at.Options(encoder='libx264', capture='gdigrab'))
    assert len(o.notes) == 2


def test_input_not_mutated_and_idr_cap_steps():
    src = at.Options(preset='latency')
    at.limits(src)
    assert src.fps is None and src.notes == []
    # IDR 1.5 MiB at 30 Mbit/s scales with rate: 10 % steps until it fits
    m = at.fit_start_bitrate(30, lambda r: 1.5 * (1 << 20) * r / 30)
    assert m < 30 and 1.5 * (1 << 20) * m / 30 <= at.MAX_IDR_BYTES
    assert at.fit_start_bitrate(30, lambda r: 1000) == 30
