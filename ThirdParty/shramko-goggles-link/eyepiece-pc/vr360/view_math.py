"""View math of the 360 player: head pose -> rotation, output pixel -> direction -> equirect (u, v).

Pure Python, no numpy. This is the reference (test oracle) of the GPU shader of stage 2.

World axes: x right, y up, z forward (the "front" of the video, u = 0.5, v = 0.5).
Angles in degrees. Sign table (one place to flip after the live check V3, see lane file "Not verified"):
  yaw   > 0: head turns right  (view moves to larger longitude, to the right in the picture)
  pitch > 0: head looks up     (view moves up in the picture)
  roll  > 0: head tilts to the right shoulder (clockwise seen by the wearer)
"""
import math

SIGN_YAW = 1.0
SIGN_PITCH = 1.0
SIGN_ROLL = 1.0

MODE_360 = '360'
MODE_180 = '180'
STEREO_NONE = 'none'
STEREO_SBS = 'sbs'   # left eye = left half
STEREO_TB = 'tb'     # left eye = top half


def wrap180(a):
    """Angle in degrees wrapped to [-180, 180)."""
    return (a + 180.0) % 360.0 - 180.0


def rotation_matrix(yaw, pitch, roll):
    """3x3 rotation (row tuples) from camera space to world space: R = Ryaw * Rpitch * Rroll."""
    y = math.radians(SIGN_YAW * yaw)
    p = math.radians(SIGN_PITCH * pitch)
    r = math.radians(SIGN_ROLL * roll)
    cy, sy = math.cos(y), math.sin(y)
    cp, sp = math.cos(p), math.sin(p)
    cr, sr = math.cos(r), math.sin(r)
    # Roll about z (forward): clockwise for the wearer = camera right axis goes down.
    rz = ((cr, sr, 0.0), (-sr, cr, 0.0), (0.0, 0.0, 1.0))
    # Pitch about x: positive looks up (forward gets +y).
    rx = ((1.0, 0.0, 0.0), (0.0, cp, sp), (0.0, -sp, cp))
    # Yaw about y: positive turns right (forward gets +x).
    ry = ((cy, 0.0, sy), (0.0, 1.0, 0.0), (-sy, 0.0, cy))
    return _mul(ry, _mul(rx, rz))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def pixel_direction(px, py, width, height, fov_deg, rot):
    """World unit direction of output pixel (px, py) (pixel centre = +0.5). fov_deg is horizontal."""
    t = math.tan(math.radians(fov_deg) / 2.0)
    x = (2.0 * px / width - 1.0) * t
    y = (1.0 - 2.0 * py / height) * t * height / width
    d = (x, y, 1.0)
    w = tuple(sum(rot[i][k] * d[k] for k in range(3)) for i in range(3))
    n = math.sqrt(w[0] * w[0] + w[1] * w[1] + w[2] * w[2])
    return (w[0] / n, w[1] / n, w[2] / n)


def direction_to_lonlat(d):
    """(longitude, latitude) in degrees; lon 0 = front, positive right; lat positive up."""
    lon = math.degrees(math.atan2(d[0], d[2]))
    lat = math.degrees(math.asin(max(-1.0, min(1.0, d[1]))))
    return lon, lat


def lonlat_to_uv(lon, lat, mode=MODE_360):
    """Equirect (u, v) in [0, 1] (v = 0 top); None when outside the picture (180 mode behind the viewer)."""
    if mode == MODE_180:
        if abs(lon) > 90.0:
            return None
        u = 0.5 + lon / 180.0
    else:
        u = 0.5 + lon / 360.0
        u -= math.floor(u)
    v = 0.5 - lat / 180.0
    return u, v


def uv_to_source(u, v, stereo=STEREO_NONE):
    """Map (u, v) of one eye to the whole stored frame: stereo files show the left / top eye only."""
    if stereo == STEREO_SBS:
        return u * 0.5, v
    if stereo == STEREO_TB:
        return u, v * 0.5
    return u, v


def source_to_uv(u, v, stereo=STEREO_NONE):
    """Inverse of uv_to_source (for the oracle in tests)."""
    if stereo == STEREO_SBS:
        return u * 2.0, v
    if stereo == STEREO_TB:
        return u, v * 2.0
    return u, v


class Recenter:
    """Yaw offset so that the first pose (or the pose at the R key) is "front". The R key (`reset`) also makes the
    head pitch of that moment pitch 0 (u164-pose: goggles worn level showed the floor); the first pose at the
    start re-zeros yaw only, and until the first R the pitch is measured from level. Roll is never re-zeroed."""

    def __init__(self):
        self.offset = None
        self.pitch0 = 0.0
        self._take_pitch = False

    def reset(self):
        self.offset = None
        self._take_pitch = True

    def set(self, yaw):
        self.offset = yaw

    def apply(self, yaw, pitch, roll):
        if self.offset is None:
            self.offset = yaw
        if not math.isfinite(pitch):     # a broken sample: keep the zero and wait for a real pitch (review m1)
            return wrap180(yaw - self.offset), pitch, roll
        if self._take_pitch:
            self._take_pitch = False
            self.pitch0 = max(-90.0, min(90.0, pitch))
        return wrap180(yaw - self.offset), max(-90.0, min(90.0, pitch - self.pitch0)), roll


def sample_uv(px, py, width, height, fov_deg, pose, mode=MODE_360, stereo=STEREO_NONE):
    """Source-frame (u, v) for an output pixel, or None (black). pose = (yaw, pitch, roll) degrees."""
    rot = rotation_matrix(*pose)
    lon, lat = direction_to_lonlat(pixel_direction(px, py, width, height, fov_deg, rot))
    uv = lonlat_to_uv(lon, lat, mode)
    if uv is None:
        return None
    return uv_to_source(uv[0], uv[1], stereo)
