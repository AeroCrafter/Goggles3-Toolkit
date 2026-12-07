"""libx264 fallback: one slice per frame and High profile (issue #48)."""
import eyepiece_pc as ep_pc


def _x264_params(args):
    return dict(p.split('=', 1) for p in args[args.index('-x264-params') + 1].split(':'))


def test_libx264_one_thread_8x8dct_high():
    args = ep_pc._encoder_args('libx264', 50, 40, 1)
    params = _x264_params(args)
    assert params['threads'] == '1'
    assert params['8x8dct'] == '1'
    assert args[args.index('-profile:v') + 1] == 'high'
    assert params['bframes'] == '0' and params['ref'] == '1' and params['aud'] == '1'
    assert 'frame-threads' not in params and '-threads' not in args


def test_libx264_thread_override():
    args = ep_pc._encoder_args('libx264', 50, 40, 1, x264_threads=4)
    assert _x264_params(args)['threads'] == '4'
    assert _x264_params(ep_pc._encoder_args('libx264', 50, 40, 1, x264_threads=0))['threads'] == '1'


def test_option_reaches_command_and_parser():
    assert ep_pc.parse_args([]).x264_threads == 1
    a = ep_pc.parse_args(['--x264-threads', '3'])
    cmd = ep_pc.encoder_command('ffmpeg', 'test', 50, 40, 0, 1, encoder='libx264', x264_threads=a.x264_threads)
    assert 'threads=3' in cmd[cmd.index('-x264-params') + 1]


def test_hardware_branches_unchanged_by_thread_option():
    for enc in ('h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox'):
        assert ep_pc._encoder_args(enc, 100, 40, 1) == ep_pc._encoder_args(enc, 100, 40, 1, x264_threads=8)
        assert 'threads' not in ' '.join(ep_pc._encoder_args(enc, 100, 40, 1))
