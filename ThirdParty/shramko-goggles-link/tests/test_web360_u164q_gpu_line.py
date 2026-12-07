"""u164-q Q1b: one log line per browser start naming the GPU the page draws on; never a stop.

The replies are SystemInfo.getInfo shapes: the one measured on this PC (Chrome 158, RTX 4090, evidence
U:/Temp/goggles-video/train-164/u164-q/result-new.json) and an Optimus laptop shape where Chromium's primary device
is Intel while ANGLE draws on NVIDIA. No browser runs here."""
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
from web360 import browser as wb  # noqa: E402
from web360 import session as ws  # noqa: E402

RTX = {'vendorId': 4318, 'deviceId': 9860, 'deviceString': 'NVIDIA GeForce RTX 4090', 'driverVendor': 'NVIDIA',
       'driverVersion': '32.0.16.1692', 'vendorString': ''}
BASIC = {'vendorId': 5140, 'deviceId': 140, 'deviceString': 'Microsoft Basic Render Driver', 'driverVendor': '',
         'driverVersion': '10.0.19041.5794', 'vendorString': ''}
MEASURED = {'gpu': {'devices': [RTX, BASIC], 'auxAttributes': {
    'glRenderer': 'ANGLE (NVIDIA, NVIDIA GeForce RTX 4090 (0x00002684) Direct3D11 vs_5_0 ps_5_0, D3D11-32.0.16.1692)'}}}
INTEL = {'vendorId': 0x8086, 'deviceId': 0x9a60, 'deviceString': 'Intel(R) UHD Graphics', 'driverVendor': 'Intel',
         'driverVersion': '31.0.101.4502'}
LAPTOP_3070 = {'vendorId': 0x10de, 'deviceId': 0x24dd, 'deviceString': 'NVIDIA GeForce RTX 3070 Laptop GPU',
               'driverVendor': 'NVIDIA', 'driverVersion': '32.0.15.6094'}


def _optimus(renderer):
    return {'gpu': {'devices': [INTEL, LAPTOP_3070], 'auxAttributes': {'glRenderer': renderer}}}


def test_the_measured_reply_names_the_rtx():
    line, name = wb.gpu_summary(MEASURED)
    assert line.startswith('web360 gpu: NVIDIA NVIDIA GeForce RTX 4090 32.0.16.1692 (ANGLE (NVIDIA'), line
    assert '2 GPUs' in line and name == 'NVIDIA GeForce RTX 4090'


def test_optimus_names_the_adapter_angle_draws_on_not_the_primary():
    line, name = wb.gpu_summary(_optimus('ANGLE (NVIDIA, NVIDIA GeForce RTX 3070 Laptop GPU (0x000024DD) Direct3D11 '
                                         'vs_5_0 ps_5_0, D3D11)'))
    assert name == 'NVIDIA GeForce RTX 3070 Laptop GPU' and '32.0.15.6094' in line, line
    line, name = wb.gpu_summary(_optimus('ANGLE (Intel, Intel(R) UHD Graphics (0x00009A60) Direct3D11 vs_5_0 ps_5_0, '
                                         'D3D11)'))
    assert name == 'Intel(R) UHD Graphics' and line.startswith('web360 gpu: Intel Intel(R) UHD Graphics 31.0'), line


def test_unknown_when_the_reply_has_no_device():
    for reply in (None, {}, {'gpu': {}}, {'gpu': {'devices': []}}):
        line, name = wb.gpu_summary(reply)
        assert line.startswith('web360 gpu: unknown (') and name is None, (reply, line)


def test_a_strange_reply_is_unknown_not_an_error():
    line, name = wb.gpu_summary({'gpu': {'devices': 'not a list of devices', 'auxAttributes': []}})
    assert line.startswith('web360 gpu: unknown (') and name is None, line


class _Browser:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.timeouts = reply, error, []

    def system_info(self, timeout):
        self.timeouts.append(timeout)
        if self.error:
            raise self.error
        return self.reply


def _session():
    return ws.Web360Session('deovr', {}, say=lambda line: None)


def test_session_says_the_gpu_line_once():
    s = _session()
    b = _Browser(MEASURED)
    s._log_gpu(b)
    gpu = [x for x in s.lines if x.startswith('web360 gpu:')]
    assert len(gpu) == 1 and 'RTX 4090' in gpu[0] and s.gpu_name == 'NVIDIA GeForce RTX 4090'
    assert b.timeouts == [wb.GPU_INFO_S]


def test_session_error_is_unknown_and_never_raises():
    s = _session()
    s._log_gpu(_Browser(error=ConnectionRefusedError('port closed')))
    assert s.lines == ['web360 gpu: unknown (ConnectionRefusedError: port closed)'] and s.gpu_name is None
    s2 = _session()
    s2._log_gpu(object())                   # a browser object without the call (test fakes)
    assert s2.lines[0].startswith('web360 gpu: unknown (')


def test_nothing_is_said_after_stop():
    s = _session()
    s._stop.set()
    s._log_gpu(_Browser(MEASURED))
    assert s.lines == []


def test_launch_starts_the_gpu_line_beside_the_start(monkeypatch):
    """_launch() asks once per browser start, in its own thread (the start never waits for the GPU info)."""
    s = _session()
    asked = threading.Event()

    class B(_Browser):
        left_ended, profile_note = 0, None

        def system_info(self, timeout):
            asked.set()
            return MEASURED

    class C:
        def send(self, *a, **k):
            return {}
    monkeypatch.setattr(ws.wb.Browser, 'launch', classmethod(lambda cls, *a, **k: B()))
    monkeypatch.setattr(s, '_connect', lambda: setattr(s, 'cdp', C()))
    s._launch()
    assert asked.wait(5.0)
    for t in threading.enumerate():
        if t.name == 'web360-gpu':
            t.join(5.0)
    assert [x for x in s.lines if x.startswith('web360 gpu: NVIDIA')], s.lines
