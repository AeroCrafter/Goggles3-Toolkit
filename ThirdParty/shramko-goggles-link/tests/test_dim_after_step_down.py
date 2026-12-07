"""u161 (D1 of the #159 live check, Goggles 3, `--idle-minutes 0.1`): an autotune step-down, then the idle dim.

Live, the stats line then showed late-dropped climbing ~30 a second, 0.0 Mbit/s and no restart line for
minutes, and the goggles showed no new picture. That was the idle dim holding the picture back on a screen
that did not change (`paused idle` on the same stats lines in the run log): every paused tick waits for a
keyframe, and the pictures it held back were counted as late drops.

The session here is the product's (`run` -> `session`) with the real `IdleWatch` fed by the keyframes of a
fake encoder whose "screen" the test changes, a fake plan that steps 100 -> 50 fps, and a fake receiver.
"""
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import eyepiece_pc as e
from health import IdleWatch
from test_step_down import FakePlan, Receiver, fake_autotune, stream_fps

FAKE = str(Path(__file__).resolve().parent / 'fake_ffmpeg_screen.py')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_ffmpeg_screen import picture  # noqa: E402

DIM = b'\x00\x00\x00\x01\x65IDLEFRAME'
LATE = re.compile(r'late-dropped (\d+)')
GOP = 10                       # a keyframe every 10 pictures: the dim sees the screen often


def run_dim_after_step(monkeypatch, tmp_path, change_at, end_at):
    screen = tmp_path / 'screen'
    screen.write_bytes(b'd')
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(FakePlan(100, 30, after_s=0.5)))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_nvenc')]))
    monkeypatch.setattr(e, 'encoder_command',
                        lambda *a, **k: [sys.executable, FAKE, str(a[2]), str(GOP), str(screen)])
    rx = Receiver()
    lines, log = [], []
    watch = IdleWatch(2.5 / 60, log=log.append)            # dims after 2.5 s of the same picture
    args = SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=0, fps=0,
                           encoder=None, capture=None, ffmpeg=None, framing='annexb',
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: None,
                           idle_minutes=0, idle_watch=watch, idle_frame=DIM,
                           on_keyframe=lambda au: watch.thumb(au[-1:]))
    t0 = time.monotonic()
    args.latprobe_deadline = t0 + end_at
    changed = {}

    def change():
        time.sleep(change_at)
        changed['t'] = time.monotonic()
        screen.write_bytes(b'x')                             # the screen changes (cell 100 -> 120)
    threading.Thread(target=change, daemon=True).start()
    e.run(args, log=log.append)
    time.sleep(0.3)
    rx.stop.set()
    return lines, log, bytes(rx.conns[0]) if rx.conns else b'', changed


def test_dim_after_a_step_down_holds_no_late_drops_and_resumes_on_a_change(monkeypatch, tmp_path):
    lines, log, data, changed = run_dim_after_step(monkeypatch, tmp_path, change_at=8.0, end_at=10.0)
    steps = [ln for ln in lines if 'autotune step-down' in ln]
    assert len(steps) == 1 and '100 fps 30 Mbit/s -> 50 fps 20 Mbit/s' in steps[0], steps
    assert stream_fps(data) == [100, 50]                     # one connection, EP_STREAM again
    assert any('dimming it' in s for s in log), log
    assert DIM in data                                       # the goggles got the dim frame
    assert not any('restarting the pipeline' in ln for ln in lines), lines
    # the sender is not frozen: the dim ends at the first keyframe that shows the change, the new picture goes out
    assert any('resuming it' in s for s in log), log
    assert picture(True, b'x') in data, 'no keyframe of the changed screen reached the goggles'
    # the live symptom: while the dim holds the picture, `late-dropped` must not climb (it did by ~fps a second)
    paused = [int(LATE.search(ln).group(1)) for ln in lines if 'paused idle' in ln and LATE.search(ln)]
    assert len(paused) >= 2, lines
    assert paused[-1] == paused[0], ('late-dropped climbed while paused', paused)


def test_pictures_held_by_a_pause_are_not_late():
    q = e.FreshQueue(50, 1, clock=lambda: 0.0)
    q.wait_for_key(0.0, held=True)                           # a paused tick
    for i in range(5):
        q.put(('p', i), False, 0.0)
    assert q.pick(0.0) is None
    assert (q.dropped, q.held) == (0, 5)
    q.put(('k', 0), True, 0.0)
    assert q.pick(0.0) == (('k', 0), True)                   # the keyframe after the pause goes out
    # after it, a picture that really is late counts as late again, and so do the ones up to the next keyframe
    q.put(('p', 9), False, -1.0)
    q.put(('p', 10), False, 0.0)
    assert q.pick(0.0) is None
    assert (q.dropped, q.held) == (2, 5)
