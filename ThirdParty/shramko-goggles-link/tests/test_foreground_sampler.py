"""Lane t3-d stage d1.2: the launcher-side sampler (program in front, fullscreen, display mode, GPU).

Privacy rule under test (ADV-19 B2, lead decision 4): the samples stay in memory; the sampler writes no file,
prints nothing and calls no logger, so the program in front never reaches the run log."""
import ast
import builtins
import io
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest

import foreground as fg

SRC = Path(__file__).resolve().parent.parent / 'orchestrator' / 'foreground.py'
EXE_PATTERN = re.compile(r'[A-Za-z0-9._ -]{1,64}\.exe')


def _probes(exe='Liftoff.exe', full=True, mode='1920x1080@144', temp=61, load=87):
    return {'foreground': lambda: {'exe': exe, 'fullscreen': full, 'mode': mode},
            'gpu': lambda: {'gpu_temp_c': temp, 'gpu_load_pct': load}}


def test_sample_fields():
    s = fg.Sampler(probes=_probes()).sample_once()
    assert set(s) == set(fg.FIELDS)
    assert (s['exe'], s['fullscreen'], s['mode'], s['gpu_temp_c'], s['gpu_load_pct']) == \
        ('Liftoff.exe', True, '1920x1080@144', 61, 87)


@pytest.mark.parametrize('path,want', [
    (r'C:\Users\Someone\Games\Liftoff\Liftoff.exe', 'Liftoff.exe'),
    (r'D:\SteamLibrary\steamapps\common\VelociDrone\VELOCIDRONE.EXE', 'VELOCIDRONE.exe'),
    (r'C:\Program Files\Mozilla Firefox\firefox.exe', 'firefox.exe'),
    (r'C:\Users\Анна\Игра\игра.exe', ''),                     # not the pattern: dropped, never kept
    ('My private chat - Window title', ''),
    ('x' * 80 + '.exe', ''),
    (None, ''),
])
def test_exe_base_name_only(path, want):
    got = fg.exe_base(path)
    assert got == want
    assert got == '' or EXE_PATTERN.fullmatch(got)


def test_probe_output_is_cleaned():
    s = fg.Sampler(probes={'foreground': lambda: {'exe': r'C:\a\b\Game.exe', 'title': 'secret', 'fullscreen': 'yes',
                                                  'mode': 'big'},
                           'gpu': lambda: {'gpu_temp_c': 'hot', 'gpu_load_pct': True}}).sample_once()
    assert s['exe'] == 'Game.exe' and 'title' not in s
    assert (s['fullscreen'], s['mode'], s['gpu_temp_c'], s['gpu_load_pct']) == (None, '', None, None)


def test_failing_probe_gives_empty_fields():
    def boom():
        raise OSError('access denied')
    s = fg.Sampler(probes={'foreground': boom, 'gpu': lambda: None}).sample_once()
    assert (s['exe'], s['fullscreen'], s['mode'], s['gpu_temp_c'], s['gpu_load_pct']) == ('', None, '', None, None)


def test_ring_is_bounded():
    smp = fg.Sampler(size=5, probes=_probes())
    for _ in range(50):
        smp._add(smp.sample_once())
    assert len(smp.snapshot()) == 5


def test_mode_text_and_gpu_through_gpu_probe(monkeypatch):
    assert fg.mode_text((2560, 1440, 144)) == '2560x1440@144'
    assert fg.mode_text((2560, 1440, None)) == '2560x1440'
    assert fg.mode_text(None) == ''

    class FakeGp:
        @staticmethod
        def gpu_temps():
            return {'NVIDIA A': 55, 'NVIDIA B': 71}

        @staticmethod
        def _nvml_dll():
            return None

    monkeypatch.setattr(fg, '_gpu_probe', lambda: FakeGp)
    assert fg._gpu() == {'gpu_temp_c': 71}


def test_thread_samples_and_stop_is_bounded():
    smp = fg.Sampler(period_s=0.01, probes=_probes())
    smp.start()
    deadline = time.monotonic() + 3
    while not smp.snapshot() and time.monotonic() < deadline:
        time.sleep(0.01)
    t = time.monotonic()
    assert smp.stop(timeout=1.0) is True
    assert time.monotonic() - t < 1.0
    assert smp.snapshot() and smp._thread.daemon


