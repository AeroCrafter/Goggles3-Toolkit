"""Train GUI lane A, live numbers and Start options: synthetic stats in -> exact event payloads; Home's Start builds
the options the console gets for the same choice."""
import pytest

from gui import home, stream


def test_stats_payload_has_exactly_the_console_keys():
    stats = {'shown': 18420, 'dropped': 3, 'decode_us': 640, 'lat_p50_ms': 21.234, 'lat_p95_ms': 28.0,
             'send_fps': 99.951, 'paused': False, 'health': {'temp_c': 44.0, 'battery_pct': 83},
             'window': object(), 'latency': object(), 'bytes': 5}
    assert stream.stats_payload(stats, 'send 100.0 fps avg') == {
        'shown': 18420, 'dropped': 3, 'decode_us': 640, 'lat_p50_ms': 21.23, 'lat_p95_ms': 28.0,
        'send_fps': 99.95, 'paused': False, 'health': {'temp_c': 44.0, 'battery_pct': 83},
        'line': 'send 100.0 fps avg'}


def test_picture_payload():
    assert stream.picture_payload('ddagrab', 'h264_nvenc', 100.0, {'shown': 12}) == {
        'capture': 'ddagrab', 'encoder': 'h264_nvenc', 'fps': 100, 'shown': 12}


def test_start_builds_the_console_options():
    assert home.start_options({'preset': 'fps', 'monitor': '2', 'goggles': 'USB\\VID_2CA3&PID_001F\\X'}) == [
        '--preset', 'fps', '--monitor', '2', '--goggles', 'USB\\VID_2CA3&PID_001F\\X']
    assert home.start_options({'preset': None}) == []
    # the program's own options stay; Home's choice replaces the same option
    assert home.start_options({'preset': 'latency'}, ['--preset=fps', '--monitor', '1']) == [
        '--monitor', '1', '--preset', 'latency']


@pytest.mark.parametrize('opts', [{'preset': 'turbo'}, {'monitor': '--web360'}, {'nope': 1}, ['--preset']])
def test_start_refuses_what_the_console_would_not_get(opts):
    with pytest.raises(ValueError):
        home.start_options(opts)
