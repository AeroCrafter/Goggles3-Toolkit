"""View math of the 360 player against a procedural 5 deg colour-cell equirect (pure Python, no goggles)."""
import math
import random

from vr360 import view_math as vm

W, H, FOV = 64, 36, 60.0
CELL = 5.0


def cell_of(u, v):
    """Procedural equirect: every 5 deg cell has its own id; returns the cell centre (lon, lat)."""
    ix = min(71, int(u * 72))
    iy = min(35, int(v * 36))
    return ix * CELL + CELL / 2 - 180.0, 90.0 - (iy * CELL + CELL / 2)


def render_px(px, py, pose):
    uv = vm.sample_uv(px, py, W, H, FOV, pose)
    return cell_of(*uv)


def trace(n=200, seed=3):
    rnd = random.Random(seed)
    return [(rnd.uniform(-90, 90), rnd.uniform(-30, 30), rnd.uniform(-10, 10)) for _ in range(n)]


def err(a, b):
    return max(abs(vm.wrap180(a[0] - b[0])), abs(a[1] - b[1]))


def centre_error(render, poses):
    worst = 0.0
    for pose in poses:
        lon, lat = render(W / 2, H / 2, pose)
        worst = max(worst, err((lon, lat), pose))
    return worst


def test_centre_pixel_decodes_pose():
    assert centre_error(render_px, trace()) <= 5.0


def test_negative_control_pose_ignoring_renderer_fails():
    def ignoring(px, py, pose):
        return render_px(px, py, (0.0, 0.0, 0.0))
    assert centre_error(ignoring, trace()) > 45.0


def test_roll_sign_off_centre():
    # Roll 10 deg to the right shoulder: a point 20 deg right of the centre lands lower in the world.
    right = (W * 0.75, H / 2)
    rot0 = vm.rotation_matrix(0, 0, 0)
    rot1 = vm.rotation_matrix(0, 0, 10)
    lat0 = vm.direction_to_lonlat(vm.pixel_direction(*right, W, H, FOV, rot0))[1]
    lat1 = vm.direction_to_lonlat(vm.pixel_direction(*right, W, H, FOV, rot1))[1]
    assert abs(lat0) < 1e-6
    assert lat1 < -2.0
    # and the cell decoded from the colour map agrees within a cell
    assert abs(render_px(*right, (0, 0, 10))[1] - lat1) <= 2.6


def test_yaw_right_moves_right_pitch_up_moves_up():
    assert render_px(W / 2, H / 2, (30, 0, 0))[0] > 20
    assert render_px(W / 2, H / 2, (0, 30, 0))[1] > 20


def test_mode_180_and_wrap():
    assert vm.sample_uv(W / 2, H / 2, W, H, FOV, (120, 0, 0), vm.MODE_180) is None
    u, v = vm.sample_uv(W / 2, H / 2, W, H, FOV, (0, 0, 0), vm.MODE_180)
    assert abs(u - 0.5) < 1e-9 and abs(v - 0.5) < 1e-9
    u, _ = vm.sample_uv(W / 2, H / 2, W, H, FOV, (90, 0, 0), vm.MODE_180)
    assert abs(u - 1.0) < 1e-9
    u, _ = vm.sample_uv(W / 2, H / 2, W, H, FOV, (179, 0, 0), vm.MODE_360)
    assert 0.0 <= u < 1.0 and abs(u - (0.5 + 179 / 360)) < 1e-9


def test_stereo_half():
    u, v = vm.sample_uv(W / 2, H / 2, W, H, FOV, (0, 0, 0), stereo=vm.STEREO_SBS)
    assert abs(u - 0.25) < 1e-9 and abs(v - 0.5) < 1e-9
    u, v = vm.sample_uv(W / 2, H / 2, W, H, FOV, (0, 0, 0), stereo=vm.STEREO_TB)
    assert abs(u - 0.5) < 1e-9 and abs(v - 0.25) < 1e-9
    assert vm.source_to_uv(*vm.uv_to_source(0.3, 0.7, vm.STEREO_SBS), vm.STEREO_SBS) == (0.3, 0.7)


def test_recentre():
    rc = vm.Recenter()
    assert rc.apply(170, 5, 1) == (0.0, 5, 1)
    assert abs(rc.apply(-175, 0, 0)[0] - 15.0) < 1e-9
    rc.set(-175)
    assert abs(rc.apply(-175, 0, 0)[0]) < 1e-9
    rc.reset()
    assert rc.offset is None


def test_directions_are_unit_and_fov_edge():
    rot = vm.rotation_matrix(20, 10, 5)
    d = vm.pixel_direction(3, 7, W, H, FOV, rot)
    assert abs(math.sqrt(sum(c * c for c in d)) - 1.0) < 1e-12
    d = vm.pixel_direction(0, H / 2, W, H, FOV, vm.rotation_matrix(0, 0, 0))
    assert abs(vm.direction_to_lonlat(d)[0] + FOV / 2) < 1e-9


def test_recentre_key_rezeros_pitch_start_does_not():
    rc = vm.Recenter()
    assert rc.apply(10, -4.5, -10) == (0.0, -4.5, -10)     # start: yaw only, pitch from level
    rc.reset()                                             # R worn: head at -14 is straight ahead
    assert rc.apply(40, -14, 1.5) == (0.0, 0.0, 1.5)
    assert abs(rc.apply(40, -4, 1.5)[1] - 10.0) < 1e-9
    assert rc.apply(40, 80, 0)[1] == 90.0                  # clamped


def test_recentre_skips_a_nan_pitch_and_takes_the_next_real_one():
    """Review m1 (lead 32): a NaN pitch right after R must not become the pitch zero (the view stuck looking down)."""
    import math as _m
    r = vm.Recenter()
    r.apply(10.0, 0.0, 0.0)
    r.reset()
    _, p, _ = r.apply(10.0, float('nan'), 0.0)
    assert _m.isnan(p)
    _, p, _ = r.apply(10.0, -20.0, 0.0)
    assert p == 0.0
    _, p, _ = r.apply(10.0, -10.0, 0.0)
    assert p == 10.0
