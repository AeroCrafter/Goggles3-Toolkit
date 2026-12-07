"""GPU view renderer (vr360/gl_view.py) against the pure-Python view_math reference.

Source: a procedural 5 deg colour-cell equirect in NV12 (720x360): Y encodes the longitude cell (16 + 3*ix),
U encodes the latitude cell (16 + 6*iy), V = 128. The GPU renders 1920x1080 NV12 views at 20 poses; at 9 points
per view the decoded cell must equal the cell `view_math` predicts (or its neighbour, on a border).
Built-in negative control: the same check on views rendered with one fixed pose must fail.
Skips when moderngl or an OpenGL 3.3 context is missing (hosted runners): a skip is not a pass.
"""
import random

import pytest

from vr360 import view_math as vm

gl_view = pytest.importorskip('vr360.gl_view')

SRC_W, SRC_H = 720, 360          # 10 luma px per 5 deg cell
FOV = 60.0
W, H = gl_view.OUT_W, gl_view.OUT_H
POINTS = [(fx, fy) for fy in (0.1, 0.5, 0.9) for fx in (0.1, 0.5, 0.9)]


@pytest.fixture(scope='module')
def view():
    try:
        v = gl_view.GLView()
    except gl_view.GLUnavailable as e:
        pytest.skip(str(e))
    yield v
    v.release()


def cell_frame(right_half_y=None):
    """NV12 bytes of the colour-cell equirect. right_half_y: fill the right half of Y with this value."""
    row_y = bytes(16 + 3 * (x // 10) for x in range(SRC_W))
    if right_half_y is not None:
        row_y = row_y[:SRC_W // 2] + bytes([right_half_y]) * (SRC_W // 2)
    y_plane = row_y * SRC_H
    uv = bytearray()
    for cy in range(SRC_H // 2):
        uv += bytes([16 + 6 * (cy // 5), 128]) * (SRC_W // 2)
    return y_plane + bytes(uv)


def poses(n=20, seed=7):
    rnd = random.Random(seed)
    return [(rnd.uniform(-90, 90), rnd.uniform(-30, 30), rnd.uniform(-10, 10)) for _ in range(n)]


def decode(buf, px, py):
    """(ix, iy) cell read from the rendered NV12 at luma pixel (px, py)."""
    y = buf[py * W + px]
    u = buf[W * H + (py // 2) * W + (px // 2) * 2]
    return round((y - 16) / 3.0), round((u - 16) / 6.0)


def expected(px, py, pose, mode=vm.MODE_360, stereo=vm.STEREO_NONE):
    u, _ = vm.sample_uv(px + 0.5, py + 0.5, W, H, FOV, pose, mode, stereo)
    # chroma sample = centre of the 2x2 luma block
    _, v = vm.sample_uv(2 * (px // 2) + 1, 2 * (py // 2) + 1, W, H, FOV, pose, mode, stereo)
    return min(71, int(u * 72)), min(35, int(v * 36))


def cell_close(a, b):
    dx = abs(a[0] - b[0]) % 72
    return min(dx, 72 - dx) <= 1 and abs(a[1] - b[1]) <= 1


def render_all(view, pose_list, render_pose=None):
    """Mismatch count over all poses x 9 points; render_pose(pose) chooses the pose given to the GPU."""
    buf = view.new_buffer()
    bad = exact = 0
    for pose in pose_list:
        view.render(render_pose(pose) if render_pose else pose, FOV)
        view.read_into(buf)
        for fx, fy in POINTS:
            px, py = int(fx * W), int(fy * H)
            got, want = decode(buf, px, py), expected(px, py, pose)
            exact += got == want
            bad += not cell_close(got, want)
    return bad, exact


def test_colour_cells_match_view_math(view):
    view.upload_nv12(cell_frame(), SRC_W, SRC_H)
    bad, exact = render_all(view, poses())
    assert bad == 0, '%d of %d samples off by more than one cell' % (bad, 20 * 9)
    assert exact >= 0.8 * 20 * 9, 'only %d exact cells of %d' % (exact, 20 * 9)


def test_negative_control_fixed_pose_fails(view):
    view.upload_nv12(cell_frame(), SRC_W, SRC_H)
    bad, _ = render_all(view, poses(), render_pose=lambda p: (0.0, 0.0, 0.0))
    assert bad > 0.5 * 20 * 9, 'a renderer that ignores the pose passed the check (%d bad)' % bad


def test_pose_change_moves_picture(view):
    view.upload_nv12(cell_frame(), SRC_W, SRC_H)
    buf = view.new_buffer()
    cx, cy = W // 2, H // 2
    view.render((0, 0, 0), FOV)
    ix0, iy0 = decode(view.read_into(buf), cx, cy)
    view.render((30, 0, 0), FOV)
    ix1, _ = decode(view.read_into(buf), cx, cy)
    view.render((0, 20, 0), FOV)
    _, iy2 = decode(view.read_into(buf), cx, cy)
    assert abs(ix1 - ix0 - 6) <= 1, 'yaw 30 right moved the centre by %d cells' % (ix1 - ix0)
    assert abs(iy0 - iy2 - 4) <= 1, 'pitch 20 up moved the centre by %d cells' % (iy0 - iy2)


def test_mode_180_behind_is_black(view):
    view.upload_nv12(cell_frame(), SRC_W, SRC_H)
    buf = view.new_buffer()
    view.render((150, 0, 0), FOV, mode=vm.MODE_180)
    view.read_into(buf)
    assert buf[(H // 2) * W + W // 2] == gl_view.BLACK_Y
    assert buf[W * H + (H // 4) * W + W // 2] == gl_view.BLACK_UV
    view.render((0, 0, 0), FOV, mode=vm.MODE_180)
    view.read_into(buf)
    assert decode(buf, W // 2, H // 2) == expected(W // 2, H // 2, (0, 0, 0), vm.MODE_180)


def test_stereo_sbs_shows_left_half_only(view):
    view.upload_nv12(cell_frame(right_half_y=250), SRC_W, SRC_H)
    buf = view.new_buffer()
    for pose in poses(6, seed=11):
        view.render(pose, FOV, stereo=vm.STEREO_SBS)
        view.read_into(buf)
        ys = [buf[int(fy * H) * W + int(fx * W)] for fx, fy in POINTS]
        assert 250 not in ys, 'right half of a side-by-side file was shown'


def test_read_into_reuses_buffer(view):
    view.upload_nv12(cell_frame(), SRC_W, SRC_H)
    buf = view.new_buffer()
    assert len(buf) == W * H * 3 // 2
    view.render((0, 0, 0), FOV)
    assert view.read_into(buf) is buf
    with pytest.raises(ValueError):
        view.read_into(bytearray(10))
