"""Tests for macos-native/validate.py (stream validator from PR #11 by jonkers71).

Most tests are pure Python. Decoded identity integration tests use FFmpeg and libx264.
Run: python -X utf8 -m pytest tests/test_validate_stream.py   (or python -X utf8 tests/test_validate_stream.py)
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'macos-native'))

import validate  # noqa: E402


def field(name, value, width):
    return f'[trace_headers @ 0x1] 0          {name:<40} {value:0{width}b} = {value}'


def nal(kind, ref=3):
    return [field('nal_ref_idc', ref, 2), field('nal_unit_type', kind, 5)]


def stream(pictures, frame_bits=4, poc_bits=5, aud=True, poc_step=1, refs=None, gop=None):
    """Trace of `pictures` access units, IDR at 0 (and every `gop`), P slices after it."""
    lines = []
    since = ref_count = 0
    for i in range(pictures):
        idr = i == 0 or (gop and i % gop == 0)
        if idr:
            since = ref_count = 0
        if aud:
            lines += nal(9, 0)
        if idr:
            lines += nal(7) + [field('seq_parameter_set_id', 0, 1),
                               field('log2_max_frame_num_minus4', frame_bits - 4, 3),
                               field('max_num_ref_frames', 1, 3),
                               field('frame_mbs_only_flag', 1, 1)]
            lines += nal(8) + [field('pic_parameter_set_id', 0, 1), field('seq_parameter_set_id', 0, 1),
                               field('num_ref_idx_l0_default_active_minus1', 0, 1)]
        ref = 3 if refs is None or refs[i] else 0
        lines += nal(5 if idr else 1, ref)
        lines += [field('first_mb_in_slice', 0, 1), field('slice_type', 7 if idr else 5, 4),
                  field('pic_parameter_set_id', 0, 1),
                  field('frame_num', ref_count % (1 << frame_bits), frame_bits),
                  field('pic_order_cnt_lsb', (since * poc_step) % (1 << poc_bits), poc_bits)]
        if ref:
            ref_count += 1
        since += 1
    return lines


def run(check, lines, frames):
    with contextlib.redirect_stdout(io.StringIO()):
        check(lines, frames)


class DefaultPath(unittest.TestCase):
    """The stream as VideoToolbox emits it, with no SPS/slice rewrite (the default path)."""

    def test_unrewritten_stream_passes(self):
        # 8-bit frame_num, no AUDs, POC step 2 that wraps inside the IDR period.
        lines = stream(300, frame_bits=8, poc_bits=8, aud=False, poc_step=2, gop=200)
        run(validate.validate_trace_default, lines, 300)

    def test_non_reference_pictures_do_not_advance_frame_num(self):
        refs = [i % 2 == 0 for i in range(20)]
        run(validate.validate_trace_default, stream(20, frame_bits=6, refs=refs), 20)

    def test_missing_idr_parameter_sets_fail(self):
        lines = [line for line in stream(5, aud=False) if 'nal_unit_type' not in line or '= 8' not in line]
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, lines, 5)

    def test_wrong_frame_num_fails(self):
        lines = stream(5, frame_bits=5)
        bad = field('frame_num', 1, 5)
        lines[[i for i, line in enumerate(lines) if 'frame_num ' in line][2]] = bad
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, lines, 5)

    def test_stuck_poc_fails(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, stream(5, poc_step=0), 5)

    def test_frame_count_mismatch_fails(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, stream(5), 6)


class RewrittenPath(unittest.TestCase):
    """The author's strict check stays as he wrote it, behind --rewritten."""

    def test_rewritten_stream_passes(self):
        run(validate.validate_trace, stream(40, frame_bits=4, poc_bits=5), 40)

    def test_strict_check_rejects_unrewritten_stream(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace, stream(40, frame_bits=8, aud=False), 40)


class AdjacentIdr(unittest.TestCase):
    """Two IDR pictures in a row fail on both trace paths unless allow_adjacent_idr (PR #82)."""
    def test_default_path_refuses_two_idrs(self):
        with self.assertRaisesRegex(SystemExit, r'pictures 0 and 1'):
            run(validate.validate_trace_default, stream(4, frame_bits=8, aud=False, gop=1), 4)

    def test_rewritten_path_refuses_two_idrs(self):
        with self.assertRaisesRegex(SystemExit, r'pictures 0 and 1'):
            run(validate.validate_trace, stream(4, gop=1), 4)

    def test_flag_allows_two_idrs(self):
        with contextlib.redirect_stdout(io.StringIO()):
            validate.validate_trace_default(stream(4, frame_bits=8, aud=False, gop=1), 4, True)
            validate.validate_trace(stream(4, gop=1), 4, True)

    def test_late_adjacent_pair_reports_picture_indices(self):
        for check in (validate.validate_trace_default, validate.validate_trace):
            with self.subTest(path=check.__name__), self.assertRaisesRegex(SystemExit, r'pictures 2 and 3'):
                run(check, stream(3, gop=2) + stream(1), 4)


