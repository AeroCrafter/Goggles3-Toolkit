"""Stage 2 of lane t2-b: monitor choice (issue #4) through the fake DXGI layer."""
import json
from pathlib import Path

import pytest

import autotune
import eyepiece_pc

FIX = Path(__file__).parent / 'fixtures' / 'adapters'


class FakeDxgi:
    def __init__(self, raw):
        self.raw = raw

    def adapters(self):
        return self.raw


class NoNvml:
    """nvml.dll that fails to start: no temperatures, nothing real touched."""

    def nvmlInit_v2(self):
        return 1


def _raw(name='issue4'):
    return json.loads((FIX / (name + '.json')).read_text(encoding='utf-8'))['dxgi']


def _analysis(raw=None):
    return autotune.analyse(platform='windows', dxgi=FakeDxgi(raw if raw is not None else _raw()), nvml=NoNvml())


def test_monitor_by_number_and_by_name_give_the_24_inch_ddagrab_index():
    a = _analysis()
    for text in ('1', 'DELL P2422H 24', 'dell p2422h 24', '\\\\.\\DISPLAY2', 'DISPLAY2'):
        m = autotune.resolve_monitor(a, text)
        assert (m['width'], m['height']) == (1920, 1080), text
        assert autotune.ddagrab_target(m) == {'adapter': 0, 'output_idx': 1, 'device_args': []}
        assert m['ddagrab_output_idx'] == 1


def test_sender_resolves_the_name_through_autotune():
    a = _analysis()
    # the merged sender matches the device name only; labels and short names need autotune.resolve_monitor
    args = type('A', (), {'monitor': '\\\\.\\DISPLAY2', 'display': 0})()
    assert eyepiece_pc.resolve_monitor(args, log=lambda s: None, analyse=lambda: a) == 1


def test_unknown_name_lists_monitors_exit_2_nothing_started():
    a = _analysis()
    out, started = [], []
    code = autotune.start_on_monitor('LG 27', lambda m, t: started.append(m) or 0, analysis=a, out=out.append)
    assert code == 2 and started == []
    text = '\n'.join(out)
    assert "'LG 27' not found" in text
    assert '0  5120x1440  120 Hz  NVIDIA GeForce RTX 3080' in text and 'primary' in text
    assert '1  1920x1080  60 Hz' in text and 'DELL P2422H 24' in text
    with pytest.raises(autotune.MonitorNotFound):
        autotune.resolve_monitor(a, '7')


def test_default_is_the_primary_monitor_not_output_0():
    raw = _raw()
    outs = raw[0]['outputs']
    outs[0]['primary'], outs[1]['primary'] = False, True   # the 24-inch is the main display
    a = _analysis(raw)
    m = autotune.resolve_monitor(a, None)
    assert (m['width'], m['height'], m['ddagrab_output_idx']) == (1920, 1080, 1)
    seen = []
    assert autotune.start_on_monitor(None, lambda m, t: seen.append(t) or 0, analysis=a, out=lambda s: None) == 0
    assert seen == [{'adapter': 0, 'output_idx': 1, 'device_args': []}]


def test_monitor_on_the_second_adapter_needs_its_d3d11_device():
    raw = _raw()
    second = raw[0]['outputs'].pop(1)
    raw.insert(0, {'name': 'Intel(R) UHD Graphics', 'vendor_id': 0x8086, 'luid': [0, 1], 'dedicated_bytes': 0,
                   'flags': 0, 'outputs': [dict(second, primary=True)]})
    raw[1]['outputs'][0]['primary'] = False
    a = _analysis(raw)
    m = autotune.resolve_monitor(a, '1')
    assert m['adapter'] == 'NVIDIA GeForce RTX 3080' and (m['width'], m['height']) == (5120, 1440)
    assert autotune.ddagrab_target(m) == {'adapter': 1, 'output_idx': 0,
                                          'device_args': ['-init_hw_device', 'd3d11va=dda:1',
                                                          '-filter_hw_device', 'dda']}


def test_list_lines_and_ultrawide_hint():
    a = _analysis()
    lines = autotune.monitor_lines(a)
    assert lines[0].startswith('0  5120x1440  120 Hz  NVIDIA GeForce RTX 3080')
    assert lines[0].endswith('primary')
    assert lines[1].strip() == '32:9 shows as 1920x540 in the goggles; `--zoom` crops the sides'
    assert not any('hint' in x for x in lines[2:]) and len(lines) == 3
    assert autotune._aspect_hint(3440, 1440) == '21:9 shows as 1920x804 in the goggles; `--zoom` crops the sides'
    assert autotune._aspect_hint(2560, 1440) is None and autotune._aspect_hint(1920, 1200) is None
    assert [m['index'] for m in a['monitors']] == [0, 1]
    assert json.loads(json.dumps(a))['monitors'][1]['ddagrab_output_idx'] == 1