def test_hanging_probe_does_not_block_snapshot_or_stop():
    entered, release = threading.Event(), threading.Event()

    def hang():
        entered.set()
        release.wait(10)
        return {}
    smp = fg.Sampler(period_s=0.01, probes={'foreground': hang, 'gpu': lambda: {}})
    smp._add({'t_s': 0.0})
    smp.start()
    try:
        assert entered.wait(3)
        t = time.monotonic()
        assert smp.snapshot() == [{'t_s': 0.0}]
        assert time.monotonic() - t < 0.2
        t = time.monotonic()
        assert smp.stop(timeout=0.3) is False         # the thread is stuck in the probe; stop() still returns
        assert time.monotonic() - t < 0.8
    finally:
        release.set()
    assert smp.stop(timeout=2.0) is True


def test_non_windows_probes_are_empty_without_windows_modules(monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes, 'WinDLL', lambda *a, **k: (_ for _ in ()).throw(AssertionError('WinDLL')),
                        raising=False)
    probes = fg.default_probes(platform='linux')
    assert probes['foreground']() == {} and probes['gpu']() == {}
    s = fg.Sampler(probes=probes).sample_once()
    assert (s['exe'], s['mode'], s['gpu_temp_c']) == ('', '', None)
    tree = ast.parse(SRC.read_text(encoding='utf-8'))
    top = {a.name.split('.')[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    top |= {n.module.split('.')[0] for n in tree.body if isinstance(n, ast.ImportFrom)}
    assert top <= {'collections', 'ntpath', 'os', 're', 'sys', 'threading', 'time'}


# ---------------------------------------------------------------- privacy: memory only (ADV-19 B2)

class _Spy:
    """Records every file open, logger call and console write while active."""

    def __init__(self, monkeypatch):
        self.calls = []
        real_open, real_os_open = builtins.open, os.open

        def spy_open(*a, **k):
            if threading.current_thread() is not threading.main_thread() or self.armed:
                self.calls.append(('open', a[:1]))
            return real_open(*a, **k)

        def spy_os_open(*a, **k):
            self.calls.append(('os.open', a[:1]))
            return real_os_open(*a, **k)

        def spy_log(logger, level, msg, *a, **k):
            self.calls.append(('log', logger.name, msg))
        self.armed = True
        monkeypatch.setattr(builtins, 'open', spy_open)
        monkeypatch.setattr(io, 'open', spy_open)
        monkeypatch.setattr(os, 'open', spy_os_open)
        monkeypatch.setattr(logging.Logger, '_log', spy_log)


def _exercise(probes):
    smp = fg.Sampler(period_s=0.01, probes=probes)
    smp.start()
    deadline = time.monotonic() + 3
    while len(smp.snapshot()) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    smp.stop(timeout=1.0)
    smp.sample_once()
    return fg.summarise(smp.snapshot())


def test_sampler_writes_no_file_and_calls_no_logger(monkeypatch, capsys):
    spy = _Spy(monkeypatch)
    summary = _exercise(_probes())
    assert summary['exe_counts'].get('Liftoff.exe', 0) >= 3
    assert spy.calls == []
    out, err = capsys.readouterr()
    assert 'Liftoff' not in out + err and out + err == ''


def test_privacy_spy_catches_a_leak(monkeypatch, tmp_path):
    """Control: the spy above does see a probe that logs or writes, so its empty record means something."""
    spy = _Spy(monkeypatch)
    leak = tmp_path / 'leak.txt'

    def leaky():
        logging.getLogger('shramko').warning('foreground %s', 'Liftoff.exe')
        with open(leak, 'a', encoding='utf-8') as f:
            f.write('Liftoff.exe\n')
        return {'exe': 'Liftoff.exe'}
    _exercise({'foreground': leaky, 'gpu': lambda: {}})
    kinds = {c[0] for c in spy.calls}
    assert 'log' in kinds and 'open' in kinds


def test_source_has_no_logger_file_print_or_window_title():
    src = SRC.read_text(encoding='utf-8')
    assert not re.search(r'^\s*(import|from)\s+logging', src, re.M)
    assert not re.search(r'(?<![\w.])open\(|\bprint\(|\.write\(|GetWindowText', src)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows probes')
def test_real_windows_probes_never_raise():
    s = fg.Sampler().sample_once()
    assert s['exe'] == '' or EXE_PATTERN.fullmatch(s['exe'])
    assert s['mode'] == '' or re.fullmatch(r'\d+x\d+(@\d+)?', s['mode'])