START = b'\0\0\0\1'
AUD = START + b'\x09\xf0'
KEY_AU = AUD + START + b'\x67\x42' + START + b'\x68\xce' + START + b'\x65\x88'
P_AU = AUD + START + b'\x41\x9a'


def sglf(au, flags, t_us=0, magic=b'SGLF'):
    return validate.SGLF.pack(magic, len(au), flags, t_us) + au


def check(data, allow=False):
    with contextlib.redirect_stdout(io.StringIO()):
        records = validate.read_sglf(data)
        validate.check_sglf(records, allow)
        validate.report_sglf_times(records)
    return records


class SglfRecords(unittest.TestCase):
    """--sglf: the record layout of macos-native/sgl-capture, checked before FFmpeg (PR #82)."""
    def test_layout_matches_the_sender(self):
        import struct
        self.assertEqual(validate.SGLF.format, '<4sIBQ')
        self.assertEqual(validate.SGLF.size, struct.calcsize('<4sIBQ'))

    def test_good_records_pass(self):
        data = sglf(KEY_AU, 1, 1000) + sglf(P_AU, 0, 11000) + sglf(P_AU, 0, 21000)
        records = check(data)
        self.assertEqual([r[1] for r in records], [1, 0, 0])
        self.assertEqual(records[1][3], P_AU)

    def test_broken_records_fail_with_offset(self):
        good = sglf(KEY_AU, 1)
        cases = {
            'bad magic': good + sglf(P_AU, 0, magic=b'SGLX'),
            'truncated header': good + sglf(P_AU, 0)[:10],
            'truncated access unit': good + sglf(P_AU, 0)[:-1],
            'unknown flag bits': good + sglf(P_AU, 2),
            'keyframe flag is not set': good + sglf(KEY_AU, 0),
            'no IDR slice': good + sglf(P_AU, 1),
            'two keyframes in a row': good + sglf(KEY_AU, 1),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(SystemExit, f'record 1 at byte {len(good)}.*{message}'):
                check(data)

    def test_access_unit_layout_fails(self):
        for au in (P_AU[len(AUD):],                    # no AUD first
                   AUD + P_AU,                         # two AUDs
                   AUD,                                # no slice
                   AUD + START + b'\x65\x88'):         # keyframe without SPS and PPS
            with self.subTest(au=au), self.assertRaises(SystemExit):
                check(sglf(au, 1 if b'\x65' in au else 0))

    def test_length_limits(self):
        with self.assertRaisesRegex(SystemExit, 'length 0'):
            check(validate.SGLF.pack(b'SGLF', 0, 0, 0))
        with self.assertRaisesRegex(SystemExit, 'outside'):
            check(validate.SGLF.pack(b'SGLF', validate.SGLF_MAX + 1, 0, 0))

    def test_adjacent_keyframes_allowed_with_flag(self):
        self.assertEqual(len(check(sglf(KEY_AU, 1) + sglf(KEY_AU, 1), allow=True)), 2)

    def test_empty_nal_and_misplaced_parameter_sets_fail(self):
        prefix = sglf(KEY_AU, 1) + sglf(P_AU, 0)
        _, aud, sps, pps, idr = KEY_AU.split(START)
        misplaced = START + START.join((aud, idr, sps, pps))
        for message, record in (
            ('empty NAL unit', sglf(P_AU + START, 0)),
            ('keyframe must start with AUD, SPS, PPS', sglf(misplaced, 1)),
        ):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, f'record 2 at byte {len(prefix)}.*{message}'):
                check(prefix + record)


