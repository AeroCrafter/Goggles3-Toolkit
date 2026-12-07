"""Real-stream check of the libx264 fallback (issue #48).

The argument-list tests (test_x264_args.py) only prove what we ask ffmpeg for. This test runs the
real ffmpeg on the lavfi test source with the exact command a session builds and parses the
H.264 it writes: every access unit (AUD-delimited, as the bridge sends it) must carry exactly
one coded slice, the SPS must say High profile with 1 reference frame, and no slice may be a
B-slice. On a multi-core PC the old command gave one slice per x264 thread and profile 66.
Skips when ffmpeg is not found (CI runner without ffmpeg).
"""
import subprocess

import pytest

import eyepiece_pc
from annexb import AccessUnitSplitter, nal_types


def _ffmpeg():
    try:
        return eyepiece_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


def _nals(au):
    """(type, payload without the 1-byte header and without emulation prevention bytes)."""
    out = []
    parts = au.replace(b'\x00\x00\x00\x01', b'\x00\x00\x01').split(b'\x00\x00\x01')
    for p in parts:
        p = p.rstrip(b'\x00')
        if not p:
            continue
        rbsp = p[1:].replace(b'\x00\x00\x03', b'\x00\x00')
        out.append((p[0] & 0x1F, rbsp))
    return out


class _Bits:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def u(self, n):
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self):
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)


def _sps(rbsp):
    """profile_idc and max_num_ref_frames of an SPS (H.264 7.3.2.1.1)."""
    b = _Bits(rbsp)
    profile = b.u(8)
    b.u(16)                    # constraint flags, level_idc
    b.ue()                     # seq_parameter_set_id
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        if b.ue() == 3:        # chroma_format_idc
            b.u(1)
        b.ue()
        b.ue()                 # bit depths
        b.u(1)                 # qpprime_y_zero_transform_bypass_flag
        assert b.u(1) == 0, 'scaling matrix in SPS: parser does not handle it'
    b.ue()                     # log2_max_frame_num_minus4
    poc_type = b.ue()
    if poc_type == 0:
        b.ue()
    elif poc_type == 1:
        b.u(1)
        b.se()
        b.se()
        for _ in range(b.ue()):
            b.se()
    return profile, b.ue()


def _slice_header(rbsp):
    b = _Bits(rbsp)
    return b.ue(), b.ue() % 5  # first_mb_in_slice, slice_type (0 P, 1 B, 2 I)


def test_libx264_stream_one_slice_high_profile(tmp_path):
    ff = _ffmpeg()
    out = tmp_path / 'x264.h264'
    cmd = eyepiece_pc.encoder_command(ff, 'test', 50, 40, 0, 1, frames=25, encoder='libx264', out=str(out))
    r = subprocess.run(cmd, capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-500:]

    sp = AccessUnitSplitter()
    units = sp.feed(out.read_bytes()) + sp.flush()
    assert len(units) == 25

    sps = []
    for i, au in enumerate(units):
        types = nal_types(au)
        assert types[0] == 9, 'AU %d does not start with an AUD' % i
        slices = [t for t in types if t in (1, 5)]
        assert len(slices) == 1, 'AU %d has %d slices: %r' % (i, len(slices), types)
        for t, rbsp in _nals(au):
            if t == 7:
                sps.append(_sps(rbsp))
            elif t in (1, 5):
                first_mb, kind = _slice_header(rbsp)
                assert first_mb == 0
                assert kind != 1, 'AU %d holds a B-slice' % i
    assert units[0] and 5 in nal_types(units[0]), 'stream does not start with an IDR'
    assert sps, 'no SPS in the stream'
    profile, refs = sps[0]
    assert profile == 100, 'profile_idc %d, want 100 (High)' % profile
    assert refs == 1, 'max_num_ref_frames %d, want 1' % refs
