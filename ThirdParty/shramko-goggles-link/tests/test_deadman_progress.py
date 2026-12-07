"""Lane t3-b stage 2 (#76): a sender stats line keeps the goggles' watchdog keep-alive going only when the
goggles' `shown` counter grew (deadman.stats_progress). Lines without the counter keep today's behaviour
(every line is progress). No device, no launcher."""
import pytest

import deadman

# A real stats line of the live run 2026-12-03 23:47 (live76/sim1, run-20261203-234735.log line 74), with the
# counter and the paused field as parameters.
REAL = ('send  39.3 fps avg |  18.0 Mbit/s | keys 22 | late-dropped 0 | shown {n} dropped 0 decode 3479us | '
        'send->push p95 10 ms (+ up to ~30 ms panel, not measured) | send 39.5 fps | lat p50 3.6 p95 5.6 ms | '
        'shown 40.0 fps | paused {p} | health unknown')
FIRST = ('send  36.5 fps avg |   4.2 Mbit/s | keys 2 | late-dropped 0 | shown 109 dropped 0 decode 4518us | '
         'measuring clock (3/20) | send 36.5 fps | lat p50 3.4 p95 313.2 ms | shown 36.3 fps | paused False | '
         'health unknown')
PLAYER = '360: alps.mp4 0:42/3:10{h} | yaw 12 pitch -3 | fov 100 | pose 60 Hz age 8 ms | render p95 3.1 ms | ' \
         'video 30 fps | '


def line(n, paused='False'):
    return REAL.format(n=n, p=paused)


@pytest.fixture(autouse=True)
def fresh():
    deadman.reset_stats_progress()
    yield
    deadman.reset_stats_progress()


def test_growing_shown_is_progress():
    assert deadman.stats_progress(FIRST) is True                 # first line of a run: 109 frames shown
    for n in (1178, 2145, 3307):                                 # the counters of that run, 3 s apart
        assert deadman.stats_progress(line(n)) is True


def test_flat_shown_is_not_progress():
    """#76: the PC keeps printing stats while the goggles show nothing new: the keep-alive must lapse."""
    assert deadman.stats_progress(line(2145)) is True
    for _ in range(20):                                          # 60 s of flat lines, longer than PROGRESS_S
        assert deadman.stats_progress(line(2145)) is False
    assert deadman.stats_progress(line(2146)) is True            # one new frame: progress again


def test_first_stats_line_with_nothing_shown_is_not_progress():
    assert deadman.stats_progress(line(0)) is False
    assert deadman.stats_progress(line(0)) is False
    assert deadman.stats_progress(line(3)) is True


def test_reconnect_counts_only_growth_from_the_new_base():
    """A new session (restart, picture stopped, reconnect) counts from 0 again."""
    assert deadman.stats_progress(line(11715)) is True
    assert deadman.stats_progress(line(0)) is False              # restart alone is not progress
    assert deadman.stats_progress(line(0)) is False
    assert deadman.stats_progress(line(40)) is True              # the new session showed frames
    assert deadman.stats_progress(line(40)) is False             # and then stopped again: flat
    assert deadman.stats_progress(line(12)) is True              # yet another session, already 12 shown


def test_counter_going_backwards_then_flat_lapses():
    assert deadman.stats_progress(line(3307)) is True
    assert deadman.stats_progress(line(3000)) is True            # below the last: taken as a new session from 0
    for _ in range(20):
        assert deadman.stats_progress(line(3000)) is False       # but it does not grow: no progress


@pytest.mark.parametrize('paused', ['True', 'health', 'idle'])
def test_paused_stream_keeps_todays_behaviour(paused):
    """Health and idle pauses send the pause picture; `shown` need not grow there (idle lasts minutes)."""
    assert deadman.stats_progress(line(500)) is True
    for _ in range(30):
        assert deadman.stats_progress(line(500, paused)) is True
    assert deadman.stats_progress(line(500)) is False            # after the pause: flat again is not progress
    assert deadman.stats_progress(line(501)) is True


@pytest.mark.parametrize('held', [' paused', ' end', ' paused end'])
def test_360_player_pause_and_end_keep_todays_behaviour(held):
    assert deadman.stats_progress(PLAYER.format(h='') + line(800)) is True
    assert deadman.stats_progress(PLAYER.format(h='') + line(800)) is False
    for _ in range(30):
        assert deadman.stats_progress(PLAYER.format(h=held) + line(800)) is True


def test_360_file_named_like_paused_does_not_hold():
    name_line = '360: paused trip.mp4 0:42/3:10 | yaw 12 pitch -3 | fov 100 | ' + line(800)
    assert deadman.stats_progress(name_line) is True
    assert deadman.stats_progress(name_line) is False


