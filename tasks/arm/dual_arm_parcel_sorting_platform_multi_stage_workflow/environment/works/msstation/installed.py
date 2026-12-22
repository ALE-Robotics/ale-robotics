"""The station as installed: where the conveyor stands against its drawing.

The station's configuration states the drawing (``world.station``, the lines ``world.entry_y`` / ``scan_y`` /
``exit_y``, the line setting's set-down range and indexing zone, the hardware boxes). A real site differs from its
drawing by the conveyor's placement error: ``installation.conveyor`` = {"d_xyz_m": [dx, dy, dz], "d_yaw_deg": psi},
a rigid motion of the whole conveyor about its own centre c (the centre of its top run at belt height: x the belt's
centre line, y 0, z the belt's top): a point p of the conveyor's drawing stands at c + R_z(psi) (p - c) + d. It lies
inside the installation tolerance the configuration publishes (``installation_tolerance.conveyor``: across = S x,
along = S y, height = S z, yaw; ``load_config`` refuses an installation outside it).

Everything that is part of the conveyor or marked on it moves with it: the belt (its surface and its travel
direction), the frame and its legs, the rails, the guides and the lip, the drive (``CONVEYOR_HARDWARE``), and the
set-down place, the indexing zone, the scan line and the exit line, which stay at their drawing's coordinates along
and across the conveyor. A fixed camera's mount moves with its camera's installed position error
(``CAMERA_MOUNTS``: the infeed camera's body, plate and rod). The frame S, the mounting plate, the robot bay, the
head camera's housing and rod and the published keep-outs do not move.

    cfg = as_installed(cfg)                    # the configuration with its "as_installed" block (grader-only)
    pl = placement(cfg)                        # the conveyor's placement (Placement)
    pl.site(p), pl.drawing(p)                  # a point of the drawing where it stands; the drawing's coordinates
    installed_station(cfg)                     # the installed station: belt, lines, parts (what the cell builds)

With a zero error (and no camera mount moved) ``as_installed`` returns the configuration unchanged and every cell
built from it is the drawing's to the last bit.
"""

from __future__ import annotations

import copy
import math

__all__ = ["as_installed", "placement", "Placement", "installed_station", "conveyor_tolerance",
           "check_installation", "public_tolerance", "public_camera_tolerance", "CONVEYOR_HARDWARE", "CAMERA_MOUNTS",
           "CONVEYOR_TOLERANCE", "INSTALLED_KEY", "INSTALLATION_KEYS", "CAMERA_KEYS", "tolerance_corners",
           "conveyor_parts"]

# the configuration's grader-only block that holds the installation as resolved by ``as_installed``
INSTALLED_KEY = "as_installed"
# the installation tolerance of the conveyor against its drawing (the public part of the configuration states it:
# ``installation_tolerance.conveyor``; this is the default of the configuration's defaults)
CONVEYOR_TOLERANCE = {"across_m": 0.005, "along_m": 0.008, "height_m": 0.004, "yaw_deg": 0.2}
# the station's hardware boxes that are part of the conveyor (its drive at the discharge end)
CONVEYOR_HARDWARE = ("belt_drive_unit", "belt_drive_motor_cover", "belt_drive_motor", "belt_drive_motor_terminal")
# the station's hardware boxes that are a fixed camera's mount: {camera: boxes}
CAMERA_MOUNTS = {"infeed": ("infeed_camera_body", "infeed_camera_bracket", "infeed_camera_rod")}
# the keys an installation may hold: the conveyor's placement, the cameras' errors, the record of the draw's seed
INSTALLATION_KEYS = ("cameras", "conveyor", "seed_hex")
# the keys of one camera's installation error (``cameras.Cameras._install``)
CAMERA_KEYS = ("d_pos_m", "d_rotvec_rad", "focal_scale")


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def conveyor_tolerance(cfg: dict) -> dict:
    """The conveyor's published installation tolerance (``installation_tolerance.conveyor``)."""
    t = (cfg.get("installation_tolerance") or {}).get("conveyor") or CONVEYOR_TOLERANCE
    return {k: float(t[k]) for k in ("across_m", "along_m", "height_m", "yaw_deg")}


