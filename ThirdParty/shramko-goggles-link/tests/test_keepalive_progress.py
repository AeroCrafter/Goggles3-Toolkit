"""Defect D of live gate 5: the PC's keep-alive is the watchdog's dead-man signal, and it stops after
deadman.PROGRESS_S (45 s) without main-loop progress. The pause frames are made with no log line (each up to
2 x 20 s), so eyepiece_pc._run marks progress through args.on_progress before and after each."""
import types

import eyepiece_pc


def test_run_marks_progress_around_each_pause_frame(monkeypatch):
    events = []

    class Dummy:
        def __init__(self, *a, **k):
            self.thumb = None

        def start(self):
            return self

        def hold(self):
            return self

        def release(self):
            pass

        def close(self):
            pass

        def feed(self, *_a):
            pass

    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda _f: 'ffmpeg')
    monkeypatch.setattr(eyepiece_pc, 'working_pipelines', lambda *a, **k: [])
    monkeypatch.setattr(eyepiece_pc, 'HealthMonitor', Dummy)
    monkeypatch.setattr(eyepiece_pc, 'IdleWatch', Dummy)
    monkeypatch.setattr(eyepiece_pc, 'KeyframeThumbs', Dummy)
    monkeypatch.setattr(eyepiece_pc, 'KeepAwake', Dummy)
    monkeypatch.setattr(eyepiece_pc, 'make_pause_frame', lambda *a, **k: events.append('frame') or b'x')
    monkeypatch.setattr(eyepiece_pc, '_stream', lambda *a, **k: {'done': True})
    # the real autotune (t2-b) would probe this PC's GPUs and read the user's settings.json: keep it out
    monkeypatch.setattr(eyepiece_pc, 'load_plan', lambda *a, **k: None)
    args = types.SimpleNamespace(ffmpeg=None, source='test', display=None, encoder=None, capture=None, fps=100,
                                 health_probe=lambda: {}, idle_minutes=5,
                                 on_progress=lambda: events.append('progress'))
    eyepiece_pc._run(args, log=lambda s: None)
    assert events == ['progress', 'frame', 'progress', 'frame', 'progress']