# Every on_stats line of eyepiece_pc.session without the counter, the launcher's own lines and the goggles'
# log lines of the real run logs (live76 short, sim1-3): today's behaviour, progress, and the base is untouched.
NO_COUNTER = [
    'pile-up guard: the encoder delivered over 90 fps for 3 s, restarting the pipeline',
    'capture lost; bitrate 18 -> 12 Mbit/s, restarting the pipeline',
    'late frames: 60 fps 18 Mbit/s -> 40 fps 12 Mbit/s, restarting the encoder in the same session',
    'ddagrab + h264_nvenc works again (probe ok), restarting the pipeline with it',
    'encoder stalled: no picture from ffmpeg for 5 s while not paused, restarting the pipeline',
    'no keyframe after dropping late frames, restarting the pipeline',
    '[1/6] SELinux permissive...',
    '[3/6] push loader + mods + bridge + inject (verified)...',
    'Streaming with NVIDIA (ddagrab), 40 frames per second.',
    'start notice shown: version 1.4.0, text sha256 0d5e4d2cc1aef',
    '[goggles] rx 39.3 fps, 18.0 Mbit/s, dropped 0, pose samples 1180',
    '[goggles] dispout: pushed 1178, returned 1178, reclaimed (display drops) 0, errors 0',
    'picture confirmed: ddagrab + h264_nvenc at 40 fps',
    'send 39.5 fps | shown 40.0 fps | paused False',             # only the tail's fps, not the counter
    '',
]


@pytest.mark.parametrize('text', NO_COUNTER)
def test_lines_without_the_counter_keep_todays_behaviour(text):
    assert deadman.stats_progress(line(700)) is True
    assert deadman.stats_progress(text) is True
    assert deadman.stats_progress(line(700)) is False            # the counter's base did not move


def test_retry_only_shown_growth_is_progress():
    """t3-b r2: between `picture stopped:` and `picture back:` (the sender's RETRY) only real growth feeds the
    keep-alive. Before r2 the `picture stopped:` line was in NO_COUNTER (True); r2 moved it here."""
    import eyepiece_pc
    assert deadman.PICTURE_STOPPED_LINE == eyepiece_pc.PICTURE_STOPPED + ':'
    assert deadman.PICTURE_BACK_LINE == eyepiece_pc.PICTURE_BACK + ':'
    assert deadman.stats_progress(line(700)) is True
    assert deadman.stats_progress('picture stopped: the goggles showed no new frame for 5 s while the PC kept '
                                  'sending') is False
    assert deadman.in_picture_retry() is True
    for text in NO_COUNTER + [line(0), line(0, 'health'), '360: clip.mp4 12.0 s paused | ' + line(0), None, 42]:
        assert deadman.stats_progress(text) is False, text
    assert deadman.stats_progress(line(3)) is True               # the retry session shows frames
    assert deadman.stats_progress(line(3)) is False
    assert deadman.stats_progress('picture back: the goggles show the picture again') is True
    assert deadman.in_picture_retry() is False
    assert deadman.stats_progress('encoder stalled: no picture from ffmpeg for 5 s') is True     # today's rule again
    deadman.stats_progress('picture stopped: x')
    deadman.reset_stats_progress()
    assert deadman.in_picture_retry() is False and deadman.stats_progress('') is True


@pytest.mark.parametrize('bad', [None, 42, b'shown 5 dropped 0', object(), ['shown 1 dropped 0'],
                                 'shown 99999999999999999999999 dropped 0 | paused False'])
def test_malformed_never_raises_and_answers_progress(bad):
    assert deadman.stats_progress(bad) is True


def test_helper_alone_does_not_touch_the_keepalive(monkeypatch):
    """stats_progress only answers; the launcher marks progress (request R-b1)."""
    ka = deadman.KeepAlive(lambda: None, lambda: True)
    monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    deadman.stats_progress(line(5))
    assert ka.last is None


def test_run_stream_marks_progress_only_when_shown_grew(monkeypatch):
    """Mac, Linux and CLI entry points (deadman.run_stream): same rule as the launcher after R-b1."""
    import types
    marks, lines = [], []
    monkeypatch.setattr(deadman, 'progress', lambda: marks.append(1))
    deadman.stats_progress(line(9999))                           # a previous run's base is forgotten

    def run(args):
        args.on_stats(line(100))
        args.on_stats(line(100))
        args.on_stats(line(100))
        args.on_stats('encoder stalled: no picture from ffmpeg for 5 s while not paused, restarting the pipeline')
        args.on_progress()
        return {'sent': 3, 'shown': 2}

    fake = types.SimpleNamespace(utf8_line_output=lambda: None,
                                 parse_args=lambda argv: types.SimpleNamespace(on_stats=lines.append), run=run)
    deadman.run_stream(fake, [])
    assert len(lines) == 4                                       # every line still reaches the log
    assert len(marks) == 3                                       # first stats line, the restart line, on_progress


def test_flat_stream_lets_the_keepalive_lapse(monkeypatch):
    """End to end inside deadman: progress() only when stats_progress says so; 16 flat lines (48 s) later the
    keep-alive stops touching, so the watchdog's ALIVE_LOST rule can give the goggles back."""
    touches = []
    ka = deadman.KeepAlive(lambda: touches.append(1), lambda: True, every_s=0, progress_s=deadman.PROGRESS_S)
    monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    clock = [1000.0]
    monkeypatch.setattr(deadman.time, 'monotonic', lambda: clock[0])

    def on_stats(text):
        if deadman.stats_progress(text):
            deadman.progress()

    on_stats(line(2145))
    assert ka.tick() is True
    for _ in range(16):
        clock[0] += 3.0
        on_stats(line(2145))
    assert ka.tick() is False and touches == [1]
    on_stats(line(2200))                                         # frames shown again: keep-alive resumes
    assert ka.tick() is True and touches == [1, 1]
