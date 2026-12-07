"""Unit tests for eyepiece-pc/ep_protocol.py.

Pure Python, no goggles or sockets needed.
Run: python -X utf8 -m pytest tests/test_ep_protocol.py  (or python -X utf8 tests/test_ep_protocol.py)
"""
import os
import random
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'eyepiece-pc'))

import ep_protocol as ep


class MessageBuildersTest(unittest.TestCase):
    def test_header_is_8_bytes_with_magic_and_fields(self):
        hdr = ep.header(ep.EP_VIDEO, 1234, flags=ep.EP_FLAG_KEY)
        self.assertEqual(len(hdr), ep.HDR_SIZE)
        self.assertEqual(ep.HDR_SIZE, 8)
        m0, m1, mtype, flags, length = struct.unpack('<BBBBI', hdr)
        self.assertEqual((m0, m1), (ord('E'), ord('P')))
        self.assertEqual(mtype, ep.EP_VIDEO)
        self.assertEqual(flags, ep.EP_FLAG_KEY)
        self.assertEqual(length, 1234)

    def test_stream_msg_packs_resolution_codec_and_fps(self):
        msg = ep.stream_msg(1920, 1080, 60, codec=ep.EP_CODEC_HEVC)
        self.assertEqual(len(msg), ep.HDR_SIZE + 8)
        _, _, mtype, flags, length = struct.unpack('<BBBBI', msg[:ep.HDR_SIZE])
        self.assertEqual((mtype, flags, length), (ep.EP_STREAM, 0, 8))
        width, height, codec, fps, rsv = struct.unpack('<HHBBH', msg[ep.HDR_SIZE:])
        self.assertEqual((width, height, codec, fps, rsv), (1920, 1080, ep.EP_CODEC_HEVC, 60, 0))

    def test_video_msg_sets_keyframe_flag_and_payload(self):
        au = b'\x00\x00\x00\x01\x65\x88'
        key_msg = ep.video_msg(au, pts_us=987654321, keyframe=True, codec=ep.EP_CODEC_H264)
        self.assertEqual(len(key_msg), ep.HDR_SIZE + 12 + len(au))
        _, _, mtype, flags, length = struct.unpack('<BBBBI', key_msg[:ep.HDR_SIZE])
        self.assertEqual((mtype, flags, length), (ep.EP_VIDEO, ep.EP_FLAG_KEY, 12 + len(au)))
        pts_us, codec, r0, r1, r2 = struct.unpack('<QBBBB', key_msg[ep.HDR_SIZE:ep.HDR_SIZE + 12])
        self.assertEqual((pts_us, codec, r0, r1, r2), (987654321, ep.EP_CODEC_H264, 0, 0, 0))
        self.assertEqual(key_msg[ep.HDR_SIZE + 12:], au)

        nonkey_msg = ep.video_msg(au, pts_us=(1 << 64) + 5, keyframe=False)
        _, _, _, nonkey_flags, _ = struct.unpack('<BBBBI', nonkey_msg[:ep.HDR_SIZE])
        self.assertEqual(nonkey_flags, 0)
        pts_masked = struct.unpack('<Q', nonkey_msg[ep.HDR_SIZE:ep.HDR_SIZE + 8])[0]
        self.assertEqual(pts_masked, 5)

    def test_ping_msg_packs_u64_timestamp(self):
        msg = ep.ping_msg(42_000_000)
        self.assertEqual(len(msg), ep.HDR_SIZE + 8)
        _, _, mtype, flags, length = struct.unpack('<BBBBI', msg[:ep.HDR_SIZE])
        self.assertEqual((mtype, flags, length), (ep.EP_PING, 0, 8))
        self.assertEqual(struct.unpack('<Q', msg[ep.HDR_SIZE:])[0], 42_000_000)

    def test_ctrl_msg_with_and_without_arg(self):
        no_arg = ep.ctrl_msg(ep.EP_OP_RECENTER)
        self.assertEqual(len(no_arg), ep.HDR_SIZE + 1)
        _, _, mtype, flags, length = struct.unpack('<BBBBI', no_arg[:ep.HDR_SIZE])
        self.assertEqual((mtype, flags, length), (ep.EP_CTRL, 0, 1))
        self.assertEqual(no_arg[ep.HDR_SIZE:], bytes([ep.EP_OP_RECENTER]))

        with_arg = ep.ctrl_msg(ep.EP_OP_HEADTRACK, arg=1)
        self.assertEqual(len(with_arg), ep.HDR_SIZE + 2)
        _, _, mtype2, flags2, length2 = struct.unpack('<BBBBI', with_arg[:ep.HDR_SIZE])
        self.assertEqual((mtype2, flags2, length2), (ep.EP_CTRL, 0, 2))
        self.assertEqual(with_arg[ep.HDR_SIZE:], bytes([ep.EP_OP_HEADTRACK, 1]))