class SglfCommandLine(unittest.TestCase):
    """Exercise --sglf through argument parsing, with the downstream checks stubbed."""

    def run_sglf(self, data, frames, *options):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'input.sglf'
            path.write_bytes(data)
            with patch.object(sys, 'argv', ['validate.py', str(path), str(frames), '--sglf', *options]):
                validate.main()

    def test_adjacent_idr_opt_out_reaches_downstream(self):
        data = sglf(KEY_AU, 1) + sglf(KEY_AU, 1)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(validate, 'validate_stream') as downstream:
            with self.assertRaisesRegex(SystemExit, r'two keyframes in a row'):
                self.run_sglf(data, 2)
            downstream.assert_not_called()
            self.run_sglf(data, 2, '--allow-adjacent-idr')
        downstream.assert_called_once()
        self.assertTrue(downstream.call_args.args[0].allow_adjacent_idr)

    def test_record_count_mismatch_stops_before_stream_validation(self):
        data = sglf(KEY_AU, 1) + sglf(P_AU, 0)
        for expected in (1, 3):
            with (
                self.subTest(expected=expected),
                contextlib.redirect_stdout(io.StringIO()),
                patch.object(validate, 'validate_stream') as downstream,
            ):
                with self.assertRaisesRegex(SystemExit, f'2 SGLF records, expected {expected}'):
                    self.run_sglf(data, expected)
                downstream.assert_not_called()

    def test_equal_and_backward_times_reach_stream_validation(self):
        data = sglf(KEY_AU, 1, 1000) + sglf(P_AU, 0, 11000) + sglf(KEY_AU, 1, 11000) + sglf(P_AU, 0, 6000)
        output = io.StringIO()

        def check_unwrapped_stream(args, stream):
            self.assertEqual(Path(stream).read_bytes(), (KEY_AU + P_AU) * 2)

        with (
            contextlib.redirect_stdout(output),
            patch.object(validate, 'validate_stream', side_effect=check_unwrapped_stream) as downstream,
        ):
            self.run_sglf(data, 4)
        downstream.assert_called_once()
        self.assertIn('1 equal and 1 backward steps', output.getvalue())
        self.assertIn('first backward step at record 3', output.getvalue())


