"""t2-s stage 2: model_gate and vendor_gate never show adb's own error text as a model name.

With the goggles gone, `adb shell getprop ro.product.device` returns adb's message (stdout + stderr), which the
old gates printed as "these goggles report ro.product.device=adb.exe: no devices/emulators found". A product
name is one token; anything else is "the goggles did not answer". Adb stub only, no device is touched."""
import pytest

import deploy_goggles3 as dg

MOUNT = '/dev/block/mmcblk0p20 on /vendor type ext4 (ro,seclabel,relatime)\n'
DF = ('Filesystem 1K-blocks Used Available Use% Mounted on\n'
      '/dev/block/mmcblk0p20 262144 100000 162144 39% /vendor\n')

ADB_ERRORS = [
    'adb.exe: no devices/emulators found',
    'adb: no devices/emulators found\r\n',
    'error: device offline',
    'adb.exe: device offline',
    'error: device unauthorized.\nThis adb server\'s $ADB_VENDOR_KEYS is not set',
    'adb.exe: device unauthorized.',
    'adb.exe: more than one device/emulator',
    "error: device 'ABC123' not found",
    'adb timed out after 60 s',
]
NO_NAME = ['', '   \r\n', 'e3t_zv902\ne3t_zv902', 'e3t_zv902\nextra', 'e3t zv902', 'x' * 65]


class StubAdb:
    def __init__(self, product):
        self.product = product
        self.cmds = []

    def shell(self, cmd, check=False, timeout=60):
        self.cmds.append(cmd)
        if cmd == 'getprop ro.product.device':
            return self.product
        if cmd == 'mount':
            return MOUNT
        if cmd.startswith('df -k'):
            return DF
        raise AssertionError(f'unexpected command {cmd!r}')


@pytest.fixture(autouse=True)
def fresh_session(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False})


def gates(product):
    """(gate name, call) for both gates on a fresh stub."""
    return [('model_gate', lambda a: dg.model_gate(a)),
            ('vendor_gate', lambda a: dg.vendor_gate(a, 100, log=lambda *_: None))]


@pytest.mark.parametrize('which', [0, 1])
def test_goggles3_passes(which):
    adb = StubAdb('e3t_zv902\r\n')
    name, call = gates(None)[which]
    out = call(adb)
    if name == 'model_gate':
        assert out == 'e3t_zv902'
    else:
        assert out == 162144
    assert 'getprop ro.product.device' in adb.cmds


@pytest.mark.parametrize('which', [0, 1])
def test_other_model_refused_with_its_name(which):
    adb = StubAdb('e3t_zv900\n')
    _, call = gates(None)[which]
    with pytest.raises(dg.VendorRefused) as ei:
        call(adb)
    text = str(ei.value)
    assert 'ro.product.device=e3t_zv900' in text
    assert 'nothing was changed' in text
    assert 'did not answer' not in text
    assert adb.cmds[-1] == 'getprop ro.product.device'


@pytest.mark.parametrize('which', [0, 1])
@pytest.mark.parametrize('reply', ADB_ERRORS + NO_NAME)
def test_no_answer_refused_without_model_text(which, reply):
    adb = StubAdb(reply)
    _, call = gates(None)[which]
    with pytest.raises(dg.VendorRefused) as ei:
        call(adb)
    text = str(ei.value)
    assert 'did not answer' in text
    assert 'nothing was changed' in text
    assert 'ro.product.device=' not in text
    assert 'adb' not in text.replace('over ADB', '')
    assert '\n' not in text
    # nothing was sent after the read-only getprop
    assert adb.cmds[-1] == 'getprop ro.product.device'
    assert adb.cmds.count('getprop ro.product.device') == 1


# Review r1 finding 2: on the stop path after this session changed the goggles, a no-answer refusal never
# says "nothing was changed" and asks for an off-and-on.
@pytest.mark.parametrize('changed', ['receiver_started', 'selinux_wrote'])
@pytest.mark.parametrize('reply', ['adb.exe: device offline', ''])
def test_stop_after_change_no_answer_asks_power_cycle(changed, reply):
    dg.SESSION[changed] = True
    adb = StubAdb(reply)
    lines = []
    dg.stop_receiver(adb, log=lines.append, stays_on=False)
    text = ' '.join(lines)
    assert 'did not answer' in text
    assert 'nothing was changed' not in text
    assert 'switch the goggles off and on' in text
    assert adb.cmds == ['getprop ro.product.device']


def test_stop_without_change_no_answer_keeps_calm_text():
    adb = StubAdb('adb.exe: no devices/emulators found')
    lines = []
    dg.stop_receiver(adb, log=lines.append, stays_on=False)
    text = ' '.join(lines)
    assert 'did not answer' in text and 'nothing was changed' in text


def test_vendor_gate_free_line_unchanged():
    """Review r1 finding 1: the line outside the shared-helper call stays byte-identical to train-2."""
    import inspect
    lines = inspect.getsource(dg.vendor_gate).splitlines()
    assert "    free = _vendor_free_kb(adb.shell(f'df -k {VENDOR}'))" in lines