def _conveyor_block(cfg: dict):
    c = ((cfg.get("installation") or {}).get("conveyor"))
    if c is None:
        return None
    if not isinstance(c, dict) or set(c) - {"d_xyz_m", "d_yaw_deg"}:
        raise ValueError("installation.conveyor is {d_xyz_m: [dx, dy, dz], d_yaw_deg}")
    d = c.get("d_xyz_m")
    if not (isinstance(d, list) and len(d) == 3 and all(_finite(v) for v in d) and _finite(c.get("d_yaw_deg"))):
        raise ValueError("installation.conveyor needs d_xyz_m (three finite numbers) and d_yaw_deg (finite)")
    return [float(v) for v in d], float(c["d_yaw_deg"])


def public_tolerance() -> dict:
    """The tolerance an installation is checked against: the package's published one (``CONVEYOR_TOLERANCE``, the
    value the manual prints), whatever a loaded configuration says about ``installation_tolerance``."""
    return {k: float(CONVEYOR_TOLERANCE[k]) for k in ("across_m", "along_m", "height_m", "yaw_deg")}


def public_camera_tolerance() -> dict:
    """{camera: {"position_m", "angle_deg", "focal_rel"}}: the package's published installation tolerance of every
    camera (``cameras.installation_tolerance`` of the defaults, the values the site's camera data prints; a wrist
    camera takes the "wrist" entry), whatever a loaded configuration says."""
    from .config import CAMERA_NAMES, DEFAULTS
    tol = DEFAULTS["cameras"]["installation_tolerance"]
    out = {}
    for name in CAMERA_NAMES:
        t = tol["wrist" if name.startswith("wrist") else name]
        out[name] = {"position_m": float(t["position_m"]), "angle_deg": float(t["angle_deg"]),
                     "focal_rel": float(tol["focal_rel"])}
    return out


def _vector3(v):
    return isinstance(v, list) and len(v) == 3 and all(_finite(x) for x in v)


def _check_cameras(cams) -> None:
    """Every camera's installation error: a known camera, known keys, each component well formed and inside the
    published tolerance (``public_camera_tolerance``: the position error's length, the rotation's angle, the focal
    length's relative error). The text names the camera, the component and the tolerance, never the value."""
    if not isinstance(cams, dict):
        raise ValueError("installation.cameras is {camera: {d_pos_m, d_rotvec_rad, focal_scale}}")
    tol = public_camera_tolerance()
    for cam, c in cams.items():
        if cam not in tol:
            raise ValueError("installation.cameras: unknown camera %r (known: %s)" % (str(cam)[:40], ", ".join(tol)))
        if not isinstance(c, dict):
            raise ValueError("installation.cameras.%s is {d_pos_m, d_rotvec_rad, focal_scale}" % cam)
        extra = sorted(str(k)[:40] for k in c if k not in CAMERA_KEYS)
        if extra:
            raise ValueError("installation.cameras.%s: unknown keys %s (known: %s)" % (cam, extra, ", ".join(CAMERA_KEYS)))
        t = tol[cam]
        if "d_pos_m" in c:
            if not _vector3(c["d_pos_m"]):
                raise ValueError("installation.cameras.%s.d_pos_m must be three finite numbers" % cam)
            if math.sqrt(sum(float(x) ** 2 for x in c["d_pos_m"])) > t["position_m"] + 1e-12:
                raise ValueError("installation.cameras.%s: the position error lies outside the installation "
                                 "tolerance %.6g m" % (cam, t["position_m"]))
        if "d_rotvec_rad" in c:
            if not _vector3(c["d_rotvec_rad"]):
                raise ValueError("installation.cameras.%s.d_rotvec_rad must be three finite numbers" % cam)
            if math.degrees(math.sqrt(sum(float(x) ** 2 for x in c["d_rotvec_rad"]))) > t["angle_deg"] + 1e-9:
                raise ValueError("installation.cameras.%s: the angle error lies outside the installation "
                                 "tolerance %.6g deg" % (cam, t["angle_deg"]))
        if "focal_scale" in c:
            if not (_finite(c["focal_scale"]) and float(c["focal_scale"]) > 0.0):
                raise ValueError("installation.cameras.%s.focal_scale must be a finite number > 0" % cam)
            if abs(float(c["focal_scale"]) - 1.0) > t["focal_rel"] + 1e-12:
                raise ValueError("installation.cameras.%s: the focal length's error lies outside the installation "
                                 "tolerance %.6g" % (cam, t["focal_rel"]))


