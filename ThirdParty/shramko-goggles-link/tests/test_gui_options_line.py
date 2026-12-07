"""Lane gui-a2-fix FA2-3 (G8 A2, lead 26): a session started from the window with a device chosen in the Goggles
table wrote no options line into its run log (`--goggles` was only in the report preview). The run log now carries
`window session: <kind>; options: ...` with exactly the options main() got. Fake launcher module: no USB, no goggles."""
import time

from gui import stream
from test_gui_clean_stop import fake_launcher, make


def test_window_session_logs_its_options_with_the_chosen_goggles():
    record = []
    sl = fake_launcher(record)
    sl.log_only = lambda text: record.append(('log', text))
    core = stream.LauncherCore(guard='held-by-window', launcher=sl)
    _, session, program, _, bus = make(core, join_s=10)
    r = program.desktop.home.start({'preset': 'fps', 'goggles': 'Goggles3-ABC123'})
    assert r['ok'] is True
    deadline = time.monotonic() + 5
    while 'picture' not in bus.last and time.monotonic() < deadline:
        time.sleep(0.01)
    program.desktop.home.stop()
    lines = [t for k, t in (x for x in record if isinstance(x, tuple) and x[0] == 'log')
             if t.startswith('window session:')]
    assert lines == ['window session: picture; options: --preset fps --goggles Goggles3-ABC123']
    argv_at = next(i for i, x in enumerate(record) if isinstance(x, tuple) and x[0] == 'argv')
    assert record[argv_at] == ('argv', ['--preset', 'fps', '--goggles', 'Goggles3-ABC123'])


def test_options_text_quotes_and_empty():
    assert stream.options_text([]) == '(none)'
    assert stream.options_text(['--play360=C:\\My videos\\a.mp4']) == '"--play360=C:\\My videos\\a.mp4"'
