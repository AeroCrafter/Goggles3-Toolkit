"""Lane t4-c, follow-up after review round 2.

- r2-a-m1: --bridge-probe together with --restore-usb or --selfcheck is refused by check_argv (it was silently
  ignored); main() says why and starts nothing.
- r2-m1: the refusal text of --bridge-probe says what is true for a Goggles 3, an unknown device, another model.
- r2-n1: the probe error text does not claim only the reply failed when the write may have failed.
Fakes only: no USB, nothing run as a program.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'scripts', ROOT):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

FLAG, PROBE = '--experimental-bridge', '--bridge-probe'


@pytest.mark.parametrize('other', ['--restore-usb', '--selfcheck'])
def test_probe_next_to_another_command_is_refused(other):
    assert sl.check_argv([FLAG, PROBE, other]) == PROBE
    assert sl.check_argv([other, FLAG, PROBE]) == PROBE
    assert sl.check_argv([FLAG, other]) is None          # guard: the plain commands stay as they were
    assert sl.check_argv([FLAG, PROBE]) is None


@pytest.mark.parametrize('other', ['--restore-usb', '--selfcheck'])
def test_main_refuses_with_a_clear_text_and_runs_nothing(monkeypatch, other):
    monkeypatch.setattr(sys, 'argv', ['x', FLAG, PROBE, other])
    ran = []
    for name in ('restore_usb', 'selfcheck', 'bridge_path'):
        monkeypatch.setattr(sl, name, lambda *a, **k: ran.append(name), raising=False)
    with pytest.raises(SystemExit) as e:
        sl.main()
    assert '--bridge-probe cannot be combined' in str(e.value) and 'nothing was started' in str(e.value)
    assert ran == []


def test_refusal_text_per_case():
    base = dict(bus_name='e3t')
    g3 = sl.probe_not_bridge_text(dict(base, code='zv902', verdict='zv902'))
    assert 'is a DJI Goggles 3' in g3
    unk = sl.probe_not_bridge_text(dict(base, code=None, verdict='unknown'))
    assert 'could not be told apart' in unk and 'Goggles 3' not in unk.split('The device')[1]
    other = sl.probe_not_bridge_text(dict(base, code='zv300', verdict='not_zv902'))
    assert 'another model' in other and 'could not be told apart' not in other
    assert 'is a Goggles 3' not in other and 'a DJI Goggles 3' not in other
    for t in (g3, unk, other):
        assert 'Nothing was sent to it, no driver was set up and no program was closed.' in t


def test_probe_write_error_text_names_the_write():
    class Boom:
        def write(self, data):
            raise OSError('pipe')

        def read(self, *a, **k):
            return b''

        def close(self):
            pass

    with pytest.raises(bridge.BridgeError) as e:
        bridge.run_probe(lambda dll: Boom(), None, lambda *a: None)
    text = str(e.value)
    assert 'sending the identity request or reading its reply failed' in text
    assert 'Only the identity request was sent' in text