class SoftwareDecode(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / 'input.h264'
        path.write_bytes(KEY_AU + P_AU)
        self.path = path
        self.args = SimpleNamespace(ffmpeg='ffmpeg', frames=2, size='1920x1080',
                                    rewritten=False, allow_adjacent_idr=False)
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        trace = self.enterContext(patch.object(validate.subprocess, 'Popen')).return_value.__enter__.return_value
        trace.stderr = stream(2)
        trace.wait.return_value = 0
        self.decode = self.enterContext(patch.object(validate.subprocess, 'check_output'))

    def test_decoder_rejection_leaves_ffmpeg_stderr_visible(self):
        self.decode.side_effect = subprocess.CalledProcessError(7, ['ffmpeg'])
        with self.assertRaises(SystemExit) as raised:
            validate.validate_stream(self.args, self.path)
        self.assertEqual(raised.exception.code,
                         'software decoder rejected the stream (FFmpeg exit status 7; its messages are above)')
        self.assertIsNone(self.decode.call_args.kwargs.get('stderr'))
        self.assertNotIn('"decoded"', self.output.getvalue())

    def test_signal_termination_is_reported_separately(self):
        self.decode.side_effect = subprocess.CalledProcessError(-9, ['ffmpeg'])
        with self.assertRaises(SystemExit) as raised:
            validate.validate_stream(self.args, self.path)
        self.assertEqual(raised.exception.code, 'FFmpeg was stopped by signal 9 during the software decode')
        self.assertNotIn('"decoded"', self.output.getvalue())

    def test_success_still_reports_decoded_and_distinct_frames(self):
        self.decode.return_value = '#dimensions 0: 1920x1080\n0, hash-a\n1, hash-b\n'
        validate.validate_stream(self.args, self.path)
        self.assertEqual(self.output.getvalue().splitlines()[-1], '{"decoded": 2, "distinct": 2}')
        self.assertIsNone(self.decode.call_args.kwargs.get('stderr'))


def marker_row(identity, low=16, high=235):
    return bytes(high if bit == '1' else low for bit in f'1010{identity:032b}0101')


class DecodedIdentity(unittest.TestCase):
    def test_threshold_guards_and_uint32_boundary(self):
        clean = marker_row(0, low=125, high=126) + marker_row(0xffffffff, low=125, high=126)
        validate.check_markers(clean, [0, 0xffffffff])
        for offset, sample in ((0, 125), (1, 126), (36, 126), (37, 125)):
            with self.subTest(offset=offset, sample=sample):
                bad = bytearray(clean)
                bad[offset] = sample
                with self.assertRaisesRegex(SystemExit, 'unreadable marker in decoded picture 0'):
                    validate.check_markers(bad, [0, 0xffffffff])

    def test_identity_order_and_counts(self):
        expected = [4, 9, 16, 25]
        cases = [
            ([4, 9, 16], '3 pictures, expected 4'),
            ([4, 9, 16, 25, 36], '5 pictures, expected 4'),
            ([4, 9, 16, 16], 'picture 3 has identity 16, expected 25'),
            ([4, 9, 30, 25], 'picture 2 has identity 30, expected 16'),
            ([4, 25, 16, 9], 'picture 1 has identity 25, expected 9'),
            ([4, 16, 25, 9], 'picture 1 has identity 16, expected 9'),
        ]
        for actual, message in cases:
            with self.subTest(actual=actual), self.assertRaisesRegex(SystemExit, message):
                validate.check_markers(b''.join(map(marker_row, actual)), expected)
        with self.assertRaisesRegex(SystemExit, 'incomplete decoded marker row'):
            validate.check_markers(marker_row(4)[:-1], [4])

    def test_invalid_expected_id_files_are_cli_errors(self):
        path = Path(self.enterContext(TemporaryDirectory())) / 'expected.json'
        argv = ['validate.py', 'unused.h264', '2', '--expect-ids', str(path)]
        cases = [
            (None, 'cannot read expected identities'),
            (bytes([255]), 'cannot read expected identities'),
            (b'[1,', 'cannot read expected identities'),
            (b'{"ids":[1,2]}', 'JSON array'),
            (b'[]', 'expected 2 identities'),
            (b'[1]', 'expected 2 identities'),
            (b'[1,2,3]', 'expected 2 identities'),
            *[(f'[1,{value}]'.encode(), 'identity at index 1') for value in
              ('null', 'true', 'false', '"2"', '2.0', '2.5', '-1', '4294967296', 'NaN', 'Infinity', '[]', '{}')],
        ]
        for content, message in cases:
            if content is not None:
                path.write_bytes(content)
            with (
                self.subTest(content=content),
                patch.object(sys, 'argv', argv),
                patch.object(validate, 'validate_stream') as validate_stream,
                contextlib.redirect_stderr(io.StringIO()) as errors,
                self.assertRaises(SystemExit) as raised,
            ):
                validate.main()
            self.assertEqual(raised.exception.code, 2)
            self.assertIn(message, errors.getvalue())
            validate_stream.assert_not_called()

    def test_identity_mode_cannot_succeed_after_framehash_alone(self):
        path = Path(self.enterContext(TemporaryDirectory())) / 'input.h264'
        path.write_bytes(KEY_AU + P_AU)
        args = SimpleNamespace(ffmpeg='ffmpeg', frames=2, size='1280x48',
                               rewritten=False, allow_adjacent_idr=False, expect_ids=[1, 2])
        framehash = '#dimensions 0: 1280x48\n0, hash-a\n1, hash-b\n'
        trace = self.enterContext(patch.object(validate.subprocess, 'Popen')).return_value.__enter__.return_value
        trace.stderr = stream(2)
        trace.wait.return_value = 0
        with (
            patch.object(validate.subprocess, 'check_output', side_effect=[framehash, marker_row(1)]) as decode,
            contextlib.redirect_stdout(io.StringIO()) as output,
            self.assertRaisesRegex(SystemExit, 'marker decoder returned 1 pictures, expected 2'),
        ):
            validate.validate_stream(args, path)
        self.assertEqual(decode.call_count, 2)
        command = decode.call_args.args[0]
        self.assertIn('-xerror', command)
        self.assertEqual(command[command.index('-err_detect') + 1], 'explode')
        self.assertEqual(command[command.index('-fps_mode') + 1], 'passthrough')
        self.assertNotIn('verified_identities', output.getvalue())


class SoftwareDecodedIdentity(unittest.TestCase):
    SIZE = '1280x48'
    EXPECTED = (4094, 4095, 4096, 4097, 0xffffffff)

    @classmethod
    def setUpClass(cls):
        configured = os.environ.get('SHRAMKO_FFMPEG')
        cls.ffmpeg = shutil.which(configured if configured is not None else 'ffmpeg')
        if not cls.ffmpeg:
            if configured is not None:
                raise RuntimeError(f'SHRAMKO_FFMPEG is not executable: {configured!r}')
            raise unittest.SkipTest('FFmpeg unavailable on PATH and SHRAMKO_FFMPEG is unset')
        encoders = subprocess.check_output(
            [cls.ffmpeg, '-nostdin', '-hide_banner', '-encoders'], text=True, timeout=15,
        )
        if not re.search(r'^\s*V\S*\s+libx264\s', encoders, re.MULTILINE):
            if configured is not None:
                raise RuntimeError('SHRAMKO_FFMPEG lacks the required libx264 encoder')
            raise unittest.SkipTest('FFmpeg on PATH does not provide the libx264 encoder')
        cls.script = Path(validate.__file__).resolve()

    @classmethod
    def encode(cls, identities):
        def frame(identity):
            row = marker_row(identity) if identity is not None else bytes([110]) * 40
            stripe = b''.join(bytes([sample]) * 32 for sample in row)
            return bytes([110]) * (1280 * 16) + stripe * 32 + bytes([128]) * (1280 * 48 // 2)

        result = subprocess.run(
            [cls.ffmpeg, '-nostdin', '-hide_banner', '-v', 'error', '-f', 'rawvideo',
             '-pixel_format', 'yuv420p', '-video_size', cls.SIZE, '-framerate', '60', '-i', 'pipe:0',
             '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '24',
             '-x264-params', 'aud=1:bframes=0:ref=1:keyint=60:min-keyint=60:scenecut=0:threads=1',
             '-f', 'h264', 'pipe:1'],
            input=b''.join(map(frame, identities)), capture_output=True, check=True, timeout=30,
        )
        return re.sub(rb'\x00\x00(?:\x00)?\x01', lambda _: validate.START, result.stdout)

    @staticmethod
    def wrap_sglf(data):
        units = re.split(rb'(?=\x00\x00\x00\x01\x09)', data)[1:]
        return b''.join(sglf(au, int(i == 0), i * 16667) for i, au in enumerate(units))

    def run_validator(self, data, *, wrapped=False, identities=True):
        with TemporaryDirectory() as folder:
            stream_path = Path(folder) / 'stream'
            stream_path.write_bytes(data)
            args = [sys.executable, str(self.script), str(stream_path), str(len(self.EXPECTED)),
                    '--ffmpeg', self.ffmpeg, '--size', self.SIZE]
            if wrapped:
                args.append('--sglf')
            if identities:
                expected_path = Path(folder) / 'expected.json'
                expected_path.write_text(json.dumps(self.EXPECTED), encoding='utf-8')
                args += ['--expect-ids', str(expected_path)]
            return subprocess.run(args, capture_output=True, text=True, timeout=30)

    def test_clean_annexb_and_sglf(self):
        data = self.encode(self.EXPECTED)
        for wrapped, payload in ((False, data), (True, self.wrap_sglf(data))):
            with self.subTest(wrapped=wrapped):
                result = self.run_validator(payload, wrapped=wrapped)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout.splitlines()[-1])['verified_identities'], len(self.EXPECTED))

    def test_equal_count_mutations_pass_default_and_fail_identity(self):
        a, b, c, d, e = self.EXPECTED
        cases = {
            'duplicate': (a, b, b, d, e),
            'replacement': (a, 70, c, d, e),
            'non-adjacent swap': (a, d, c, b, e),
            'three-cycle': (a, c, d, b, e),
            'unreadable marker': (a, b, None, d, e),
        }
        for label, actual in cases.items():
            with self.subTest(label=label):
                data = self.encode(actual)
                default = self.run_validator(data, identities=False)
                self.assertEqual(default.returncode, 0, default.stderr)
                self.assertEqual(json.loads(default.stdout.splitlines()[-1])['decoded'], len(self.EXPECTED))
                strict = self.run_validator(data)
                self.assertEqual(strict.returncode, 1, strict.stderr)
                diagnostic = 'unreadable marker' if label == 'unreadable marker' else 'has identity'
                self.assertIn(diagnostic, strict.stderr)
                self.assertNotIn('verified_identities', strict.stdout)

    def test_missing_picture_and_truncated_final_au(self):
        missing = self.run_validator(self.encode(self.EXPECTED[:-1]))
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn('incomplete stream', missing.stderr)
        data = self.encode(self.EXPECTED)
        last_au = data.rindex(validate.START + b'\x09')
        raw = self.run_validator(data[:last_au + 11])
        self.assertEqual(raw.returncode, 1, raw.stderr)
        self.assertNotIn('verified_identities', raw.stdout)
        wrapped = self.run_validator(self.wrap_sglf(data)[:-1], wrapped=True)
        self.assertEqual(wrapped.returncode, 1, wrapped.stderr)
        self.assertIn('truncated access unit', wrapped.stderr)


if __name__ == '__main__':
    unittest.main()