def check_installation(cfg: dict) -> None:
    """Raise ValueError when the installation holds a key the loader does not know (at every level:
    ``INSTALLATION_KEYS``, the conveyor's two, a known camera's ``CAMERA_KEYS``), is malformed, or lies outside the
    package's published tolerance: the conveyor's (a component past its tolerance's size; ``public_tolerance``) and
    every camera's (``public_camera_tolerance``). The text names the component and the published tolerance, never
    the installation's value."""
    inst = cfg.get("installation")
    if inst is None:
        return
    if not isinstance(inst, dict):
        raise ValueError("installation is {cameras, conveyor}")
    extra = sorted(str(k)[:40] for k in inst if k not in INSTALLATION_KEYS)
    if extra:
        raise ValueError("installation: unknown keys %s (known: %s)" % (extra, ", ".join(INSTALLATION_KEYS)))
    if "seed_hex" in inst and not isinstance(inst["seed_hex"], str):
        raise ValueError("installation.seed_hex must be a string")
    _check_cameras({} if inst.get("cameras") is None else inst["cameras"])
    blk = _conveyor_block(cfg)
    if blk is None:
        return
    d, yaw = blk
    tol = public_tolerance()
    for v, k in ((d[0], "across_m"), (d[1], "along_m"), (d[2], "height_m"), (yaw, "yaw_deg")):
        if abs(v) > tol[k] + 1e-12:
            raise ValueError("installation.conveyor: the %s component lies outside the installation tolerance %.6g"
                             % (k.rsplit("_", 1)[0], tol[k]))


class Placement(object):
    """The conveyor's rigid placement: a point p of its drawing stands at c + R (p - c) + d (R a turn about the
    vertical by ``yaw_deg``). ``zero``: the drawing itself (every method returns its input's values unchanged)."""

    def __init__(self, pivot, d, yaw_deg):
        self.pivot = [float(v) for v in pivot]
        self.d = [float(v) for v in d]
        self.yaw_deg = float(yaw_deg)
        self.zero = not (any(v != 0.0 for v in self.d) or self.yaw_deg != 0.0)
        a = math.radians(self.yaw_deg)
        self.c, self.s = math.cos(a), math.sin(a)
        # the image of the drawing's origin: a body placed at (t, quat) carries its drawing coordinates to the site
        cx, cy, cz = self.pivot
        self.t = [cx + self.d[0] - (self.c * cx - self.s * cy), cy + self.d[1] - (self.s * cx + self.c * cy),
                  self.d[2]]
        self.quat = [math.cos(a / 2.0), 0.0, 0.0, math.sin(a / 2.0)]

    @property
    def R(self):
        return [[self.c, -self.s, 0.0], [self.s, self.c, 0.0], [0.0, 0.0, 1.0]]

    @property
    def travel(self):
        """The belt's travel direction as installed (unit, S)."""
        return [0.0, 1.0, 0.0] if self.zero else [-self.s, self.c, 0.0]

    def site(self, p):
        """Where the drawing's point p stands at the site (S)."""
        if self.zero:
            return [float(v) for v in p]
        cx, cy, cz = self.pivot
        x, y, z = float(p[0]) - cx, float(p[1]) - cy, float(p[2]) - cz
        return [cx + self.c * x - self.s * y + self.d[0], cy + self.s * x + self.c * y + self.d[1],
                cz + z + self.d[2]]

    def drawing(self, p):
        """The drawing's coordinates of the site's point p (along the conveyor: y; across: x; z against the
        drawing's heights)."""
        if self.zero:
            return [float(v) for v in p]
        cx, cy, cz = self.pivot
        x, y, z = float(p[0]) - cx - self.d[0], float(p[1]) - cy - self.d[1], float(p[2]) - cz - self.d[2]
        return [cx + self.c * x + self.s * y, cy - self.s * x + self.c * y, cz + z]

    def along(self, p) -> float:
        """The drawing's y of the site's point p (where it is along the conveyor)."""
        if self.zero:
            return float(p[1])
        return self.drawing(p)[1]

    def yaw(self, angle_rad: float) -> float:
        """A heading against the conveyor's drawing as a heading in S."""
        return float(angle_rad) if self.zero else float(angle_rad) + math.radians(self.yaw_deg)

    def to_dict(self) -> dict:
        return {"pivot_m": list(self.pivot), "d_xyz_m": list(self.d), "d_yaw_deg": self.yaw_deg}


