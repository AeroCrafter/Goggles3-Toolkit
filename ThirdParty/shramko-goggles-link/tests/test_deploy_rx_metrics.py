"""t2-s stage 2c: SHRAMKO_RX_METRICS=1 adds the receiver's -M flag (display timing log lines), nothing else.

Unset, empty, "0" or any other value: the receiver start command is byte-identical to the one before the switch.
Fake adb and fake device steps only: nothing here reaches USB, adb or goggles.
"""
import pytest

import deploy_goggles3 as dg
from test_deadman import deploy_armed

LOG = '/data/local/tmp/eyepiece.log'


def current(buttons=False):
    """The receiver start command as deploy() sent it before stage 2c."""
    return ('rm -f /data/local/tmp/eyepiece.lock /data/local/tmp/eyepiece.log; '
            'setsid sh -c "exec %s%s -l %s" </dev/null >/dev/null 2>&1 &'
            % (dg.BRIDGE_REMOTE, ' -b' if buttons else '', LOG))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)


def start_command(monkeypatch, value, buttons=False):
    if value is not None:
        monkeypatch.setenv('SHRAMKO_RX_METRICS', value)
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None, buttons=buttons)
    starts = [c for c in adb.calls if 'exec ' + dg.BRIDGE_REMOTE in c]
    assert len(starts) == 1
    return starts[0], adb.calls


@pytest.mark.parametrize('buttons', [False, True])
@pytest.mark.parametrize('value', [None, '', '0', ' 1', '1 ', 'true', 'yes', '01', '2'])
def test_without_exactly_1_the_start_command_is_unchanged(monkeypatch, value, buttons):
    cmd, _ = start_command(monkeypatch, value, buttons)
    assert cmd == current(buttons)
    assert '-M' not in cmd


@pytest.mark.parametrize('buttons', [False, True])
def test_with_1_the_start_command_gets_only_M(monkeypatch, buttons):
    cmd, _ = start_command(monkeypatch, '1', buttons)
    assert cmd != current(buttons)
    assert cmd.count(' -M') == 1
    assert cmd.replace(' -M', '', 1) == current(buttons)
    assert f'exec {dg.BRIDGE_REMOTE}{" -b" if buttons else ""} -M -l {LOG}' in cmd


def test_the_switch_changes_no_other_command(monkeypatch):
    _, plain = start_command(monkeypatch, None)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    _, metered = start_command(monkeypatch, '1')
    assert len(plain) == len(metered)
    diff = [(a, b) for a, b in zip(plain, metered) if a != b]
    assert len(diff) == 1 and diff[0][1].replace(' -M', '', 1) == diff[0][0]
