"""Lane p131-b2: the button grab of lane b ships off by default, behind --goggles-buttons.

Without the key the bridge starts as in 1.3.0 (no -b, no grab), no start text says the buttons are held and Back
on the goggles never ends the program; with the key lane b's behaviour stays and one calm notice is printed.
Fake adb and fake device steps only: nothing here reaches USB, adb or goggles.
"""
import types

import pytest

import deploy_goggles3 as dg
import notices
import shramko_goggles_link as sl
from test_deadman import deploy_armed
from test_launcher_131 import _Lost, _plain_start, _StreamError, rig  # noqa: F401 - rig is a fixture

HOLD_WORDS = ('press back', 'buttons go to', 'buttons are held', 'belong to the receiver', '--goggles-buttons',
              'buttons')


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def _bridge_start(adb):
    starts = [c for c in adb.calls if 'exec ' + dg.BRIDGE_REMOTE in c]
    assert len(starts) == 1
    return starts[0]


# -- deploy: -b only on request --------------------------------------------------------------------------------

def test_deploy_by_default_starts_the_bridge_without_b(monkeypatch):
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None)
    start = _bridge_start(adb)
    assert f'exec {dg.BRIDGE_REMOTE} -l /data/local/tmp/eyepiece.log' in start
    assert ' -b' not in start
    assert dg.SESSION['buttons'] is False


def test_deploy_with_buttons_starts_the_bridge_with_b(monkeypatch):
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None, buttons=True)
    assert f'exec {dg.BRIDGE_REMOTE} -b -l /data/local/tmp/eyepiece.log' in _bridge_start(adb)
    assert dg.SESSION['buttons'] is True


# -- the line after a bridge that outlives kill -9 names the buttons only with -b ------------------------------

@pytest.mark.parametrize('buttons, text', [(False, 'BRIDGE_LEFT'), (True, 'BUTTONS_HELD')])
def test_bridge_left_line_names_buttons_only_with_b(buttons, text):
    from fake_adb import FakeAdb
    adb = FakeAdb(handlers=[(r'^echo pid=\$\(pidof eyepiece_bridge\)$', lambda m: 'pid=300\n')])
    dg.SESSION['buttons'] = buttons
    said = []
    assert dg.report_bridge_left(adb, log=lambda s: None, warn=said.append) is True
    assert said == [getattr(dg, text)]
    assert 'off and on' in said[0]
    assert 'may stay held' in said[0]
    assert ('--goggles-buttons' in said[0]) is not buttons   # without -b here: only "if an earlier run had the key"


# -- launcher: the key, the round loop, the texts ---------------------------------------------------------------

def test_key_is_known_and_in_the_usage():
    assert sl.check_argv(['--goggles-buttons']) is None
    assert sl.BUTTONS_FLAG == '--goggles-buttons'
    assert '--goggles-buttons' in sl.usage() and 'experimental' in sl.usage()


def _rounds(monkeypatch, argv, back=True):
    """stream_rounds with a fake deploy that records its keywords and a sender that loses the goggles once."""
    calls, out = [], []
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    left = [1]

    def run(args, log=None):
        calls.append('run')
        if left[0]:
            left[0] -= 1
            raise _Lost('no frames')

    deploy = types.SimpleNamespace(
        deploy=lambda adb, log=None, warn=None, **k: calls.append(('deploy', k)),
        ended_on_goggles=lambda adb: calls.append('ended_on_goggles') or back,
        SelinuxWriteMismatch=type('SelinuxWriteMismatch', (Exception,), {}))
    sl.stream_rounds(argv, 'adb-simulated', object(), deploy,
                     types.SimpleNamespace(run=run, GogglesLost=_Lost, StreamError=_StreamError))
    return calls, out


def test_without_the_key_back_never_ends_the_program_and_deploy_gets_the_1_3_0_call(monkeypatch):
    calls, out = _rounds(monkeypatch, [], back=True)      # even a check that would say "Back" is never asked
    assert calls == ['reach_service_mode', ('deploy', {}), 'run', 'reach_service_mode', ('deploy', {}), 'run']
    assert notices.BACK_STOPPED.rstrip() not in out
    assert any('connection to the goggles ended' in t for t in out)


def test_with_the_key_deploy_gets_buttons_and_back_ends_the_program(monkeypatch):
    calls, out = _rounds(monkeypatch, ['--goggles-buttons'], back=True)
    assert calls == ['reach_service_mode', ('deploy', {'buttons': True}), 'run', 'ended_on_goggles']
    assert notices.BACK_STOPPED.rstrip() in out


AGAIN = 'The receiver on the goggles holds the goggles buttons again (--goggles-buttons).'


@pytest.mark.parametrize('argv, times', [(['--goggles-buttons'], 1), ([], 0)])
def test_every_new_bridge_with_the_key_says_the_buttons_are_held_again(monkeypatch, argv, times):
    calls, out = _rounds(monkeypatch, argv, back=False)   # the goggles go and come back: a second round
    assert calls.count('run') == 2
    assert out.count(AGAIN) == times


def _picture(args, log=None):
    args.on_picture('desktop', 'libx264', 30, {'shown': 12})


def test_plain_start_says_nothing_about_held_buttons_or_back(rig):  # noqa: F811
    _plain_start(rig, _picture)
    text = '\n'.join(rig.out).lower()
    assert sl.READY_STOP in rig.out
    assert sl.READY_STOP_BUTTONS not in rig.out
    assert notices.BUTTONS_EXPERIMENTAL.splitlines()[0] not in '\n'.join(rig.out)
    found = [w for w in HOLD_WORDS if w in text]
    assert found == [], found


def test_start_with_the_key_prints_the_experimental_notice_once(rig):  # noqa: F811
    _plain_start(rig, _picture, '--goggles-buttons')
    want = notices.BUTTONS_EXPERIMENTAL.replace('{issues}', sl.ISSUES).rstrip()
    assert rig.out.count(want) == 1
    assert rig.out.index(want) < rig.out.index('Service mode is on. Installing the receiver in the goggles...')
    assert sl.READY_STOP_BUTTONS in rig.out and sl.READY_STOP not in rig.out


def test_experimental_notice_is_calm_and_says_what_to_do():
    text = notices.BUTTONS_EXPERIMENTAL
    flat = ' '.join(text.split())
    assert '{issues}' in text and 'experimental' in flat
    assert 'by finger' in flat and 'power button' in flat and 'not been tried on real goggles' in flat
    assert 'close this program on the PC: that frees them at once' in flat
    assert 'unplugged USB cable frees them in about a minute' in flat and 'takes them again' in flat
    low = flat.lower()
    assert not any(w in low for w in ('danger', 'brick', 'warning'))
    assert not any(w.isupper() and len(w) > 2 for w in flat.replace('USB', '').replace('PC', '').split())


# -- the Back text names the return time (G8 H3/H4: 13 s and 15 s) ---------------------------------------------

BACK_15 = ('You pressed Back on the goggles: the picture has stopped and the goggles go back to their own menu; '
           'their own screen comes back in about 15 seconds. To show the screen again, start Shramko Goggles '
           'Link again.')


def test_back_stopped_text_is_pinned_with_the_15_seconds():
    assert ' '.join(notices.BACK_STOPPED.split()) == BACK_15
    assert sl.BACK_STOPPED_TEXT == BACK_15
