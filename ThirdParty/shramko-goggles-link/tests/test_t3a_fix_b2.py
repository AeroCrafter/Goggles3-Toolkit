"""Fix of review B r2 of lane t3-a-web360 (lead 20): a run without --web360 is 1.4.0; the console close sends the
goggles' stop request first and the display restore still completes.

Fake ffmpeg (subprocess.run), fake user32 / console, stand-in sessions only: no ffmpeg against the screen, no mode
change, no adb, no goggles. Not confirmed on goggles.
"""
import os
import subprocess
import sys
import threading
import time
import types
from types import SimpleNamespace

import pytest
from released_source import released_source

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
sys.path.insert(0, os.path.join(ROOT, 'orchestrator'))
import eyepiece_pc as ep_pc  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
MON = ep_pc.DdaOutput(0, name=D1)


class FakeFfmpeg:
    """subprocess.run stand-in: the worst case for N1 (a card where scale_d3d11 with the right option names
    opens), 1.4.0's option name `w=` refused as ffmpeg 9.1 does, every other command encodes its 6 frames.
    vdenc=False: an Intel iGPU without VDEnc, every `-low_power 1` command fails."""

    def __init__(self, screen=(3840, 2160), vdenc=True):
        self.screen, self.vdenc, self.cmds = screen, vdenc, []

    def __call__(self, cmd, **kw):
        line = ' '.join(str(c) for c in cmd)
        self.cmds.append(line)
        err = 'Opened dxgi output 0 with dimensions %dx%d\n' % self.screen
        if 'scale_d3d11=w=' in line:
            return SimpleNamespace(returncode=1, stdout=b'', stderr=(err + "Option 'w' not found\n").encode())
        if not self.vdenc and ' -low_power 1 ' in line:
            return SimpleNamespace(returncode=1, stdout=b'', stderr=(err + 'Error initializing an internal MFX '
                                                                     'session: unsupported (-3)\n').encode())
        return SimpleNamespace(returncode=0, stdout=b'', stderr=err.encode())


def _ladder(mod, encoder, display, fake, monkeypatch):
    monkeypatch.setattr(subprocess, 'run', fake)
    monkeypatch.setattr(mod, '_adapter_names', lambda: [])
    gpu_paths = set()
    got = next(mod.working_pipelines('ffmpeg', 'desktop', display, want_encoder=encoder, log=lambda s: None,
                                     failed={}, gpu_paths=gpu_paths))
    return got, gpu_paths


# ---- item 1 (N1): no scale_d3d11 chain outside --web360; inside it only the no-resize chain ----------------------

DDAGRAB_ONLY = pytest.mark.skipif(sys.platform != 'win32', reason='the ddagrab / scale_d3d11 ladder exists on Windows only')
CONSOLE_ONLY = pytest.mark.skipif(sys.platform != 'win32', reason='Windows console control handler (SetConsoleCtrlHandler)')


@DDAGRAB_ONLY
@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf'])
def test_outside_web360_no_scale_d3d11_command_is_ever_run(monkeypatch, encoder):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    fake = FakeFfmpeg()
    got, gpu_paths = _ladder(ep_pc, encoder, MON, fake, monkeypatch)
    assert got == ('ddagrab', encoder) and encoder not in gpu_paths
    assert not [c for c in fake.cmds if 'scale_d3d11' in c], 'a run without --web360 probed scale_d3d11'


@DDAGRAB_ONLY
@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf'])
def test_inside_web360_the_scale_chain_is_off_on_a_screen_that_is_not_1080p(monkeypatch, encoder):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (3840, 2160, 30))
    fake = FakeFfmpeg()
    got, gpu_paths = _ladder(ep_pc, encoder, MON, fake, monkeypatch)
    assert got == ('ddagrab', encoder) and encoder not in gpu_paths      # the copy path
    assert not [c for c in fake.cmds if 'scale_d3d11' in c]


@DDAGRAB_ONLY
def test_inside_web360_nvenc_on_a_1080p_screen_takes_the_no_resize_chain_only(monkeypatch):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, 60))
    fake = FakeFfmpeg(screen=(1920, 1080))
    got, gpu_paths = _ladder(ep_pc, 'h264_nvenc', MON, fake, monkeypatch)
    assert got == ('ddagrab', 'h264_nvenc') and 'h264_nvenc' in gpu_paths
    assert not [c for c in fake.cmds if 'scale_d3d11' in c]
    assert [c for c in fake.cmds if 'null[v]' in c], 'the no-resize probe did not run'


