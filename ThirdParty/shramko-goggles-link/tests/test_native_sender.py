"""Native sender regression tests. No screen capture, network or goggles access."""
from pathlib import Path
import io
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender
from flvdemux import AUD, START


KEY = AUD + START + b'\x67sps' + START + b'\x68pps' + START + b'\x65slice'
PFRAME = AUD + START + b'\x41slice'


def record(au, key=False):
    return struct.pack('<4sIBQ', b'SGLF', len(au), key, 123) + au


class NativeCommands(unittest.TestCase):
    def test_native_arguments_and_explicit_helper_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / 'capture helper'
            helper.write_text('unused')
            helper.chmod(0o700)
            with mock.patch.object(sender, 'IS_MAC', True), \
                 mock.patch.dict(sender.os.environ, {'SHRAMKO_SCK': str(helper)}):
                for fps in (50, 100):
                    self.assertEqual(sender.native_command(fps, 20, 1, 2, frames=6),
                                     [str(helper), '--fps', str(fps), '--bitrate', '20000000', '--display', '1',
                                      '--keyint', str(fps * 2), '--frames', '6'])

    def test_unsupported_platform_zoom_and_encoder_refused(self):
        for mac, options in ((False, {}), (True, {'zoom': 1.5}), (True, {'encoder': 'libx264'})):
            with self.subTest(mac=mac, options=options), mock.patch.object(sender, 'IS_MAC', mac):
                with self.assertRaises(sender.StreamError):
                    sender.native_command(60, 20, 0, 1, **options)

    def test_test_pattern_probe_still_uses_ffmpeg(self):
        with mock.patch.object(sender, 'native_probe') as native, \
             mock.patch.object(sender.subprocess, 'run',
                               return_value=subprocess.CompletedProcess([], 0, b'', b'')) as run:
            self.assertEqual(sender.probe('ffmpeg', 'test', 'sck', 'libx264', 60, 0), (True, ''))
        native.assert_not_called()
        self.assertEqual(run.call_args.args[0][0], 'ffmpeg')
        self.assertIn('lavfi', run.call_args.args[0])

    def test_sck_cli_and_environment_are_mac_only(self):
        for mac in (False, True):
            for via_env in (False, True):
                with self.subTest(mac=mac, via_env=via_env), \
                     mock.patch.object(sender, 'IS_MAC', mac), \
                     mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': 'sck' if via_env else '',
                                                         'SHRAMKO_ENCODER': ''}), \
                     mock.patch('sys.stderr', new_callable=io.StringIO):
                    flags = [] if via_env else ['--capture', 'sck']
                    if mac:
                        self.assertEqual(sender.parse_args(flags).capture, 'sck')
                    else:
                        with self.assertRaises(SystemExit) as error:
                            sender.parse_args(flags)
                        self.assertEqual(error.exception.code, 2)

    def test_sck_pipeline_only_probes_videotoolbox(self):
        with mock.patch.object(sender, 'IS_MAC', True), \
             mock.patch.object(sender, 'ENCODERS', ['h264_nvenc', 'libx264']), \
             mock.patch.object(sender, '_adapter_names', return_value=[]), \
             mock.patch.object(sender, 'probe', return_value=(True, '')) as probe:
            self.assertEqual(list(sender.working_pipelines('ffmpeg', 'desktop', 0,
                                                          want_capture='sck', log=lambda _: None)),
                             [('sck', 'h264_videotoolbox')])
        probe.assert_called_once_with('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 100, 0)

    def test_unsupported_sck_pipeline_refuses_before_any_probe(self):
        for mac, encoder in ((False, None), (True, 'libx264'), (True, 'h264_nvenc')):
            with self.subTest(mac=mac, encoder=encoder), \
                 mock.patch.object(sender, 'IS_MAC', mac), mock.patch.object(sender, 'probe') as probe:
                with self.assertRaisesRegex(sender.StreamError, 'requires'):
                    list(sender.working_pipelines('ffmpeg', 'desktop', 0,
                                                  want_capture='sck', want_encoder=encoder))
            probe.assert_not_called()


class NativeProbe(unittest.TestCase):
    def results(self, refs=1, pictures=6):
        capture = record(KEY, True) + record(PFRAME) * 5
        trace = ('max_num_ref_frames 010 = %d\nlog2_max_frame_num_minus4 010 = 1\n'
                 'slice_type 00111 = 7\nslice_type 00101 = 5\n' % refs).encode()
        hashes = ('#dimensions 0: 1920x1080\n' + '0, 1, 1, 1, 1, hash\n' * pictures).encode()
        return [subprocess.CompletedProcess([], 0, capture, b''),
                subprocess.CompletedProcess([], 0, b'', trace),
                subprocess.CompletedProcess([], 0, hashes, b'')]

    def test_valid_five_bit_probe_is_decoded_before_acceptance(self):
        with mock.patch.object(sender, 'native_command', return_value=['helper']), \
             mock.patch.object(sender.subprocess, 'run', side_effect=self.results()) as run:
            self.assertEqual(sender.probe('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 60, 0),
                             (True, ''))
        self.assertEqual([call.kwargs['timeout'] for call in run.call_args_list], [12, 10, 10])
        self.assertIn('trace_headers', run.call_args_list[1].args[0])
        self.assertIn('framehash', run.call_args_list[2].args[0])

    def test_reference_mismatch_or_incomplete_decode_rejected(self):
        for refs, pictures in ((2, 6), (1, 5)):
            with self.subTest(refs=refs, pictures=pictures), \
                 mock.patch.object(sender, 'native_command', return_value=['helper']), \
                 mock.patch.object(sender.subprocess, 'run', side_effect=self.results(refs, pictures)):
                ok, error = sender.probe('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 60, 0)
                self.assertFalse(ok)
                self.assertTrue(error)

    def test_capture_timeout_is_reported(self):
        with mock.patch.object(sender, 'native_command', return_value=['helper']), \
             mock.patch.object(sender.subprocess, 'run', side_effect=subprocess.TimeoutExpired('helper', 12)):
            self.assertFalse(sender.probe('ffmpeg', 'desktop', 'sck',
                                          'h264_videotoolbox', 60, 0)[0])


class NativeReader(unittest.TestCase):
    def test_native_and_annexb_share_one_mib_cap_and_recover_at_fitting_idr(self):
        for native in (False, True):
            for first in (KEY, PFRAME):
                with self.subTest(native=native, first_is_key=first == KEY):
                    big = first + b'x' * (sender.IDR_CAP_BYTES + 1 - len(first))
                    big_idr = KEY + b'x' * (sender.IDR_CAP_BYTES + 1 - len(KEY))
                    fitting = KEY + b'x' * (sender.IDR_CAP_BYTES - len(KEY))
                    frames = [big, PFRAME, PFRAME, big_idr, PFRAME, fitting, PFRAME]
                    data = (b''.join(record(au, sender.is_idr(au)) for au in frames) if native
                            else b''.join(frames))
                    fq, clock, on_key = mock.Mock(), mock.Mock(), mock.Mock()
                    stats = {'filler_bytes': 0}
                    sender.encoder_reader(io.BytesIO(data), fq, sender.PileUpGuard(), stats,
                                          clock, on_key=on_key, native=native)
                    queued = [call.args[0][0] for call in fq.put.call_args_list]
                    self.assertEqual(queued, [fitting, PFRAME])
                    self.assertEqual(stats['idr_over_cap'], 2)
                    self.assertEqual(stats['idr_over_cap_bytes'], sender.IDR_CAP_BYTES + 1)
                    self.assertEqual(stats['cap_dropped'], 3)
                    self.assertTrue(stats['step_down'])
                    self.assertNotIn('reader_err', stats)
                    self.assertNotIn('capture_clock', stats)  # native timestamps remain untrusted
                    self.assertEqual(clock.skip.call_count, 5)
                    self.assertEqual(clock.next.call_count, 2)
                    on_key.assert_called_once_with(fitting)
                    fq.close.assert_called_once()

    def test_cap_is_applied_after_filler_removal_in_both_record_formats(self):
        fitting = KEY + b'x' * (sender.IDR_CAP_BYTES - len(KEY))
        filler = START + b'\x0c\xff\x80'
        for native in (False, True):
            with self.subTest(native=native):
                data = record(fitting + filler, True) if native else fitting + filler
                fq, stats = mock.Mock(), {'filler_bytes': 0}
                sender.encoder_reader(io.BytesIO(data), fq, sender.PileUpGuard(), stats,
                                      sender.PtsClock(), native=native)
                self.assertEqual(fq.put.call_args.args[0][0], fitting)
                self.assertEqual(stats['filler_bytes'], len(filler))
                self.assertEqual(stats.get('idr_over_cap', 0), 0)

    def read(self, data, fq=None, on_key=None, clock=lambda: 1):
        fq = fq or sender.FreshQueue(100, 1, clock=clock)
        stats = {'filler_bytes': 0}
        sender.encoder_reader(io.BytesIO(data), fq, sender.PileUpGuard(), stats,
                              sender.PtsClock(), clock=clock, on_key=on_key, native=True)
        return fq, stats

    def test_complete_record_is_queued_before_next_read_and_key_callback_runs(self):
        fq = sender.FreshQueue(100, 1, clock=lambda: 1)
        on_key = mock.Mock()
        stats = {'filler_bytes': 0}
        reads = iter([record(KEY, True), b''])

        def read(_size):
            data = next(reads)
            if not data:
                self.assertEqual(len(fq.items), 1)  # release did not wait for EOF / next picture
            return data

        stream = mock.Mock()
        stream.read.side_effect = read
        sender.encoder_reader(stream, fq, sender.PileUpGuard(), stats, sender.PtsClock(),
                              clock=lambda: 1, on_key=on_key, native=True)
        (au, _pts), key = fq.get()
        self.assertEqual(au, KEY)
        self.assertTrue(key)
        on_key.assert_called_once_with(KEY)
        self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_truncated_and_invalid_records_report_error_and_close_queue(self):
        for data in (record(KEY, True)[:-1], record(KEY, False), record(PFRAME, True), b'X' * 20):
            with self.subTest(data=data):
                fq, stats = self.read(data)
                self.assertIn('reader_err', stats)
                self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_filler_accounting_and_latest_frame_idr_recovery_remain_active(self):
        # Three queued pictures at 100 fps exceed the two-period freshness budget.
        filler = START + b'\x0c\xff\x80'
        fq, stats = self.read(record(KEY + filler, True) + record(PFRAME) * 3 + record(KEY, True))
        self.assertEqual(stats['filler_bytes'], len(filler))
        (au, _pts), key = fq.get()
        self.assertEqual(au, KEY)
        self.assertTrue(key)
        self.assertEqual(fq.dropped, 4)
        self.assertFalse(fq.need_idr)
        self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_native_frames_still_feed_pileup_guard(self):
        fq = sender.FreshQueue(100, 1, clock=lambda: 1)
        stats = {'filler_bytes': 0}
        guard = mock.Mock()
        guard.count.return_value = True
        sender.encoder_reader(io.BytesIO(record(KEY, True)), fq, guard, stats, sender.PtsClock(),
                              clock=lambda: 1, native=True)
        self.assertTrue(fq.pileup)
        guard.count.assert_called_once_with(1)


class NativeSession(unittest.TestCase):
    def test_native_cap_requests_restart_and_next_helper_uses_reduced_fractional_bitrate(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sender, 'IS_MAC', True), \
             mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            helper = Path(tmp) / 'helper'
            helper.touch()
            helper.chmod(0o700)
            args = sender.parse_args(['--capture', 'sck', '--opentrack-port', '0', '--log-frames'])
            args.mbit = 8.06
            args.on_stats = mock.Mock()
            big = KEY + b'x' * (sender.IDR_CAP_BYTES + 1 - len(KEY))
            procs = [mock.Mock(stdout=io.BytesIO(record(big, True) + record(PFRAME) + record(KEY, True))),
                     mock.Mock(stdout=io.BytesIO(record(KEY, True)))]
            sock = mock.Mock()
            tail = mock.Mock()
            tail.text.return_value = ''

            def thread(target, args=(), kwargs=None, **_options):
                worker = mock.Mock()
                if target is sender.encoder_reader:
                    worker.start.side_effect = lambda: target(*args, **(kwargs or {}))
                return worker

            with mock.patch.dict(sender.os.environ, {'SHRAMKO_SCK': str(helper)}), \
                 mock.patch.object(sender.socket, 'create_connection', return_value=sock), \
                 mock.patch.object(sender.threading, 'Thread', side_effect=thread), \
                 mock.patch.object(sender.subprocess, 'Popen', side_effect=procs) as spawn, \
                 mock.patch.object(sender, 'StderrTail', return_value=tail):
                result = sender.session(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100)
                self.assertEqual((result['reason'], result['err'], result['idr_over_cap']),
                                 ('restart', 'idr over cap', 1))
                self.assertEqual(args.mbit, 7.25)
                self.assertFalse(any(call.args[0][2] == sender.ep.EP_VIDEO for call in sock.sendall.call_args_list))
                self.assertFalse(any(call.args[0].startswith('video_tx ') for call in args.on_stats.call_args_list))
                result = sender.session(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100)
            self.assertEqual(result['sent'], 1)
            commands = [call.args[0] for call in spawn.call_args_list]
            self.assertEqual([cmd[cmd.index('--bitrate') + 1] for cmd in commands], ['8060000', '7250000'])
            attempts = [call.args[0] for call in args.on_stats.call_args_list if call.args[0].startswith('video_tx ')]
            self.assertEqual(len(attempts), 1)
            headers = [call.args[0] for call in args.on_stats.call_args_list if call.args[0].startswith('video_tx_session ')]
            self.assertIn('mbit=7.25', headers[-1])
            for proc in procs:
                proc.kill.assert_called_once()
                proc.wait.assert_called_once_with(timeout=3)

    def test_selected_50_and_100_fps_reach_native_session_without_remapping(self):
        for fps in (50, 100):
            with self.subTest(fps=fps), mock.patch.object(sender, 'IS_MAC', True), \
                 mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
                args = sender.parse_args(['--capture', 'sck', '--fps', str(fps)])
                with mock.patch.object(sender, 'native_command', return_value=['helper']) as command, \
                     mock.patch.object(sender.socket, 'create_connection', return_value=mock.Mock()), \
                     mock.patch.object(sender, 'OpentrackForwarder'), \
                     mock.patch.object(sender.threading, 'Thread'), \
                     mock.patch.object(sender.subprocess, 'Popen', side_effect=OSError('offline')):
                    with self.assertRaises(sender.GogglesLost):
                        sender._stream_one(args, 'ffmpeg', 'sck', 'h264_videotoolbox',
                                           dict(sent=0, shown=0, sessions=0), [], lambda _: None)
                self.assertEqual(command.call_args.args[0], fps)

    def test_native_session_uses_existing_stall_guard_and_bounded_cleanup(self):
        with mock.patch.object(sender, 'IS_MAC', True):
            args = sender.parse_args(['--capture', 'sck', '--encoder', 'h264_videotoolbox',
                                      '--opentrack-port', '0'])
        args.on_stats = mock.Mock()
        proc, sock, fq, tail = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        fq.get.return_value = None
        fq.pileup = False
        fq.stalled.return_value = True
        tail.last.return_value = ''
        tail.text.return_value = ''
        with mock.patch.object(sender, 'native_command', return_value=['helper']) as command, \
             mock.patch.object(sender.socket, 'create_connection', return_value=sock), \
             mock.patch.object(sender.threading, 'Thread') as thread, \
             mock.patch.object(sender.subprocess, 'Popen', return_value=proc), \
             mock.patch.object(sender, 'FreshQueue', return_value=fq), \
             mock.patch.object(sender, 'StderrTail', return_value=tail):
            result = sender.session(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100)
        self.assertEqual((result['reason'], result['err']), ('restart', 'encoder stalled'))
        command.assert_called_once_with(100, 40, 0, 1, frames=0, encoder='h264_videotoolbox', zoom=1.0,
                                        low_latency=False)
        feeder_call = [c for c in thread.call_args_list if c.kwargs['target'] is sender.encoder_reader][0]
        self.assertTrue(feeder_call.kwargs['kwargs']['native'])
        tail.start.assert_called_once()
        proc.kill.assert_called_once()
        proc.wait.assert_called_once_with(timeout=3)
        tail.join.assert_called_once_with(1.0)
        sock.close.assert_called_once()

    def test_ffmpeg_session_keeps_upstream_x264_threads(self):
        with mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            args = sender.parse_args(['--source', 'test', '--encoder', 'libx264', '--x264-threads', '4'])
        # Stop at process creation after the command has been built (no actual encoder/socket).
        with mock.patch.object(sender, 'encoder_command', wraps=sender.encoder_command) as command, \
             mock.patch.object(sender.socket, 'create_connection', return_value=mock.Mock()), \
             mock.patch.object(sender, 'OpentrackForwarder'), \
             mock.patch.object(sender.threading, 'Thread'), \
             mock.patch.object(sender.subprocess, 'Popen', side_effect=OSError('offline')):
            result = sender.session(args, 'ffmpeg', 'test', 'libx264', 50)
            self.assertEqual(result['reason'], 'lost')
        self.assertEqual(command.call_args.kwargs['x264_threads'], 4)


class FrameDiagnostics(unittest.TestCase):
    def test_exact_wire_bytes_are_logged_before_send_even_when_send_fails(self):
        for failure in (None, OSError('socket closed')):
            with self.subTest(failure=failure):
                events = []
                sock = mock.Mock()

                def send(data):
                    events.append(('send', data))
                    if failure:
                        raise failure

                sock.sendall.side_effect = send
                with mock.patch.object(sender.time, 'monotonic_ns', return_value=9876543210):
                    if failure:
                        with self.assertRaises(OSError):
                            sender.send_video(sock, KEY, 1234, True, lambda line: events.append(('log', line)))
                    else:
                        sender.send_video(sock, KEY, 1234, True, lambda line: events.append(('log', line)))
                self.assertEqual([kind for kind, _ in events], ['log', 'send'])
                wire = events[1][1]
                magic, msg_type, flags, payload_size = struct.unpack('<2sBBI', wire[:8])
                self.assertEqual((magic, msg_type, flags, payload_size), (b'EP', 1, 1, 12 + len(KEY)))
                self.assertEqual(wire[8:20], struct.pack('<QBBBB', 1234, 0, 0, 0, 0))
                self.assertEqual(wire[20:], KEY)
                fields = dict(token.split('=', 1) for token in events[0][1].split()[1:])
                self.assertEqual(fields, dict(state='attempt', mono_us='9876543', pts_us='1234',
                                              kind='capture', key='1', au_bytes=str(len(KEY)),
                                              payload_bytes=str(payload_size), wire_bytes=str(len(wire))))

    def test_logging_does_not_add_a_separate_ep_payload_size_policy(self):
        # A mock socket only: the upstream reader owns the 1 MiB policy before this helper.
        au = b'x' * sender.ep.EP_MAX_PAYLOAD
        sock, log = mock.Mock(), mock.Mock()
        sender.send_video(sock, au, 9, False, log)
        self.assertEqual(len(sock.sendall.call_args.args[0]), len(au) + 20)
        self.assertIn('state=attempt', log.call_args.args[0])
        self.assertIn('payload_bytes=%d' % (len(au) + 12), log.call_args.args[0])

    def test_logging_is_default_off_and_enabled_cli_callback_flushes(self):
        with mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            self.assertFalse(sender.parse_args([]).log_frames)
            enabled = sender.parse_args(['--log-frames'])
        with mock.patch('builtins.print') as output:
            enabled.on_stats('frame diagnostic')
        output.assert_called_once_with('frame diagnostic', flush=True)
        sock = mock.Mock()
        with mock.patch.object(sender.time, 'monotonic_ns') as clock:
            sender.send_video(sock, PFRAME, 42, False)
        clock.assert_not_called()
        self.assertEqual(sock.sendall.call_args.args[0], sender.ep.video_msg(PFRAME, 42, False))


class FrameDiagnosticSession(unittest.TestCase):
    def run_fake(self, kind='capture', enabled=True):
        with mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            args = sender.parse_args(['--source', 'test', '--opentrack-port', '0'])
        args.log_frames = enabled
        args.on_stats = mock.Mock()
        au = KEY
        if kind == 'health':
            args.health_monitor = mock.Mock(paused=True, health='hot')
            args.pause_frame = au
        elif kind == 'idle':
            args.idle_watch = mock.Mock(paused=True)
            args.idle_frame = au
        proc, sock, fq, tail = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        end = sender.FreshQueue.END
        fq.get.side_effect = [((au, 123), True), end]
        fq.pileup = False
        fq.stalled.return_value = False
        fq.need_restart.return_value = False
        fq.dropped = 0
        tail.text.return_value = ''
        factory = mock.Mock(return_value=fq, END=end)
        with mock.patch.object(sender, 'encoder_command', return_value=['fake']), \
             mock.patch.object(sender.socket, 'create_connection', return_value=sock), \
             mock.patch.object(sender.threading, 'Thread'), \
             mock.patch.object(sender.subprocess, 'Popen', return_value=proc), \
             mock.patch.object(sender, 'FreshQueue', factory), \
             mock.patch.object(sender, 'StderrTail', return_value=tail), \
             mock.patch.object(sender.time, 'monotonic', return_value=2):
            sender.session(args, 'ffmpeg', 'test', 'libx264', 50)
        proc.kill.assert_called_once()
        proc.wait.assert_called_once_with(timeout=3)
        tail.join.assert_called_once_with(1.0)
        sock.close.assert_called_once()
        messages = [call.args[0] for call in sock.sendall.call_args_list if call.args[0][2] == sender.ep.EP_VIDEO]
        return args.on_stats, messages

    def test_capture_health_idle_and_disabled_paths_use_consistent_diagnostics(self):
        for kind, enabled in (('capture', True), ('health', True), ('idle', True), ('capture', False)):
            with self.subTest(kind=kind, enabled=enabled):
                log, messages = self.run_fake(kind, enabled)
                self.assertEqual(len(messages), 1)
                self.assertEqual(messages[0][20:], KEY)
                if enabled:
                    lines = [call.args[0] for call in log.call_args_list]
                    self.assertEqual(lines[0], 'video_tx_session capture=test encoder=libx264 fps=50 mbit=40 display=0')
                    frames = [line for line in lines if line.startswith('video_tx ')]
                    self.assertEqual(len(frames), 1)
                    self.assertIn('state=attempt', frames[0])
                    self.assertIn('kind=' + kind, frames[0])
                else:   # u164-vbv V3: the encoder buffer line is the one stats line without frame logging
                    self.assertEqual([c.args[0] for c in log.call_args_list
                                      if not c.args[0].startswith('encoder buffer ')], [])

    def test_linux_pan_region_and_x264_thread_arguments_survive_merge(self):
        with mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            args = sender.parse_args([])
        args.pan, args.region, args.x264_threads = True, '1920x1080+0+600', 4
        probe_socket = mock.MagicMock()
        probe_socket.__enter__.return_value.getsockname.return_value = ('127.0.0.1', 4321)
        with mock.patch.object(sender.socket, 'socket', return_value=probe_socket), \
             mock.patch.object(sender.socket, 'create_connection', return_value=mock.Mock()), \
             mock.patch.object(sender, 'OpentrackForwarder'), \
             mock.patch.object(sender.threading, 'Thread'), \
             mock.patch.object(sender.subprocess, 'Popen', side_effect=OSError('offline')), \
             mock.patch.object(sender, 'encoder_command', wraps=sender.encoder_command) as command:
            result = sender.session(args, 'ffmpeg', 'x11grab', 'libx264', 50)
            self.assertEqual(result['reason'], 'lost')
        self.assertEqual(command.call_args.kwargs['region'], '1920x1080+0+600')
        self.assertEqual(command.call_args.kwargs['pan_port'], 4321)
        self.assertEqual(command.call_args.kwargs['x264_threads'], 4)
        self.assertTrue(args.headtrack)


if __name__ == '__main__':
    unittest.main()