def _pivot(cfg: dict):
    st = cfg["world"]["station"]
    return [float(st["belt_center_x"]), 0.0, float(st["belt_height"])]


def placement(cfg: dict) -> Placement:
    """The conveyor's placement of a configuration (its ``as_installed`` block, else its ``installation.conveyor``;
    neither: the drawing)."""
    blk = cfg.get(INSTALLED_KEY)
    if isinstance(blk, dict) and isinstance(blk.get("conveyor"), dict):
        c = blk["conveyor"]
        return Placement(c["pivot_m"], c["d_xyz_m"], c["d_yaw_deg"])
    b = _conveyor_block(cfg)
    if b is None:
        return Placement(_pivot(cfg), [0.0, 0.0, 0.0], 0.0)
    return Placement(_pivot(cfg), b[0], b[1])


def _mount_moves(cfg: dict) -> dict:
    """{box name: [dx, dy, dz]}: the hardware boxes of a fixed camera's mount and its camera's installed position
    error (none: nothing moves)."""
    cams = (cfg.get("installation") or {}).get("cameras") or {}
    out = {}
    for cam, boxes in CAMERA_MOUNTS.items():
        d = (cams.get(cam) or {}).get("d_pos_m")
        if d is not None and any(float(v) != 0.0 for v in d):
            for b in boxes:
                out[b] = [float(v) for v in d]
    return out


def as_installed(cfg: dict) -> dict:
    """The configuration as installed (a new dict): with the conveyor's placement and the camera mounts' moves
    resolved into its grader-only ``as_installed`` block, which the cell, its truth and its privileged state read.
    Zero errors: the configuration unchanged (an equal copy). Already resolved: returned as it is (a copy)."""
    out = copy.deepcopy(cfg)
    if isinstance(out.get(INSTALLED_KEY), dict):
        return out
    check_installation(out)
    pl = placement(out)
    moves = _mount_moves(out)
    if pl.zero and not moves:
        return out
    out[INSTALLED_KEY] = {"conveyor": pl.to_dict(), "mount_moves": moves,
                          "conveyor_hardware": [h for h in CONVEYOR_HARDWARE
                                                if any(str(b[0]) == h for b in out["world"].get("hardware_boxes")
                                                       or ())]}
    return out


def conveyor_parts(cfg: dict) -> list:
    """[(name, centre, half sizes)] of every collision part of the conveyor in its DRAWING (S): the rails, guides and
    lip, the frame's shell and legs, the drive's boxes."""
    from .config import cell_station
    from .station import frame_boxes, rail_boxes
    st = cell_station(cfg)
    out = [(n, list(c), list(h)) for n, (c, h) in rail_boxes(st).items()]
    out += [(n, list(c), list(h)) for n, (c, h) in frame_boxes(st).items()] if st.solid_frame else []
    out += [(str(n), list(c), list(h)) for n, c, h in st.hardware if str(n) in CONVEYOR_HARDWARE]
    return out


