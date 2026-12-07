"""Stage 1 of lane t2-b: adapters and monitors through a fake DXGI layer."""
import json
import threading
import time
from pathlib import Path

import gpu_probe as gp

FIX = Path(__file__).parent / 'fixtures' / 'adapters'


class FakeDxgi:
    def __init__(self, raw):
        self.raw = raw

    def adapters(self):
        return self.raw


class FakeNvml:
    """Mimics the nvml.dll entry points the reader calls."""

    def __init__(self, temps):
        self.temps = list(temps.items())

    def nvmlInit_v2(self):
        return 0

    def nvmlShutdown(self):
        return 0

    def nvmlDeviceGetCount_v2(self, ref):
        ref._obj.value = len(self.temps)
        return 0

    def nvmlDeviceGetHandleByIndex_v2(self, i, ref):
        ref._obj.value = i + 1
        return 0

    def nvmlDeviceGetName(self, h, buf, n):
        buf.value = self.temps[h.value - 1][0].encode()
        return 0

    def nvmlDeviceGetTemperature(self, h, kind, ref):
        ref._obj.value = self.temps[h.value - 1][1]
        return 0


def _load(name):
    return json.loads((FIX / (name + '.json')).read_text(encoding='utf-8'))


def _analyze(name):
    f = _load(name)
    return gp.analyze('windows', dxgi=FakeDxgi(f['dxgi']), nvml=FakeNvml(f['nvml']))


def test_laptop_igpu_owns_the_only_output_rtx_none():
    a = _analyze('laptop')
    assert [x['vendor'] for x in a['adapters']] == ['intel', 'nvidia', 'microsoft']
    igpu, rtx, soft = a['adapters']
    assert len(igpu['outputs']) == 1 and rtx['outputs'] == []
    o = igpu['outputs'][0]
    assert (o['width'], o['height'], o['refresh_hz'], o['primary']) == (2560, 1440, 165, True)
    assert igpu['dedicated_mb'] == 128 and rtx['dedicated_mb'] == 8192
    assert soft['software'] is True and igpu['software'] is False
    assert rtx['temp_c'] == 52 and igpu['temp_c'] is None
    assert a['monitors'] == [{'index': 0, 'name': '\\\\.\\DISPLAY1', 'width': 2560, 'height': 1440,
                              'refresh_hz': 165, 'adapter': 'Intel(R) UHD Graphics', 'adapter_index': 0,
                              'output_index': 0, 'primary': True}]
    assert igpu['luid'] == '00000000:0000ef32'
    assert a['reasons'] == []


def test_desktop_rtx_owns_two_outputs():
    a = _analyze('desktop')
    assert len(a['adapters']) == 1 and a['adapters'][0]['vendor'] == 'nvidia'
    m = a['monitors']
    assert [(x['width'], x['height'], x['primary'], x['output_index']) for x in m] == \
        [(5120, 1440, True, 0), (1920, 1080, False, 1)]
    assert all(x['adapter'] == 'NVIDIA GeForce RTX 4080' for x in m)
    assert a['adapters'][0]['outputs'][1]['left'] == 5120
    json.dumps(a)  # plain data


def test_failure_gives_empty_list_and_reason_never_raises():
    class Boom:
        def adapters(self):
            raise OSError('no dxgi')
    a = gp.analyze('windows', dxgi=Boom())
    assert a['adapters'] == [] and a['monitors'] == []
    assert len(a['reasons']) == 1 and 'no dxgi' in a['reasons'][0]


def test_two_second_budget(monkeypatch):
    class Hang:
        def adapters(self):
            time.sleep(30)
    monkeypatch.setattr(gp, 'BUDGET_S', 0.2)
    t0 = time.time()
    a = gp.analyze('windows', dxgi=Hang())
    assert time.time() - t0 < 2 and a['adapters'] == []
    assert 'no answer' in a['reasons'][0]


def test_no_nvml_means_no_temperature():
    f = _load('laptop')
    a = gp.analyze('windows', dxgi=FakeDxgi(f['dxgi']), nvml=FakeNvml({}))
    assert all(x['temp_c'] is None for x in a['adapters'])
    assert gp.gpu_temps(_nvml=FakeNvml({'X': 70})) == {'X': 70}


def test_linux_system_adapter_from_xrandr():
    text = ('Monitors: 2\n 0: +*eDP-1 1920/344x1080/194+0+0  eDP-1\n'
            ' 1: +HDMI-1 2560/597x1440/336+1920+0  HDMI-1\n')
    a = gp.analyze('linux', runner=lambda cmd: text)
    assert [x['name'] for x in a['adapters']] == ['system']
    assert [(m['width'], m['height'], m['primary']) for m in a['monitors']] == \
        [(1920, 1080, True), (2560, 1440, False)]


