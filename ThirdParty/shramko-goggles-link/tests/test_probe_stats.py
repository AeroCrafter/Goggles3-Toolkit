"""Stages 5 and 6 of lane t1-b: probe errors that explain, frame-window statistics."""
import eyepiece_pc as ep_pc

AMF_STDERR = """ffmpeg version 7.1
[h264_amf @ 000001] DLL amfrt64.dll failed to open
[h264_amf @ 000001] CreateComponent failed
[vf#0:0 @ 000002] Error while filtering: Generic error
Error initializing output stream 0:0
Conversion failed!
Error: something fifth
Error opening output file -: Invalid argument
"""


def test_error_lines_keep_cause_and_last_line():
    out = ep_pc.error_lines(AMF_STDERR)
    assert any('amfrt64.dll failed to open' in ln for ln in out)
    assert out[-1] == 'Error opening output file -: Invalid argument'
    assert len(out) == 4


def test_error_lines_last_not_duplicated():
    assert ep_pc.error_lines('a\nboom error\n') == ['boom error']


def test_encoder_skipped_without_vendor_adapter():
    names = ['Intel(R) UHD Graphics']
    assert not ep_pc.encoder_possible('h264_nvenc', names)
    assert not ep_pc.encoder_possible('h264_amf', names)
    assert ep_pc.encoder_possible('h264_qsv', names)
    assert ep_pc.encoder_possible('libx264', names)
    assert ep_pc.encoder_possible('h264_nvenc', [])      # unknown adapters: do not skip
    assert ep_pc.encoder_possible('h264_nvenc', ['NVIDIA GeForce RTX 3070'])


def test_frame_window_percentiles_and_expiry():
    w = ep_pc.FrameWindow(3.0)
    w.add(0.0, 0, 999_000)                     # old: 999 ms, leaves the window
    for i in range(100):
        w.add(10.0 + i * 0.01, 0, (i + 1) * 1000)   # 1..100 ms
    s = w.summary()
    assert s['lat_p50_ms'] == 51.0
    assert s['lat_p95_ms'] == 96.0
    assert abs(s['shown_fps'] - 100 / 3.0) < 1e-9