# ---- item 2: without --web360 the ladder, the commands, the restarts and the start-up are 1.4.0's -------------
# The 1.4.0 code is imported from git (`git show v1.4.0:eyepiece-pc/eyepiece_pc.py`) into a temporary module next
# to today's helper modules; nothing is pinned by hand. A clone without the tag skips (tests/released_source.py).

@pytest.fixture(scope='module')
def ep140():
    text = released_source('v1.4.0', 'eyepiece-pc/eyepiece_pc.py')
    mod = types.ModuleType('ep140_released')
    mod.__file__ = os.path.join(ROOT, 'eyepiece-pc', 'ep140_released.py')
    exec(compile(text, mod.__file__, 'exec'), mod.__dict__)
    return mod


PCS = {'NVIDIA': ['NVIDIA GeForce RTX 4090'], 'Intel': ['Intel(R) UHD Graphics 770'],
       'AMD': ['AMD Radeon RX 7800 XT']}


def _with_vdenc(args):
    """The one change #159 (low latency 1/3) makes to a 1.4.0 command: h264_qsv off the zero-copy path gets
    `-low_power 1` (VDEnc) right before -flush_packets; a command that has it already (the zero-copy path, as in
    1.4.0) or another encoder is left as it is."""
    args = list(args)
    if ('-c:v', 'h264_qsv') not in zip(args, args[1:]) or '-low_power' in args:
        return args
    assert args.count('-flush_packets') == 1, args
    i = args.index('-flush_packets')
    return args[:i] + ['-low_power', '1'] + args[i:]


def _with_vbv(args):
    """The one change lane u164-vbv makes to a 1.4.0 command: `-bufsize` is the default of `vbv_size` (250 ms of
    the `-b:v`, cut to the goggles' 1 MiB rule) instead of 2 pictures; everything else is left as it is."""
    args = list(args)
    if '-bufsize' in args and args[args.index('-c:v') + 1] not in ep_pc.VBV_LEGACY_ENCODERS:   # M2: AMF = 1.6.3
        mbit = int(args[args.index('-b:v') + 1]) / 1_000_000
        args[args.index('-bufsize') + 1] = str(ep_pc.vbv_size(mbit, 100)[0])
    return args


@pytest.mark.parametrize('vdenc', [True, False], ids=['vdenc', 'no-vdenc'])
@pytest.mark.parametrize('pc', sorted(PCS))
def test_without_web360_the_ladder_and_its_commands_are_those_of_1_4_0(monkeypatch, ep140, pc, vdenc):
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {}, raising=False)  # no probe answer left by an earlier test
    walks = {}
    for name, mod in (('1.4.0', ep140), ('now', ep_pc)):
        fake = FakeFfmpeg(screen=(2560, 1440), vdenc=vdenc)
        monkeypatch.setattr(subprocess, 'run', fake)
        monkeypatch.setattr(mod, '_adapter_names', lambda: PCS[pc])
        gpu_paths = set()
        got = list(mod.working_pipelines('ffmpeg', 'desktop', 0, log=lambda s: None, failed={}, gpu_paths=gpu_paths))
        session_cmds = [mod.encoder_command('ffmpeg', 'desktop', 100, 20, 0, 1, encoder=enc, capture=cap,
                                            gpu_path=cap == 'ddagrab' and enc in gpu_paths, stamp_epoch=1)
                        for cap, enc in got]
        walks[name] = got, gpu_paths, fake.cmds, session_cmds
    old, now = walks['1.4.0'], walks['now']
    # the walk ran (t3-ci: the 1.4.0 scale_d3d11 probe is a Windows ladder step; elsewhere the comparison below
    # still runs on that system's own ladder: x11grab / avfoundation)
    assert old[0] and old[3] and (pc == 'Intel' or sys.platform != 'win32'
                                  or any('scale_d3d11=w=' in c for c in old[2]))
    assert now[0] == old[0] and now[1] == old[1]                   # same pipelines, same GPU paths
    # same session commands, byte for byte, except the one intended change of #159: h264_qsv on a copy path gets
    # `-low_power 1` where the probe opened it (Linux x11grab; on Windows the Intel ladder takes the zero-copy
    # path, which had it in 1.4.0 already, so there nothing differs at all)
    # u164-vbv: and the buffer is the new default (`_with_vbv`)
    base = [_with_vbv(c) for c in old[3]]
    want = [_with_vdenc(c) for c in base] if vdenc else base
    assert sys.platform != 'win32' or want == base
    assert now[3] == want
    # the probes: 1.4.0 also ran the nvenc/amf scale_d3d11 probe, which always failed on the option name `w=`;
    # that one is not run any more; a copy-path h264_qsv probe is first tried with `-low_power 1` and, where that
    # fails, run as in 1.4.0 right after it; every other probe command is the same, in the same order
    probes = []
    for c in old[2]:
        if 'scale_d3d11=w=' in c:
            continue
        c = ' '.join(_with_vbv(c.split(' ')))
        lp = ' '.join(_with_vdenc(c.split(' ')))
        probes += [lp] if lp == c or vdenc else [lp, c]
    assert now[2] == probes