def _box_at(pl: Placement, centre, half):
    """(centre, half, yaw_deg, aabb lo, aabb hi) of a drawing's box of the conveyor as installed."""
    c = pl.site(centre)
    if pl.zero:
        h = [float(v) for v in half]
    else:
        ac, as_ = abs(pl.c), abs(pl.s)
        h = [ac * half[0] + as_ * half[1], as_ * half[0] + ac * half[1], float(half[2])]
    return c, [float(v) for v in half], pl.yaw_deg, [c[i] - h[i] for i in range(3)], [c[i] + h[i] for i in range(3)]


def installed_station(cfg: dict) -> dict:
    """The station as installed (S, metres): the conveyor's placement, the belt (its top's height at the centre,
    its travel direction, its friction), the lines across the belt (each the drawing's line through a point on the
    belt's centre line, with the travel as its normal: set-down range, indexing zone, scan, exit), every collision
    part of the conveyor (centre, drawing's half sizes, turn about the vertical, the box that holds it), the camera
    mounts' boxes as installed, and the parts that do not move (the head camera's housing and rod, the site's
    published keep-outs). The robot stands in S; nothing here moves it."""
    c = as_installed(cfg)
    pl = placement(c)
    w = c["world"]
    st = w["station"]
    cx, h = float(st["belt_center_x"]), float(st["belt_height"])

    def line(y):
        return {"y_drawing": float(y), "point": pl.site([cx, float(y), h]), "normal": pl.travel}

    lines = {"entry": line(w["entry_y"]), "scan": line(w["scan_y"]), "exit": line(w["exit_y"])}
    ln = c.get("line") or {}
    if isinstance(ln, dict) and ln.get("indexing_zone_y"):
        lines["indexing_zone"] = [line(v) for v in ln["indexing_zone_y"]]
    sd = ((ln.get("shifts") or {}).get("set_down_y")) if isinstance(ln, dict) else None
    if sd:
        lines["set_down"] = [line(v) for v in sd]
    parts = []
    for n, ce, hs in conveyor_parts(c):
        cc, hh, yaw, lo, hi = _box_at(pl, ce, hs)
        parts.append({"name": n, "centre": cc, "half_size": hh, "yaw_deg": yaw, "aabb": [lo, hi]})
    moves = (c.get(INSTALLED_KEY) or {}).get("mount_moves") or {}
    mounts = []
    for n, ce, hs in (w.get("hardware_boxes") or ()):
        if any(str(n) in b for b in CAMERA_MOUNTS.values()):
            dm = moves.get(str(n), [0.0, 0.0, 0.0])
            mounts.append({"name": str(n), "centre": [float(a) + float(b) for a, b in zip(ce, dm)],
                           "half_size": [float(v) for v in hs]})
    hc = w.get("head_camera") or {}
    fixed = [{"name": "head_camera_" + k, "centre": list(hc[k]["centre"]), "half_size": list(hc[k]["half_size"])}
             for k in ("housing", "rod") if isinstance(hc.get(k), dict)]
    from .install import load_site
    keep = [{"name": str(k["name"]), "kind": str(k.get("kind", "install")), "centre": list(k["centre"]),
             "half_size": list(k["half_size"])} for k in load_site().get("keep_outs", [])]
    return {"conveyor": pl.to_dict(), "belt": {"top_z": h + pl.d[2], "centre": pl.site([cx, 0.0, h]),
                                                "travel": pl.travel, "width_m": float(st["belt_width"]),
                                                "friction": float(st["belt_friction"])},
            "lines": lines, "parts": parts, "camera_mounts": mounts, "fixed": fixed, "keep_outs": keep}


def tolerance_corners(cfg: dict) -> list:
    """The installations at the corners of the published tolerance: every sign of the four components at their
    full size (16 placements, {"d_xyz_m", "d_yaw_deg"})."""
    t = conveyor_tolerance(cfg)
    out = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                for sw in (-1, 1):
                    out.append({"d_xyz_m": [sx * t["across_m"], sy * t["along_m"], sz * t["height_m"]],
                                "d_yaw_deg": sw * t["yaw_deg"]})
    return out
