"""Linux branch: --region parsing, VAAPI arguments, zmq crop@pan filter, Linux-only refusals."""
import sys
import types

import pytest
import eyepiece_pc as ep_pc


def _cmd(**kw):
    return ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture='x11grab', **kw)


def test_region_parsed_into_grab_args(monkeypatch):
    monkeypatch.setenv('DISPLAY', ':1')
    cmd = _cmd(encoder='libx264', region='1920x1080+10+600')
    assert cmd[cmd.index('-video_size') + 1] == '1920x1080'
    assert cmd[cmd.index('-i') + 1] == ':1+10,600'


def test_region_rejects_garbage():
    for bad in ('1920x1080', '1920x1080+0', 'abc', '1920x1080+0+0x'):
        with pytest.raises(SystemExit):
            _cmd(encoder='libx264', region=bad)


def test_vaapi_uses_hwupload_and_device(monkeypatch):
    monkeypatch.delenv('SHRAMKO_VAAPI_DEVICE', raising=False)
    monkeypatch.delenv('SHRAMKO_VAAPI_QP', raising=False)
    cmd = _cmd(encoder='h264_vaapi')
    assert cmd[cmd.index('-vf') + 1].endswith('format=nv12,hwupload')
    assert cmd[cmd.index('-vaapi_device') + 1] == '/dev/dri/renderD128'
    assert '-c:v' in cmd and cmd[cmd.index('-c:v') + 1] == 'h264_vaapi'
    assert cmd[cmd.index('-rc_mode') + 1] == 'CQP' and cmd[cmd.index('-qp') + 1] == '22'
    assert cmd[cmd.index('-aud') + 1] == '1' and 'h264_metadata' not in ' '.join(cmd)


@pytest.mark.parametrize('value, qp', (('18', '18'), (' 30 ', '30'), ('51', '51'), ('52', '22'),
                                       ('-5', '22'), ('22 -y', '22'), ('abc', '22'), ('', '22'),
                                       ('²', '22')))  # a superscript two: str.isdigit() says yes, int() refuses
def test_vaapi_qp_from_environment_is_validated(monkeypatch, value, qp):
    monkeypatch.setenv('SHRAMKO_VAAPI_QP', value)
    cmd = _cmd(encoder='h264_vaapi')
    assert cmd[cmd.index('-qp') + 1] == qp


def test_pan_filter_string_is_zmq_then_crop_pan():
    vf = _cmd(encoder='h264_vaapi', pan_port=5555)
    vf = vf[vf.index('-vf') + 1]
    assert vf.startswith('zmq=bind_address=tcp\\\\://127.0.0.1\\\\:5555,crop@pan=1920:1080:')
    assert vf.endswith('format=nv12,hwupload')


def test_pan_ignored_for_other_grabbers():
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture='gdigrab', encoder='libx264', pan_port=5555)
    assert 'zmq' not in ' '.join(cmd)


@pytest.mark.parametrize('argv', (['--pan'], ['--region', '1920x1080+0+0'], ['--encoder', 'h264_vaapi']))
def test_linux_only_flags_refused_elsewhere(monkeypatch, argv, capsys):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(argv)
    assert 'only available on Linux' in capsys.readouterr().err


def test_linux_only_flags_accepted_on_linux(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', True)
    monkeypatch.setitem(sys.modules, 'zmq', types.ModuleType('zmq'))  # --pan checks pyzmq at parsing
    a = ep_pc.parse_args(['--pan', '--region', '1920x1080+0+0', '--encoder', 'h264_vaapi'])
    assert a.pan and a.encoder == 'h264_vaapi'
