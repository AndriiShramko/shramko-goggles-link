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


POLE_ZONE = 60.0      # |pitch| from here to the pole (straight down or up): yaw is ill-conditioned there
POLE_YAW_STEP = 10.0  # deg per pose: the most the yaw moves near the pole while the head is slow ...
POLE_YAW_K = 2.0      # ... plus this many times the head's own rotation in that pose (a fast head is not held back)
POLE_HYST = 20.0      # deg: the face direction must pass 90 + this before the yaw changes branch (no chatter)
POLE_MAX_ERR = 5.0    # deg: a yaw held back further than this view error goes straight to the exact yaw


def rotation_angle(a, b):
    """Angle in degrees of the rotation between two rotation matrices."""
    tr = sum(a[k][i] * b[k][i] for i in range(3) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def angles_with_yaw(rot, yaw):
    """(pitch, roll) that, with this yaw, give the rotation nearest to `rot`. Exact when `yaw` is the yaw of `rot`
    or that yaw + 180 (then the pitch is beyond +-90: the head past the pole); near the pole the error is about
    cos(pitch) * sin(yaw difference). Pitch in (-180, 180]."""
    m = _mul(rotation_matrix(-yaw, 0.0, 0.0), rot)
    p = math.degrees(math.atan2(m[1][2], m[2][2])) * SIGN_PITCH
    n = _mul(rotation_matrix(0.0, -p, 0.0), m)
    r = math.degrees(math.atan2(n[0][1] - n[1][0], n[0][0] + n[1][1])) * SIGN_ROLL
    return p, r


def pole_fade(pitch):
    """1 below POLE_ZONE of |pitch|, then down to 0 at the pole (and past it): the share of a predicted yaw or roll
    lead that is kept. Near the pole yaw and roll swing together (and `PoleSafe` holds the yaw back), so a lead
    from their rates alone would turn the view the wrong way (u164-flip: 29 deg at 50 ms on the S1o poses)."""
    return max(0.0, min(1.0, math.cos(math.radians(pitch)) / math.cos(math.radians(POLE_ZONE))))


def lead_pitch(pitch, lead):
    """pitch + lead within +-90; a pitch already past the pole (`PoleSafe`) is not clamped here but by the consumer
    after its pitch zero, else the pitch zero would turn the view back from straight down (u164-flip)."""
    return max(min(-90.0, pitch), min(max(90.0, pitch), pitch + lead))


def face_off_yaw(pitch, roll):
    """Degrees (0..180) between the pose's yaw and the face direction: the horizontal part of
    forward * cos(pitch) - up * sin(pitch), i.e. the forward direction at the horizon and the top of the head when
    looking straight down (the back of it straight up). Over 90: the head is past the pole and its yaw is the other
    branch (yaw + 180, pitch beyond +-90, roll + 180)."""
    p = math.radians(SIGN_PITCH * pitch)
    r = math.radians(SIGN_ROLL * roll)
    sp, cp = math.sin(p), math.cos(p)
    return abs(math.degrees(math.atan2(-sp * math.sin(r), cp * cp + sp * sp * math.cos(r))))


class PoleSafe:
    """Goggles pose -> the same head rotation as angles that stay continuous when the head looks straight down or up
    (u164-flip, S1o: looking far down, the goggles' yaw and roll jumped by about 180 and swung fast; the rotation
    itself was continuous, the angles were not, and the pitch zero of R and the prediction work on the angles).
    |pitch| below POLE_ZONE: the pose passes unchanged. Near the pole the yaw is the branch of the face direction
    (`face_off_yaw`: yaw + 180 with pitch beyond +-90 when the head is past straight down, so that the pitch zero
    still turns the view the right way), moves at most POLE_YAW_STEP + POLE_YAW_K * the head's rotation a pose, and
    pitch and roll are refitted to the head's rotation (`angles_with_yaw`; exact while the yaw is not held back).
    The consumers clamp pitch to +-90: past straight down or up the view stays there."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._yaw = None
        self._rot = None
        self._past = False      # the yaw is on the other branch (the head past the pole)

    def feed(self, yaw, pitch, roll):
        if not all(map(math.isfinite, (yaw, pitch, roll))):
            return yaw, pitch, roll         # a broken sample: the callers' own handling, the state stays
        rot = rotation_matrix(yaw, pitch, roll)
        prev, prev_rot = self._yaw, self._rot
        self._rot = rot
        if prev is None:
            # review u164-flip m2: the first pose (after `reset`: the web360 pump after every pause) takes its branch
            # from the face direction, else a head past the pole went out raw and the next pose stepped to the
            # other branch (the distance past the pole). Upright raw poses away from the pole pass as before. The
            # threshold is the switch of the pole zone from the raw branch (90 + POLE_HYST): a face direction about 90
            # off (goggles on their side, S1o pose 0) stays raw, whose view is exact, not clamped to the pole.
            self._past = ((abs(pitch) >= POLE_ZONE or abs(wrap180(roll)) >= 90.0 - POLE_HYST)
                          and face_off_yaw(pitch, roll) > 90.0 + POLE_HYST)
            if not self._past:
                self._yaw = yaw
                return yaw, pitch, roll
            return self._other_branch(rot, yaw)
        if abs(pitch) < POLE_ZONE:
            if self._past and abs(wrap180(roll)) >= 90.0 - POLE_HYST:
                # review u164-flip M1: the head more than 30 deg past the pole leaves the zone on the goggles' flipped
                # branch (yaw + 180, roll ~180); handing those raw angles back would jump the view by the distance
                # past the pole minus 90 (the consumer clamped the pose before to the pole). The other branch stays
                # until the raw pose is upright again (a plain latch is not enough: `face_off_yaw` is degenerate at
                # raw |pitch| 45 with roll 180).
                return self._other_branch(rot, yaw)
            self._yaw, self._past = yaw, False
            return yaw, pitch, roll
        off = face_off_yaw(pitch, roll)
        if off > 90.0 + POLE_HYST:
            self._past = True
        elif off < 90.0 - POLE_HYST:
            self._past = False
        target = yaw + 180.0 if self._past else yaw
        lim = POLE_YAW_STEP + POLE_YAW_K * rotation_angle(prev_rot, rot)
        d = wrap180(target - prev)
        out = wrap180(prev + max(-lim, min(lim, d)))
        # the view error of a held-back yaw is about cos(pitch) * sin(yaw difference): far from the pole (or after a
        # hole in the poses) it is not worth it, the exact yaw goes at once
        held = math.cos(math.radians(pitch)) * abs(math.sin(math.radians(target - out)))
        if held > math.sin(math.radians(POLE_MAX_ERR)):
            out = wrap180(target)
        self._yaw = out
        p, r = angles_with_yaw(rot, out)
        return out, p, r

    def _other_branch(self, rot, yaw):
        """The head's exact rotation with yaw + 180 (pitch beyond +-90, roll ~0): the head past the pole."""
        out = wrap180(yaw + 180.0)
        self._yaw = out
        p, r = angles_with_yaw(rot, out)
        return out, p, r


def sample_uv(px, py, width, height, fov_deg, pose, mode=MODE_360, stereo=STEREO_NONE):
    """Source-frame (u, v) for an output pixel, or None (black). pose = (yaw, pitch, roll) degrees."""
    rot = rotation_matrix(*pose)
    lon, lat = direction_to_lonlat(pixel_direction(px, py, width, height, fov_deg, rot))
    uv = lonlat_to_uv(lon, lat, mode)
    if uv is None:
        return None
    return uv_to_source(uv[0], uv[1], stereo)
