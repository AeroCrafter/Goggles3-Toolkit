"""'Capture ended' on the bridge path: a plain hint when NVENC refused the capture's frames (live 03.12).

The fixture is the start and the last line of the real encoder log of attempt 2, step 4 (gfxcapture + h264_nvenc on a
hybrid Intel + NVIDIA laptop): `OpenEncodeSessionEx failed: no encode device`. No device, no ffmpeg, no upstream.
"""
import shutil
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

import bridge_goggles2 as bridge  # noqa: E402

FLAG = '--experimental-bridge'
FIXTURE = ROOT / 'tests' / 'fixtures' / 'encoder-nvenc-no-encode-device.txt'   # *.log is git-ignored
OTHER_END = ("Input #0, lavfi, from 'gfxcapture=monitor_idx=0':\n"
             "[out#0/avi @ 0000025dc4e23c80] video:51234KiB audio:0KiB\n"
             "Exiting normally, received signal 2.\n")


def dev():
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
                verdict='not_zv902', layout={4: 'ff/43/01'})


def run_with_capture_end(tmp_path, encoder_log, capture):
    """run_bridge with a fake engine that ends like upstream when ffmpeg stops: RuntimeError('Capture ended. See ...')."""
    class Engine:
        def __init__(self, settings, log_path, **kw):
            pass

        def run(self):
            raise RuntimeError('Capture ended. See %s' % encoder_log)
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))
    up.engine = types.SimpleNamespace(
        BridgeEngine=Engine,
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=8,
                                                                       capture=kw.get('capture') or 'gfxcapture',
                                                                       encoder='nvenc'),
        encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'])
    argv = [FLAG] + (['--capture=%s' % capture] if capture else [])
    with pytest.raises(bridge.BridgeError) as info:
        bridge.run_bridge(dev(), argv, lambda t='': None, lambda t: None, log_dir=tmp_path, up=up,
                          transport=lambda dll: pytest.fail('nothing opened'), console_close=lambda on_close: (lambda: None))
    return str(info.value)


def test_real_nvenc_refusal_with_gfxcapture_says_try_ddagrab(tmp_path):
    # t4-c r2 R2: the bridge default is ddagrab now; gfxcapture comes only from --capture=gfxcapture
    log = tmp_path / 'bridge-20261203-121155.encoder-1.log'
    shutil.copyfile(FIXTURE, log)
    text = run_with_capture_end(tmp_path, log, 'gfxcapture')
    assert text.startswith('Capture ended. See %s' % log)
    assert 'did not accept the frames of this capture method (gfxcapture)' in text
    assert 'laptops with two graphics cards' in text
    assert text.rstrip().endswith('Start the program again with --capture=ddagrab.')


def test_each_marker_alone_gives_the_hint(tmp_path):
    for i, line in enumerate(('[h264_nvenc @ 01] OpenEncodeSessionEx failed: out of memory (10): (no details)',
                              '[h264_nvenc @ 01] something: No Encode Device')):
        log = tmp_path / ('enc-%d.log' % i)
        log.write_text(line + '\n')
        assert '--capture=ddagrab' in bridge.capture_ended_hint('Capture ended. See %s' % log, 'gfxcapture')


def test_other_capture_end_keeps_the_old_text(tmp_path):
    log = tmp_path / 'bridge-1.encoder-1.log'
    log.write_text(OTHER_END)
    assert run_with_capture_end(tmp_path, log, 'gfxcapture') == 'Capture ended. See %s' % log


def test_ddagrab_with_the_same_refusal_gets_no_ddagrab_hint(tmp_path):
    log = tmp_path / 'bridge-1.encoder-1.log'
    shutil.copyfile(FIXTURE, log)
    text = run_with_capture_end(tmp_path, log, 'ddagrab')
    assert text == 'Capture ended. See %s' % log and 'ddagrab' not in text.split(str(log))[-1]


def test_missing_log_or_other_error_gives_no_hint(tmp_path):
    assert bridge.capture_ended_hint('Capture ended. See %s' % (tmp_path / 'gone.log'), 'gfxcapture') == ''
    assert bridge.capture_ended_hint('no encode device', 'gfxcapture') == ''