def _quick_fail_walk(mod, monkeypatch, encoder, web360):
    calls = []

    def session(args, ffmpeg, capture, enc, fps):
        calls.append(enc in args.gpu_paths)
        return {'reason': 'ended', 'sent': 2, 'shown': 0, 'err': 'Error while filtering', 'goggles_log': []}
    monkeypatch.setattr(mod, 'session', session)
    monkeypatch.setattr(mod.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=0, frames=0, gpu_paths={encoder}, play360=None, web360=web360)
    lines = []
    total = dict(sent=0, shown=0, sessions=0)
    better = mod._stream_one(args, 'ffmpeg', 'ddagrab', encoder, total, [], lines.append)
    return better, calls, args.gpu_paths, lines


def test_without_web360_three_quick_qsv_fails_go_to_the_next_encoder_as_in_1_4_0(monkeypatch, ep140):
    old = _quick_fail_walk(ep140, monkeypatch, 'h264_qsv', None)
    now = _quick_fail_walk(ep_pc, monkeypatch, 'h264_qsv', None)
    assert old[1] == [True, True, True]
    assert now[:3] == old[:3] and now[3] == old[3], 'a run without --web360 restarts differently from 1.4.0'


@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_qsv'])
def test_inside_web360_three_quick_gpu_fails_go_on_by_the_copy_path_then_the_next_encoder(monkeypatch, encoder):
    """Review B r2 N3: the in-session fallback (review B r1 R1) had no test."""
    better, calls, gpu_paths, lines = _quick_fail_walk(ep_pc, monkeypatch, encoder, 'deovr')
    assert calls == [True, True, True, False, False, False]          # 3 on the GPU chain, 3 by the copy path
    assert better is False and encoder not in gpu_paths
    assert sum('going on with the copy path' in s for s in lines) == 1, lines


def test_without_web360_no_ffmpeg_help_check_and_no_hand_over_line(monkeypatch):
    def no_run(cmd, **kw):
        raise AssertionError('ffmpeg -h full was run outside --web360')
    monkeypatch.setattr(subprocess, 'run', no_run)
    monkeypatch.setattr(ep_pc, '_SIZE_SUPPORT', {})
    for enc in ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264'):
        assert ep_pc.sized_cut_possible(SimpleNamespace(web360=None), 'ffmpeg', enc, 'annexb') == (False, '')
    # inside --web360 the check runs once and an unchecked build says so in one line
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kw: SimpleNamespace(
        returncode=0, stdout=b'-stats_enc_post_fmt', stderr=b'ffmpeg version 7.0-other'))
    sized, line = ep_pc.sized_cut_possible(SimpleNamespace(web360='deovr'), 'ffmpeg', 'h264_nvenc', 'annexb')
    assert not sized and line.startswith('Picture hand-over') and '7.0-other' in line


# ---- item 3 (N2): console close = stop request, then the display restore, then the exit --------------------------
# Budget: Windows ends a console program about 5 s after a close event. deadman's request takes at most
# EXIT_BUDGET_S - 0.3 = 2.7 s; the restore runs after it until EXIT_DEADLINE_S = 4.5 s from the event, then
# os._exit. Without a deadman (the sender alone) the handler restores itself within CONSOLE_RESTORE_BUDGET_S = 4 s.

from web360 import display as d  # noqa: E402

THIS_PC = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]
OWNER = (3840, 2160, 30)