class ReaderTest(unittest.TestCase):
    def _sample_stream(self):
        pose = struct.pack('<QfffBBH', 100, 1.5, -2.5, 0.25, 1, 2, 0)
        pong = struct.pack('<QQ', 1000, 2000)
        log = b'ready'
        empty = b''
        messages = [
            (ep.EP_POSE, 0, pose),
            (ep.EP_PONG, 0, pong),
            (ep.EP_LOG, 0, log),
            (ep.EP_LOG, 2, empty),
        ]
        raw = b''.join(ep.header(t, len(p), flags=f) + p for t, f, p in messages)
        return raw, messages

    def test_feed_single_byte_and_every_two_part_split(self):
        raw, expected = self._sample_stream()

        r_all = ep.Reader()
        self.assertEqual(r_all.feed(raw), expected)
        self.assertEqual(len(r_all.buf), 0)

        r_byte = ep.Reader()
        collected = []
        for i in range(len(raw)):
            collected.extend(r_byte.feed(raw[i:i + 1]))
        self.assertEqual(collected, expected)
        self.assertEqual(len(r_byte.buf), 0)

        for cut in range(len(raw) + 1):
            r_split = ep.Reader()
            out = r_split.feed(raw[:cut]) + r_split.feed(raw[cut:])
            self.assertEqual(out, expected, f'mismatch at cut={cut}')
            self.assertEqual(len(r_split.buf), 0)

    def test_feed_random_chunks_preserves_messages(self):
        raw, expected = self._sample_stream()
        rng = random.Random(42)
        for _ in range(25):
            r = ep.Reader()
            out = []
            idx = 0
            while idx < len(raw):
                step = rng.randint(1, 11)
                out.extend(r.feed(raw[idx:idx + step]))
                idx += step
            self.assertEqual(out, expected)
            self.assertEqual(len(r.buf), 0)

    def test_reader_resyncs_past_garbage_and_rejects_oversized_payload(self):
        raw, expected = self._sample_stream()
        r = ep.Reader()
        out = r.feed(b'\xff\x00E\x12noise' + raw)
        self.assertEqual(out, expected)

        bad = ep.Reader()
        oversized = ep.header(ep.EP_LOG, ep.EP_MAX_PAYLOAD + 1)
        with self.assertRaises(ValueError):
            bad.feed(oversized)


class PayloadParsersTest(unittest.TestCase):
    def test_parse_pose_and_short_payload(self):
        payload = struct.pack('<QfffBBH', 555_000, 12.5, -3.25, 0.75, 1, 2, 99)
        parsed = ep.parse_pose(payload)
        self.assertEqual(parsed['t_dev_us'], 555_000)
        self.assertAlmostEqual(parsed['yaw'], 12.5, places=5)
        self.assertAlmostEqual(parsed['pitch'], -3.25, places=5)
        self.assertAlmostEqual(parsed['roll'], 0.75, places=5)
        self.assertEqual(parsed['active'], 1)
        self.assertEqual(parsed['source'], 2)

        with self.assertRaises(struct.error):
            ep.parse_pose(payload[:-1])

    def test_parse_frame_and_short_payload(self):
        payload = struct.pack('<QQQIIII', 100, 200, 300, 400, 500, 3, 1)
        self.assertEqual(
            ep.parse_frame(payload),
            {
                'pts': 100,
                't_recv': 200,
                't_shown': 300,
                'decode_us': 400,
                'convert_us': 500,
                'queue_depth': 3,
                'dropped': 1,
            },
        )
        with self.assertRaises(struct.error):
            ep.parse_frame(payload[:-1])

    def test_parse_info_and_short_payload(self):
        payload = struct.pack('<IHHBBH', 1, 1920, 1080, 2, 1, 0)
        self.assertEqual(
            ep.parse_info(payload),
            {
                'version': 1,
                'fb_w': 1920,
                'fb_h': 1080,
                'decoder': 2,
                'headtrack': 1,
            },
        )
        with self.assertRaises(struct.error):
            ep.parse_info(payload[:-1])


class BuilderEdgeValuesTest(unittest.TestCase):
    """Values a mutation run showed unguarded: pts above 32 bits, a u64 ping, a zero ctrl argument."""

    def test_video_pts_keeps_bits_above_32(self):
        pts = (1 << 40) + 7
        msg = ep.video_msg(b'', pts_us=pts, keyframe=False)
        self.assertEqual(struct.unpack('<Q', msg[ep.HDR_SIZE:ep.HDR_SIZE + 8])[0], pts)

    def test_ping_is_unsigned_and_masked_to_64_bits(self):
        msg = ep.ping_msg(-1)
        self.assertEqual(msg[ep.HDR_SIZE:], b'\xff' * 8)

    def test_ctrl_zero_arg_is_sent(self):
        # headtrack off is op 3 with arg 0: the zero byte must not be dropped
        msg = ep.ctrl_msg(ep.EP_OP_HEADTRACK, arg=0)
        self.assertEqual(msg, ep.header(ep.EP_CTRL, 2) + bytes([ep.EP_OP_HEADTRACK, 0]))


if __name__ == '__main__':
    unittest.main()
