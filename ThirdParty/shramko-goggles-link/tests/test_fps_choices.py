"""Stage 4 of lane t1-b: --fps allows only 50 and 100; old values map to the nearest."""
import eyepiece_pc as ep_pc


def test_allowed_and_auto_unchanged():
    for v in (0, 50, 100):
        assert ep_pc.normalize_fps(v) == (v, None)


def test_old_values_map_with_one_line():
    for old, new in ((60, 50), (75, 100), (90, 100), (120, 100)):
        fps, note = ep_pc.normalize_fps(old)
        assert fps == new and str(old) in note and str(new) in note


def test_old_command_lines_still_parse():
    for v in ('60', '75', '90', '120', '50', '100'):
        assert ep_pc.parse_args(['--fps', v]).fps == int(v)