REAL_EXIT = r'''
import os, sys
from types import SimpleNamespace
root, state, out = sys.argv[1:4]
sys.path[:0] = [os.path.join(root, 'eyepiece-pc'), os.path.join(root, 'orchestrator')]
import eyepiece_pc as ep_pc
import deadman
from web360 import display as d
f = open(out, 'a', buffering=1)


class User32:
    def __init__(self):
        self.cur = self.registry = (3840, 2160, 30)
        self.modes = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (self.modes[i] if 0 <= i < len(self.modes) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        o = ref._obj if ref is not None else None
        self.cur = self.registry if o is None else (o.dmPelsWidth, o.dmPelsHeight, o.dmDisplayFrequency)
        f.write('mode %dx%d@%d\n' % self.cur)
        return 0


class Console:
    handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


ep_pc.DISPLAY_STATE_PATH = state
ep_pc.DISPLAY_USER32 = User32()
k = Console()
dm = deadman.Deadman(send=lambda t: f.write('stop request\n'), active=lambda: True, log=lambda s: None)
deadman._CURRENT[:] = [dm]                         # what install() does once its console handler is in place
k.handlers.append(dm.on_ctrl)                      # the launcher's handler, installed first; real os._exit
a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1'),
                    display_kernel32=k)
assert ep_pc.web360_display_switch(a, lambda line: None)
for h in reversed(k.handlers):                     # Windows: the last registered handler first
    if h(d.CTRL_CLOSE_EVENT):
        break
f.write('handlers returned: deadman did not exit\n')
'''


def test_console_close_with_the_real_deadman_exit_the_mode_is_back_after_the_stop_request(tmp_path):
    """A child process with deadman's real os._exit: daemon threads die with it, as on a title-bar close."""
    script, out, state = tmp_path / 'close.py', tmp_path / 'out.txt', tmp_path / 'web360-display.json'
    script.write_text(REAL_EXIT, encoding='utf-8')
    r = subprocess.run([sys.executable, '-X', 'utf8', str(script), ROOT, str(state), str(out)],
                       capture_output=True, timeout=60)
    lines = out.read_text(encoding='utf-8').splitlines()
    assert r.returncode == 130, (r.returncode, r.stderr[-400:])
    assert lines[0] == 'mode 1920x1080@60' and lines[1] == 'stop request', lines     # the request goes first
    assert lines[-1] == 'mode 3840x2160@30', 'the process ended with the monitor at %s' % lines[-1]
    assert not state.exists()


class BlockingUser32:
    def __init__(self, cur, modes):
        self.cur, self.registry, self.modes = cur, cur, list(modes)
        self.block = None

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (self.modes[i] if 0 <= i < len(self.modes) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:
            if self.block is not None:
                self.block.wait(10)            # a monitor resync that takes longer than the budget
            self.cur = self.registry
            return 0
        o = ref._obj
        self.cur = (o.dmPelsWidth, o.dmPelsHeight, o.dmDisplayFrequency)
        return 0


class Console:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1

    def fire(self, event):
        for h in reversed(self.handlers):
            if h(event):
                return


class Exited(Exception):
    pass


@pytest.fixture
def display_state(tmp_path, monkeypatch):
    path = tmp_path / 'web360-display.json'
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', str(path))
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    return path


def test_a_restore_longer_than_the_budget_is_finished_by_the_next_start(monkeypatch, display_state):
    import deadman
    u = BlockingUser32(OWNER, THIS_PC)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    k, said = Console(), []

    def exit_(code):
        raise Exited()
    dm = deadman.Deadman(send=lambda t: None, active=lambda: True, log=said.append, exit=exit_)
    deadman._CURRENT[:] = [dm]              # what install() does once its console handler is in place (B r3 M2)
    dm.deadline_s = 0.3                     # the stuck restore outlives deadman's deadline
    k.handlers.append(dm.on_ctrl)
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=MON, display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    u.block = threading.Event()
    t0 = time.monotonic()
    with pytest.raises(Exited):
        k.fire(d.CTRL_CLOSE_EVENT)
    try:
        assert time.monotonic() - t0 < 2.0                       # the exit is not held by the stuck restore
        assert u.cur[:2] == (1920, 1080) and display_state.exists()
        assert any('did not finish in time' in s for s in said), said
        # the next start of the program (any start, --web360 or not): the state file brings the mode back
        u2 = BlockingUser32((1920, 1080, 60), THIS_PC)
        u2.registry = OWNER
        monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u2)
        lines = []
        ep_pc.display_startup(lines.append)
        assert u2.cur == OWNER and not display_state.exists()
        assert lines and 'did not end normally' in lines[0], lines
    finally:
        u.block.set()


@CONSOLE_ONLY
def test_without_a_deadman_the_close_handler_restores_before_it_returns(monkeypatch, display_state):
    u = BlockingUser32(OWNER, THIS_PC)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    k = Console()
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=MON, display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    assert k.handlers[0](d.CTRL_CLOSE_EVENT) == 0          # then Windows ends the process
    assert u.cur == OWNER and not display_state.exists()
