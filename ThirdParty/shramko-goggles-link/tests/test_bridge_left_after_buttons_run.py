"""Adversary b2 r1, finding 1: the line after a receiver that outlives kill -9 picks "buttons held" from this
process's memory (SESSION['buttons']), not from the goggles. A receiver started with -b by an earlier
--goggles-buttons run is reported as BRIDGE_LEFT (no word about the buttons) by --uninstall (a fresh process)
and by a later plain run. Fake adb only."""
import pytest

import deploy_goggles3 as dg
from fake_adb import FakeAdb


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def _goggles_with_a_stuck_b_receiver():
    """pidof keeps answering pid 300; its command line and its log say it runs with -b and holds the buttons."""
    return FakeAdb(handlers=[
        (r'pidof eyepiece_bridge', lambda m: 'pid=300\n'),
        (r'cmdline', lambda m: '/vendor/natartos/apps/eyepiece/eyepiece_bridge -b -l /data/local/tmp/eyepiece.log\n'),
        (r'eyepiece\.log', lambda m: 'back: buttons grabbed (gpio_keys)\nback: buttons grabbed (omc_keys)\n'),
    ])


@pytest.mark.parametrize('who', ['--uninstall (fresh process)', 'plain run after a --goggles-buttons run'])
def test_a_stuck_receiver_with_b_is_reported_as_holding_the_buttons(who):
    adb = _goggles_with_a_stuck_b_receiver()
    said = []
    assert dg.report_bridge_left(adb, log=lambda s: None, warn=said.append) is True
    assert len(said) == 1
    assert 'buttons' in said[0], (who, said[0])
