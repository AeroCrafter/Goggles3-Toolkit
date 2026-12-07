"""macOS / Linux launcher: goggles that are on USB but not answering yet are asked again, not given up on.

Seen live 02.12: the app started the launcher right after the goggles appeared on USB; they were still
starting, detect() got no answer and enable() raised 'the goggles did not answer on USB'.
(#62, IIIEBA; the TinkerGlass guard of main is stubbed: the fake goggles have no USB descriptors.)
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
import goggles_link_mac as launcher  # noqa: E402

SILENT = {'model': None, 'firmware': None, 'handshake_ok': False}
OK = {'model': 'DJI Goggles 3', 'firmware': '01.00.1600', 'handshake_ok': True}


class FakeGoggles:
    driver, adb_mode = 'libusb-1.0', False

    def __init__(self, answers, enabled):
        self.answers, self.enabled = answers, enabled

    def detect(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def enable(self, log=print):
        self.enabled.append(1)
        return True


class FakeAdb:
    def __init__(self, online_after):
        self.calls, self.online_after = 0, online_after

    def online(self):
        self.calls += 1
        return self.calls > self.online_after


@pytest.fixture(autouse=True)
def _no_tinkerglass(monkeypatch):
    monkeypatch.setattr(launcher.tinkerglass_guard, 'present', lambda g, log=None: False)


def _setup(monkeypatch, answers):
    enabled, said, now = [], [], [0.0]
    monkeypatch.setattr(launcher, 'wait_for_goggles', lambda: FakeGoggles(answers, enabled))
    monkeypatch.setattr(launcher, 'say', said.append)
    return enabled, said, now, (lambda s: now.__setitem__(0, now[0] + s)), (lambda: now[0])


def test_silent_goggles_are_asked_again_until_they_answer(monkeypatch):
    enabled, said, now, sleep, clock = _setup(monkeypatch, [dict(SILENT), dict(SILENT), dict(OK)])
    launcher.reach_service_mode(FakeAdb(online_after=4), sleep=sleep, clock=clock)
    assert enabled == [1]
    assert sum('not answering yet' in s for s in said) == 1
    assert sum(s.startswith('Goggles found') for s in said) == 1
    assert any('Model: DJI Goggles 3, firmware: 01.00.1600' in s for s in said)
    assert said[-1] == 'adb sees the goggles.'


def test_goggles_that_never_answer_get_a_hint_then_a_plain_end(monkeypatch):
    answers = [dict(SILENT) for _ in range(200)]
    enabled, said, now, sleep, clock = _setup(monkeypatch, answers)
    with pytest.raises(SystemExit) as e:
        launcher.reach_service_mode(FakeAdb(online_after=10 ** 6), sleep=sleep, clock=clock)
    assert 'never answered' in str(e.value)
    assert enabled == []                                  # nothing but detect() was ever sent
    assert sum('only charging' in s for s in said) == 1
    assert launcher.SILENT_MAX_S <= now[0] <= launcher.SILENT_MAX_S + 4


def test_another_dji_device_is_refused_at_once(monkeypatch):
    refused = {'model': 'DJI Goggles Integra', 'refused': True, 'why': 'not supported', 'handshake_ok': False}
    enabled, said, now, sleep, clock = _setup(monkeypatch, [refused])
    with pytest.raises(SystemExit) as e:
        launcher.reach_service_mode(FakeAdb(online_after=10 ** 6), sleep=sleep, clock=clock)
    assert 'not a DJI Goggles 3' in str(e.value) and enabled == []


def test_goggles_already_in_service_mode_are_left_alone(monkeypatch):
    enabled, said, now, sleep, clock = _setup(monkeypatch, [])
    launcher.reach_service_mode(FakeAdb(online_after=0), sleep=sleep, clock=clock)
    assert enabled == [] and said[-1] == 'Already in service mode.'


def test_goggles_held_by_another_program_are_waited_for(monkeypatch):
    busy = launcher.goggles_usb.UsbBusy('claimed')
    said, enabled = [], []
    g = FakeGoggles([busy, busy, dict(OK)], enabled)
    monkeypatch.setattr(launcher, 'wait_for_goggles', lambda: g)
    monkeypatch.setattr(launcher, 'say', said.append)
    launcher.reach_service_mode(FakeAdb(online_after=4), sleep=lambda s: None, clock=lambda: 0.0)
    assert enabled == [1] and sum('Another program is using the goggles' in m for m in said) == 1


def test_goggles_that_stay_busy_end_plainly(monkeypatch):
    busy = launcher.goggles_usb.UsbBusy('claimed')
    g = FakeGoggles([busy] * (launcher.BUSY_MAX_ROUNDS + 2), [])
    monkeypatch.setattr(launcher, 'wait_for_goggles', lambda: g)
    monkeypatch.setattr(launcher, 'say', lambda m: None)
    with pytest.raises(SystemExit, match='keeps the goggles busy'):
        launcher.reach_service_mode(FakeAdb(online_after=10 ** 6), sleep=lambda s: None, clock=lambda: 0.0)


def test_tinkerglass_goggles_are_still_refused_before_anything(monkeypatch):
    enabled, said, now, sleep, clock = _setup(monkeypatch, [dict(OK)])
    monkeypatch.setattr(launcher.tinkerglass_guard, 'present', lambda g, log=None: True)
    with pytest.raises(SystemExit) as e:
        launcher.reach_service_mode(FakeAdb(online_after=0), sleep=sleep, clock=clock)
    assert str(e.value) == launcher.tinkerglass_guard.GUARD_TEXT and enabled == []
