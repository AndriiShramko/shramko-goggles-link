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


def _tmul(a, b):
    """a transposed times b."""
    return tuple(tuple(sum(a[k][i] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def rotation_angles(rot, yaw=None):
    """(yaw, pitch, roll) with rotation_matrix(yaw, pitch, roll) == rot: the inverse of rotation_matrix, exact also
    at pitch +-90 (there any yaw serves: the roll is taken against the yaw chosen; `yaw` = that choice, degrees, used
    only there). Pitch in [-90, 90]."""
    fx, fy, fz = rot[0][2], rot[1][2], rot[2][2]
    y = math.atan2(fx, fz) if yaw is None or math.hypot(fx, fz) > 1e-9 else math.radians(SIGN_YAW * yaw)
    p = math.atan2(fy, math.hypot(fx, fz))
    cy, sy, cp, sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
    m = _tmul(((cy, -sy * sp, sy * cp), (0.0, cp, sp), (-sy, -cy * sp, cy * cp)), rot)   # Ry(y) * Rx(p), then F^T rot
    r = math.atan2(m[0][1] - m[1][0], m[0][0] + m[1][1])
    return (SIGN_YAW * math.degrees(y), SIGN_PITCH * math.degrees(p), SIGN_ROLL * math.degrees(r))


# ---- u165-look: the goggles' angles through the poles ----
# The goggles' yaw, pitch, roll are ONE rotation, R = Ryaw * Rpitch * Rroll as rotation_matrix (checked on the owner's
# head logs, lane file docs/wip/train-165/u165-look.md). Near pitch -90 (looking straight down) only yaw + roll is
# defined: the goggles' own numbers swing (yaw and roll each by ~150 deg in one sample) while the head barely moves,
# and an Euler pose taken from them jumps the view. `head_angles` reads the rotation instead: pitch = the forward
# vector's elevation; yaw = the heading of the forward vector, turned smoothly (weight 0 at |pitch| POLE_FROM, 1 at 90,
# smoothstep) toward the heading of the head's up vector (the top of the head points where the wearer faces when he
# looks down; the back of the head when he looks up), so it is continuous straight through the pole; roll = the
# rest of the rotation against that yaw and pitch. No state, no branch: a function of the rotation alone.
# The angles alone cannot be continuous on every rotation (topology): there is one circle of heads where the yaw turns
# 180 deg at once (the blend vector is zero). For a head bent past straight down (or up) the yaw must turn from the up
# heading (at the pole) back to the goggles' own (where the numbers pass unchanged); the start of the blend moves from
# POLE_FROM down to POLE_FROM_PAST as the head bends past, so that circle lies at raw |pitch| ~48 with roll 180: the head
# bent 42 deg past straight down (or up). The owner's worn heads went 26-27 deg past (review 35 B1; R5 lp4 / run 2).
# Pages that take the whole rotation (YouTube, DeoVR direct, the 360 player) get the exact head (`exact_view`); only
# yaw / pitch pages (DeoVR gyroscope fallback, the simulator) see the circle.
POLE_FROM = 60.0       # upright heads (c >= POLE_C_PAST): the goggles' own numbers up to here (1.6.3 exactly)
POLE_FROM_PAST = 30.0  # head bent straight past the pole (c = -1): the blend starts here
POLE_C_PAST = -0.5     # c below which the start moves from POLE_FROM toward POLE_FROM_PAST (no fixture pose with
                       # |pitch| < 60 has c < -0.5: acceptance 2 is not touched)
POLE_TO = 90.0         # head upright (up heading = forward heading): the weight reaches 1 here
POLE_TO_PAST = 64.0    # head bent past straight down (up heading opposite the forward heading): already here
POLE_K = 2.0           # how fast the end moves from POLE_TO to POLE_TO_PAST as the two headings part


def _smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def pole_start(c=1.0):
    """|pitch| where the blend starts: POLE_FROM while c >= POLE_C_PAST, smoothly down to POLE_FROM_PAST at c = -1."""
    return POLE_FROM - (POLE_FROM - POLE_FROM_PAST) * _smoothstep((POLE_C_PAST - c) / (1.0 + POLE_C_PAST))


def pole_weight(pitch, c=1.0):
    """Weight of the up-vector heading in the yaw: 0 for |pitch| <= pole_start(c), 1 at the end, smoothstep between.
    c = cosine of the angle between the forward and the up heading (1 upright, -1 bent past the pole: the goggles'
    roll near 180). Past the pole the two headings point opposite ways and the yaw has to turn 180 deg between the
    pole (up heading) and the start (the goggles' yaw, 1.6.3); the end comes early (POLE_TO_PAST) and the start late
    (POLE_FROM_PAST) there, so the turn sits at raw |pitch| ~48, 42 deg past the pole, out of people's reach."""
    start = pole_start(c)
    end = POLE_TO - (POLE_TO - POLE_TO_PAST) * ((1.0 - c) / 2.0) ** POLE_K
    return _smoothstep((abs(pitch) - start) / (end - start))


def head_pose(yaw, pitch, roll):
    """The goggles' (yaw, pitch, roll) -> ((yaw, pitch, roll) continuous through the poles, residual).

    residual: None where the numbers pass unchanged (weight 0: |pitch| <= pole_start, or a sample that is not a
    number); else the rotation E with rotation_matrix(*angles) * E == the head's rotation (near the pole the
    continuous yaw is not the forward vector's heading, so the Euler pose alone points a little off; the player and
    the whole-rotation pages multiply E back in and show the head exactly, a page that takes angles only cannot)."""
    if not (math.isfinite(yaw) and math.isfinite(pitch) and math.isfinite(roll)):
        return (yaw, pitch, roll), None
    if abs(pitch) <= POLE_FROM_PAST:
        return (yaw, pitch, roll), None
    h = rotation_matrix(yaw, pitch, roll)
    f = (h[0][2], h[1][2], h[2][2])         # forward
    s = -f[1]                               # looking down: the top of the head faces ahead; looking up: the back
    u = (s * h[0][1], s * h[2][1])          # that heading (horizontal part of the up vector, signed)
    nf, nu = math.hypot(f[0], f[2]), math.hypot(u[0], u[1])
    c = (f[0] * u[0] + f[2] * u[1]) / (nf * nu) if nf * nu > 1e-12 else 1.0
    w = pole_weight(pitch, c)
    if w <= 0.0:
        return (yaw, pitch, roll), None
    y = math.atan2((1.0 - w) * f[0] + w * u[0], (1.0 - w) * f[2] + w * u[1])
    p = math.atan2(f[1], math.hypot(f[0], f[2]))
    cy, sy, cp, sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
    m = _tmul(((cy, -sy * sp, sy * cp), (0.0, cp, sp), (-sy, -cy * sp, cy * cp)), h)
    r = math.atan2(m[0][1] - m[1][0], m[0][0] + m[1][1])
    cr, sr = math.cos(r), math.sin(r)
    e = _tmul(((cr, sr, 0.0), (-sr, cr, 0.0), (0.0, 0.0, 1.0)), m)
    return (SIGN_YAW * math.degrees(y), SIGN_PITCH * math.degrees(p), SIGN_ROLL * math.degrees(r)), e


def head_angles(yaw, pitch, roll):
    """The goggles' (yaw, pitch, roll) -> (yaw, pitch, roll) continuous through the poles (`head_pose` without the
    residual): what the web360 page gets. Unchanged while |pitch| <= POLE_FROM."""
    return head_pose(yaw, pitch, roll)[0]


def exact_view(view, residual, prev=None):
    """A page that rebuilds the whole rotation from (yaw, pitch, roll) as rotation_matrix does: the view angles
    (`head_pose` angles after the zeros) with the residual multiplied back in, i.e. the recentred head exactly. Of the
    equal Euler forms the one with pitch in [-90, 90] (the pages clamp pitch there); at the pole itself, where only
    yaw +- roll is defined, the yaw of `prev` (the last angles sent) is kept. The numbers may flip near the pole, the
    picture never does."""
    if residual is None:
        return tuple(view)
    return rotation_angles(_mul(rotation_matrix(*view), residual), prev[0] if prev else None)


# Review 36 M1 (lead 36, stage B5): near straight down or up the continuous yaw turns by the pole blend, not by the
# head, and a predictor that extrapolates its rate snaps the picture (lp4 at 60 ms: 16 deg while the head moved 0.4).
# The prediction fades out there: full below |elevation| PREDICT_FADE_FROM, none above PREDICT_FADE_TO, smoothstep
# between, on the elevation of the head's forward vector (the rotation, whatever Euler form the goggles send).
PREDICT_FADE_FROM = 60.0    # = POLE_FROM: away from the poles the prediction is 1.6.3's (acceptance 2)
PREDICT_FADE_TO = 70.0      # stage B5 numbers in docs/wip/train-165/u165-look.md


def predict_fade(yaw, pitch, roll):
    """Share of the prediction to use for the head (yaw, pitch, roll): 1 while the forward vector is within
    PREDICT_FADE_FROM of the horizon, 0 beyond PREDICT_FADE_TO, smooth between; 0 for a pose that is not a number."""
    if not (math.isfinite(yaw) and math.isfinite(pitch) and math.isfinite(roll)):
        return 0.0
    fy = max(-1.0, min(1.0, rotation_matrix(yaw, pitch, roll)[1][2]))
    elev = abs(math.degrees(math.asin(fy)))
    return 1.0 - _smoothstep((elev - PREDICT_FADE_FROM) / (PREDICT_FADE_TO - PREDICT_FADE_FROM))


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


FRONT_PITCH_MAX = 60.0      # the front is taken from a head nearer to level than this (web360.sites, B6)


class Recenter:
    """Yaw offset so that the film's front is where the head faces at the start (the first pose) or at the optional R
    key (`reset`): turn only, as Oculus Quest (u165-look B6, the owner 07.12). Up/down and tilt always follow gravity,
    never re-zeroed. The front is taken in the head's continuous yaw (`head_pose`). A start with the head near straight
    down or up (|pitch| >= FRONT_PITCH_MAX) takes a provisional front there and the first pose under it takes it again;
    R takes it at once."""

    def __init__(self):
        self.offset = None
        self._provisional = False
        self._key = False

    def reset(self):
        self.offset = None
        self._key = True

    def set(self, yaw):
        self.offset = yaw
        self._provisional = False

    def apply(self, yaw, pitch, roll, residual=None):
        """View pose from the head's (continuous, `head_pose`) angles: the front a turn about the vertical; with the
        residual of `head_pose` (near a pole) the view is that turned head exactly, else these numbers are
        (`yaw - offset`, `pitch`, `roll`)."""
        level = math.isfinite(pitch) and abs(pitch) < FRONT_PITCH_MAX
        if self.offset is None or (self._provisional and level):
            self.offset = yaw
            self._provisional = not (level or self._key)
            self._key = False
        if not math.isfinite(pitch):     # a broken sample: keep the front and wait for a real pitch (review m1)
            return wrap180(yaw - self.offset), pitch, roll
        view = wrap180(yaw - self.offset), max(-90.0, min(90.0, pitch)), roll
        if residual is None:
            return view
        return rotation_angles(_mul(rotation_matrix(*view), residual))


def sample_uv(px, py, width, height, fov_deg, pose, mode=MODE_360, stereo=STEREO_NONE):
    """Source-frame (u, v) for an output pixel, or None (black). pose = (yaw, pitch, roll) degrees."""
    rot = rotation_matrix(*pose)
    lon, lat = direction_to_lonlat(pixel_direction(px, py, width, height, fov_deg, rot))
    uv = lonlat_to_uv(lon, lat, mode)
    if uv is None:
        return None
    return uv_to_source(uv[0], uv[1], stereo)
