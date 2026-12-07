"""Stage 3 of lane t2-b: hybrid-laptop messages (issue #3) from adapter sets and probe results."""
import json
import re
from pathlib import Path

import autotune
import eyepiece_pc

FIX = Path(__file__).parent / 'fixtures'


class FakeDxgi:
    def __init__(self, raw):
        self.raw = raw

    def adapters(self):
        return self.raw


class NoNvml:
    def nvmlInit_v2(self):
        return 1


def _analysis(name):
    raw = json.loads((FIX / 'adapters' / (name + '.json')).read_text(encoding='utf-8'))['dxgi']
    return autotune.analyse(platform='windows', dxgi=FakeDxgi(raw), nvml=NoNvml())


def _issue3():
    text = (FIX / 'autotune' / 'issue3_stderr.txt').read_text(encoding='utf-8')
    return (False, ' | '.join(eyepiece_pc.error_lines(text)))


OK = (True, '')
SKIP = {'skipped': True, 'ok': False}
LAPTOP = 'This laptop draws the screen on Intel(R) UHD Graphics. The NVIDIA GeForce RTX 3070 Laptop GPU has ' \
         'no monitor attached, so encoding there costs two extra copies. Using Intel Quick Sync: the ' \
         'NVIDIA GeForce RTX 3070 Laptop GPU stays free for the game.'


def test_issue3_laptop_exact_messages():
    probes = {'h264_nvenc': _issue3(), 'h264_amf': SKIP, 'h264_qsv': OK}
    msgs = autotune.explain(_analysis('laptop'), probes)
    assert msgs[0] == LAPTOP
    assert msgs[1].startswith('NVENC did not open: [h264_nvenc @ 000001a2b3c4d5e6] OpenEncodeSessionEx failed')
    assert 'driver may be too old for this ffmpeg (needs ' in msgs[1] and 'laptop power saving' in msgs[1]
    assert msgs[2] == 'No AMD graphics found, so the AMD encoder is not tried.'
    assert len(msgs) == 3


def test_hybrid_message_names_only_the_encoder_the_plan_uses():
    """Review bb r1 #1: (a) must not say "Using Intel Quick Sync" when the plan's first encoder is NVENC."""
    a = _analysis('laptop')
    for preset, manual in (('quality', None), ('fps', 'h264_nvenc')):
        p = autotune.plan(a, autotune.Options(preset=preset, encoder=manual), cache={'entries': {}}, ffmpeg='')
        first = p.pipelines[0].encoder
        assert first == 'h264_nvenc'
        for m in p.messages:
            assert 'Using Intel Quick Sync' not in m, m
            for enc, word in (('h264_qsv', 'Quick Sync'),):
                if 'Using ' + word in m:
                    assert first == enc
        assert any('Simulator fps preset keeps the NVIDIA GeForce RTX 3070 Laptop GPU free' in m for m in p.messages)
    qsv = autotune.plan(a, autotune.Options(preset='fps'), cache={'entries': {}}, ffmpeg='')
    assert qsv.pipelines[0].encoder == 'h264_qsv' and LAPTOP in qsv.messages


def test_nvenc_failure_text_names_no_unverified_version():
    """Review bb r1 #2: no driver or API number the bundled ffmpeg was not checked against."""
    msgs = autotune.explain(_analysis('laptop'), {'h264_nvenc': _issue3(), 'h264_qsv': OK})
    nv = [m for m in msgs if m.startswith('NVENC did not open')]
    assert nv and not re.search(r'\b(5\d\d|1[0-9]\.\d)\b', nv[0].split('failed', 1)[-1]), nv[0]


def test_game_gpu_is_the_only_encoder():
    probes = {'h264_nvenc': OK, 'h264_amf': SKIP, 'h264_qsv': (False, 'Error: no device')}
    msgs = autotune.explain(_analysis('desktop'), probes)
    assert msgs[0] == ('Encoding on NVIDIA GeForce RTX 4080 next to the game; if the game stutters, choose '
                       'the Simulator fps preset.')


def test_only_software_works():
    probes = {'h264_nvenc': (False, 'x'), 'h264_amf': SKIP, 'h264_qsv': (False, 'y')}
    msgs = autotune.explain(_analysis('laptop'), probes)
    assert 'No hardware encoder opened: 50 fps, higher CPU load.' in msgs
    assert not any('Encoding on' in m for m in msgs)


def test_monitor_on_other_adapter_than_encoder():
    a = _analysis('laptop')
    msgs = autotune.explain(a, {'h264_nvenc': OK, 'h264_qsv': OK},
                            selected={'encoder': 'h264_nvenc', 'monitor': 0})
    f = [m for m in msgs if 'copied between the two GPUs' in m]
    assert len(f) == 1 and 'Intel(R) UHD Graphics' in f[0] and 'RTX 3070' in f[0]
    same = autotune.explain(a, {'h264_nvenc': OK, 'h264_qsv': OK}, selected={'encoder': 'h264_qsv', 'monitor': 0})
    assert not any('copied between' in m for m in same)


def test_nothing_to_say_on_a_plain_desktop_with_all_working_and_no_latency_numbers():
    for name, probes in (('desktop', {'h264_nvenc': OK, 'h264_qsv': OK}),
                         ('laptop', {'h264_nvenc': _issue3(), 'h264_amf': SKIP, 'h264_qsv': OK})):
        for m in autotune.explain(_analysis(name), probes):
            assert not re.search(r'\d+(\.\d+)?\s*(ms|milli)', m, re.I), m
    assert autotune.explain(_analysis('desktop'), {'h264_nvenc': OK, 'h264_qsv': OK}) == []
    assert autotune.explain({}, {}) == []