def test_macos_system_adapter_from_avfoundation():
    text = '[AVFoundation indev @ 0x1] [0] FaceTime\n[AVFoundation indev @ 0x1] [1] Capture screen 0\n'
    a = gp.analyze('macos', runner=lambda cmd: text)
    assert a['adapters'][0]['name'] == 'system' and a['monitors'][0]['name'] == 'Capture screen 0'
    assert a['adapters'][0]['temp_c'] is None


def test_real_layer_does_not_raise_here():
    a = gp.analyze()
    assert set(a) == {'platform', 'adapters', 'monitors', 'reasons'}


def test_temp_cache_never_waits_for_nvml():
    calls = []

    def slow_read():
        calls.append(time.monotonic())
        time.sleep(0.3)                                   # NVML taking its time
        return {'GPU': 71}

    c = gp.TempCache(read=slow_read, period_s=0.05)
    t0 = time.monotonic()
    assert c.get() == {}                                  # nothing read yet, and no waiting for it
    assert time.monotonic() - t0 < 0.05
    deadline = time.monotonic() + 3
    while c.get() != {'GPU': 71} and time.monotonic() < deadline:
        time.sleep(0.01)
    assert c.get() == {'GPU': 71} and c.t_value is not None
    t0 = time.monotonic()
    for _ in range(100):
        c.get()
    assert time.monotonic() - t0 < 0.05                   # reads never block on a running NVML call
    assert c.thread is not None and c.thread.daemon


def test_temp_cache_keeps_the_last_value_when_a_read_fails():
    seq = iter([{'GPU': 60}])

    def read():
        try:
            return next(seq)
        except StopIteration:
            raise RuntimeError('nvml gone')

    c = gp.TempCache(read=read, period_s=0.02)
    c.get()
    deadline = time.monotonic() + 3
    while c.get() != {'GPU': 60} and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)                                       # several failed reads later
    assert c.get() == {'GPU': 60}


def test_temp_cache_forgets_a_reading_that_got_old():
    gate = threading.Event()

    def read():
        if gate.is_set():
            time.sleep(10)                                # NVML hangs from now on
        gate.set()
        return {'GPU': 80}

    c = gp.TempCache(read=read, period_s=0.02, max_age_s=0.3)
    c.get()
    deadline = time.monotonic() + 3
    while c.get() != {'GPU': 80} and time.monotonic() < deadline:
        time.sleep(0.01)
    assert c.get() == {'GPU': 80}
    time.sleep(0.5)
    assert c.get() == {}                                  # unknown, not the old 80 C


def test_temp_cache_hung_nvml_holds_one_thread():
    calls = []

    def hung():
        calls.append(threading.current_thread())
        time.sleep(10)
        return {}

    c = gp.TempCache(read=hung, period_s=0.01)
    c.get()
    time.sleep(0.3)                                       # many periods: still the one call, on the cache thread
    assert calls == [c.thread]
    assert c.get() == {}


def test_temp_cache_thread_ends_when_nobody_asks_and_comes_back():
    """#159 F3: the NVML thread ends with the session (nobody calls get() for max_age_s), and the next
    session's get() starts it again."""
    calls = []
    c = gp.TempCache(read=lambda: calls.append(1) or {'GPU': 50}, period_s=0.02, max_age_s=0.1)
    c.get()
    first = c.thread
    deadline = time.monotonic() + 3
    while c.thread is not None and time.monotonic() < deadline:
        time.sleep(0.02)                                  # nobody asks
    assert c.thread is None
    first.join(1)
    assert not first.is_alive()
    n = len(calls)
    time.sleep(0.3)                                       # 15 periods: no NVML call
    assert len(calls) == n
    c.get()                                               # a new session asks again
    assert c.thread is not None and c.thread is not first
    deadline = time.monotonic() + 3
    while len(calls) == n and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(calls) > n
    while c.get() != {'GPU': 50} and time.monotonic() < deadline:
        time.sleep(0.01)
    assert c.get() == {'GPU': 50}


def test_temp_cache_reads_nvml_directly():
    assert gp.TempCache().read is gp._read_nvml          # no _budget thread per reading


def test_step_policy_default_reads_the_cache(monkeypatch):
    import autotune
    monkeypatch.setattr(gp, 'cached_temps', lambda: {'GPU': 90})
    monkeypatch.setattr(gp, 'gpu_temps', lambda *a: (_ for _ in ()).throw(AssertionError('blocking read')))
    assert autotune._default_temps() == {'GPU': 90}
