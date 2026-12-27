"""The parcel station as installed: its functional geometry, its two fixed cameras as installed and its belt's motion,
in the station frame S (origin on the floor below the floor plate's datum mark, x toward the belt, y along the belt's
travel as drawn (downstream positive), z up; metres, radians).

    tr = load_truth(hidden_dir)             # the truth of the task: the drawing table and the installation
    tr.boxes                                # [(name, centre, half sizes)] the solid parts a robot can hit
    tr.belt                                 # the belt's surface box, travel direction, speeds, modes
    tr.lines                                # set-down zone, indexing zone, scan line, exit line (y in S)
    tr.cameras                              # {"infeed", "head"}: drawing, installed pose, intrinsics
    tr.conveyor                             # the conveyor's placement against its drawing (d_xyz_m, d_yaw_deg)
    tr.box_rot                              # {part: 3x3} the turn of each conveyor part (about the vertical)
    tr.keep_outs                            # the station's published install keep-outs (exact boxes)
    tr.structure_volumes                    # the published structure volumes (coarse, around unseen structure)
    export_true_twin(tr, folder)            # station.xml + site.json on the twin contract (the reference twin)

Nothing of the station is held here: the station's drawing is ``hidden_dir/twin/station_data.json``; the fixed
cameras' installation is ``installation.cameras`` and the conveyor's ``installation.conveyor`` of
``hidden_dir/station/station_config.json``, written once when the task is built (``build_hidden``); the station
cell, the survey pack and gate 06 read the same files.

The station as installed: the whole conveyor (belt, frame, legs, rails, guides, lip, drive, and the zones and lines
marked on it) stands at a rigid placement error against its drawing about the conveyor's own centre (the centre of
its top run at belt height, ``c``): a point p of the drawing goes to c + R_z(yaw) (p - c) + d. Each conveyor part
keeps its drawing's half sizes and is turned by R_z(yaw) (``box_rot``); its centre in ``boxes`` is the installed
one. The infeed camera's mount (its housing, plate and rod) moves with that camera's installed position error. The
frame S, the floor plate, the bay, the head camera's housing and rod and the published keep-outs do not move.
``draw(K, purpose, counters, n)`` is the keyed draw of the works (BLAKE2b-512 under K over a canonical JSON of the
purpose and the counters, block by block); the build draws the installation with it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field

import numpy as np

__all__ = ["TABLE_REL", "STATION_CONFIG_REL", "load_station_data", "load_installation", "load_truth", "draw",
           "camera_installation", "station_truth", "StationTruth", "export_true_twin", "true_twin_texts",
           "installation_block", "conveyor_installation", "load_conveyor", "drawing_truth", "conveyor_tolerance",
           "CONVEYOR_SHARE", "ZERO_CONVEYOR", "conveyor_motion", "MissingInstallation", "MissingTolerance",
           "TOLERANCE_KEYS", "VARIANT_TAG", "VARIANTS", "OTHER_PART_LEAST", "frame_boxes", "CV_FROM_MJ",
           "station_config_path", "read_station_config"]

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE_REL = os.path.join("twin", "station_data.json")
STATION_CONFIG_REL = os.path.join("station", "station_config.json")
CV_FROM_MJ = np.diag([1.0, -1.0, -1.0])
INSTALL_PURPOSE = "station/camera-installation"
INSTALL_COUNTERS = ["station"]
CONVEYOR_PURPOSE = "station/conveyor-installation"
CONVEYOR_COUNTERS = ["station", "conveyor"]
# the counter word of an installation variant (another installation of the same station: ``variant`` 1 or 2)
VARIANT_TAG = "variant"
# the installations of a hidden folder: 0 the record's; 1 every sign opposite to the record's, the sizes drawn again
# in the same window; 2 the record's signs, every size drawn in the other half of its window (``_other_part``)
VARIANTS = (0, 1, 2)
# variant 2: each size lies at least this share of its window's width from the record's
OTHER_PART_LEAST = 0.25
# the components of the conveyor's installation tolerance (across = S x, along = S y, height = S z, the heading
# about the vertical); the station's configuration states them (``installation_tolerance.conveyor``)
TOLERANCE_KEYS = ("across_m", "along_m", "height_m", "yaw_deg")
CAMERA_KEYS = ("d_pos_m", "d_rotvec_rad", "focal_scale")


class MissingInstallation(ValueError):
    """The hidden station configuration lacks a part of the station's installation (the conveyor's placement or a
    fixed camera's error): the folder is refused, never read as the drawing."""


class MissingTolerance(ValueError):
    """The station's configuration states no installation tolerance of the conveyor."""


# each component of the conveyor's placement error is this share of its tolerance (at least 0.4, inside it); the
# height's share keeps the belt's top 2.25 to 2.75 mm from its drawing at a 4 mm tolerance (never closer than
# 2.25 mm to a step of 5 mm, so that a survey rounded to 5 mm misses it by at least that much)
CONVEYOR_SHARE = {"across_m": (0.4, 0.95), "along_m": (0.4, 0.95), "height_m": (0.5625, 0.6875),
                  "yaw_deg": (0.4, 0.95)}
ZERO_CONVEYOR = {"d_xyz_m": [0.0, 0.0, 0.0], "d_yaw_deg": 0.0}


# ------------------------------------------------------------------------------------------------ keyed draws
def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def draw(secret: bytes, purpose: str, counters, n_bytes: int) -> bytes:
    """n_bytes keyed bytes for (purpose, counters) under the task secret (the works' keyed draw)."""
    msg = _canonical(["msworks-draw/1", str(purpose), list(counters)])
    out, block = b"", 0
    while len(out) < int(n_bytes):
        out += hashlib.blake2b(msg + block.to_bytes(8, "big"), key=bytes(secret), digest_size=64).digest()
        block += 1
    return out[:int(n_bytes)]


def _uniforms(raw: bytes):
    """Floats in [0, 1) from 8-byte blocks (53 bits each)."""
    return [(int.from_bytes(raw[i:i + 8], "big") >> 11) * (1.0 / (1 << 53)) for i in range(0, len(raw) - 7, 8)]


# ------------------------------------------------------------------------------------------------ data
def load_station_data(hidden_dir: str) -> dict:
    """The station's drawing table of the task (``hidden_dir/twin/station_data.json``): how it is drawn; how it
    stands is the installation block of the hidden station configuration."""
    with open(os.path.join(hidden_dir, TABLE_REL)) as fh:
        return json.load(fh)


def _installation(hidden_dir: str) -> dict:
    """The ``installation`` block of the hidden station configuration ({} when the file holds none)."""
    with open(os.path.join(hidden_dir, STATION_CONFIG_REL)) as fh:
        cfg = json.load(fh)
    inst = cfg.get("installation") if isinstance(cfg, dict) else None
    return inst if isinstance(inst, dict) else {}


def load_installation(hidden_dir: str) -> dict:
    """{camera: {"d_pos_m", "d_rotvec_rad", "focal_scale"}}: the fixed cameras as installed, from the station's
    configuration overrides in ``hidden_dir`` (``installation.cameras``). A camera without its whole error is refused
    (``MissingInstallation``, naming the camera and the key, never a value), in every regime."""
    cams = _installation(hidden_dir).get("cameras")
    cams = cams if isinstance(cams, dict) else {}
    out = {}
    for name in ("infeed", "head"):
        c = cams.get(name)
        missing = [k for k in CAMERA_KEYS if not isinstance(c, dict) or k not in c]
        if missing:
            raise MissingInstallation("the hidden station configuration holds no installed error of the %s camera "
                                      "(installation.cameras.%s: %s)" % (name, name, ", ".join(missing)))
        try:
            v = {"d_pos_m": [float(x) for x in c["d_pos_m"]], "d_rotvec_rad": [float(x) for x in c["d_rotvec_rad"]],
                 "focal_scale": float(c["focal_scale"])}
        except (TypeError, ValueError):
            raise ValueError("installation of camera %s is not three, three and one finite numbers" % name)
        if len(v["d_pos_m"]) != 3 or len(v["d_rotvec_rad"]) != 3 or not all(
                math.isfinite(x) for x in v["d_pos_m"] + v["d_rotvec_rad"] + [v["focal_scale"]]):
            raise ValueError("installation of camera %s is not three, three and one finite numbers" % name)
        out[name] = v
    return out


def load_conveyor(hidden_dir: str) -> dict:
    """{"d_xyz_m": [3], "d_yaw_deg"}: the conveyor's placement against its drawing (``installation.conveyor`` of the
    station's configuration overrides in ``hidden_dir``). A folder without it is refused (``MissingInstallation``),
    in every regime: it is never read as the drawing."""
    c = _installation(hidden_dir).get("conveyor")
    if not isinstance(c, dict) or "d_xyz_m" not in c or "d_yaw_deg" not in c:
        raise MissingInstallation("the hidden station configuration holds no installation of the conveyor "
                                  "(installation.conveyor: d_xyz_m, d_yaw_deg)")
    return _conveyor_block(c)


def _conveyor_block(c) -> dict:
    """The conveyor's placement checked (None: the drawing, for tooling that asks for it by passing None)."""
    if c is None:
        return json.loads(json.dumps(ZERO_CONVEYOR))
    try:
        d = [float(x) for x in c["d_xyz_m"]]
        yaw = float(c["d_yaw_deg"])
    except (TypeError, ValueError, KeyError):
        raise ValueError("the conveyor's installation is not three and one finite numbers")
    if len(d) != 3 or not all(math.isfinite(x) for x in d + [yaw]):
        raise ValueError("the conveyor's installation is not three and one finite numbers")
    return {"d_xyz_m": d, "d_yaw_deg": yaw}


def load_truth(hidden_dir: str) -> "StationTruth":
    """The station's truth from the task's hidden folder: the station as installed (the drawing table, the fixed
    cameras' errors and the conveyor's placement). A folder that lacks the conveyor's installation or a camera's
    error is refused with ``MissingInstallation`` in the real regime and in the development regime alike (there is
    no fallback to the drawing)."""
    return station_truth(load_station_data(hidden_dir), load_installation(hidden_dir), load_conveyor(hidden_dir))


def station_config_path(path: str | None = None) -> str:
    """The station's configuration file a tool reads: ``path``, else the station package's beside this one."""
    return path or os.path.join(os.path.dirname(HERE), "msstation", "station_config.json")


def read_station_config(path: str | None = None) -> dict:
    """The station's configuration (``station_config_path(path)``): the one reader of that file for the hidden
    table's build and for the data sheet, so that both take the conveyor's tolerance from the same file."""
    with open(station_config_path(path)) as fh:
        return json.load(fh)


def conveyor_tolerance(station_config: dict) -> dict:
    """The conveyor's published installation tolerance: ``installation_tolerance.conveyor`` of the station's
    configuration (at its top or under ``world``). It has no other source: a configuration without it is refused
    (``MissingTolerance``)."""
    if not isinstance(station_config, dict):
        raise MissingTolerance("the station's configuration is not an object")
    for block in (station_config, station_config.get("world") or {}):
        t = (block.get("installation_tolerance") or {}).get("conveyor") if isinstance(block, dict) else None
        if t:
            try:
                out = {k: float(t[k]) for k in TOLERANCE_KEYS}
            except (KeyError, TypeError, ValueError):
                raise MissingTolerance("installation_tolerance.conveyor needs %s" % ", ".join(TOLERANCE_KEYS))
            if not all(math.isfinite(v) and v > 0.0 for v in out.values()):
                raise MissingTolerance("installation_tolerance.conveyor: every component is a positive number")
            return out
    raise MissingTolerance("the station's configuration states no installation_tolerance.conveyor")


def _off_grid(v, step) -> bool:
    """Is v at least 5 % of a step away from every multiple of the step?"""
    r = abs(float(v) / step - round(float(v) / step))
    return r > 0.05


def _variant(variant) -> int:
    v = int(variant)
    if v != variant or v not in VARIANTS:
        raise ValueError("an installation variant is one of %s" % ", ".join(str(x) for x in VARIANTS))
    return v


def _other_part(rec_share: float, lo: float, hi: float, u: float) -> float:
    """A share of the window [lo, hi] in the half that does not hold ``rec_share`` (the record's), at least
    ``OTHER_PART_LEAST`` of the window's width away from it: drawn uniformly by ``u`` in [0, 1)."""
    w = float(hi) - float(lo)
    mid = 0.5 * (float(lo) + float(hi))
    least = OTHER_PART_LEAST * w
    r = float(rec_share)
    if r <= mid:
        a, b = max(mid, r + least), float(hi)
    else:
        a, b = float(lo), min(mid, r - least)
    return a + (b - a) * float(u)


def conveyor_installation(secret: bytes, tol: dict, draw_fn=None, variant: int = 0) -> dict:
    """{"d_xyz_m": [dx, dy, dz], "d_yaw_deg"}: the conveyor's placement error against its drawing, drawn from the
    task secret (keyed draw ``station/conveyor-installation``): each component of a random sign and a size of its
    share (CONVEYOR_SHARE) of its tolerance (``tol``: across_m, along_m, height_m, yaw_deg), continuous; a draw with a
    length within 0.05 mm of a millimetre (or a heading within 0.0005 deg of a hundredth of a degree) is drawn
    again under the next counter. Counters: ``["station", "conveyor", k]`` (k the first draw off the grid).

    ``variant`` 1 or 2: another installation of the same station (the differential check of what the agent reads):
    the same draw under the counters ``["station", "conveyor", "variant", variant, k]``.
      1: every component of the sign opposite to the installation of record (variant 0), its size drawn again in
         the same window: each differs from the record's by at least 0.8 of its tolerance (the height by at least
         1.125 of it);
      2: every component of the record's sign, its size drawn in the other half of its window, at least
         ``OTHER_PART_LEAST`` of the window's width from the record's (``_other_part``): across and along and the
         heading at least 0.1375 of their tolerance, the height at least 0.03125 of it (0.125 mm at 4 mm), and a
         size of the record's on one side of the window's middle has the variant's on the other."""
    if draw_fn is None:
        def draw_fn(purpose, counters, n):
            return draw(secret, purpose, counters, n)
    variant = _variant(variant)
    record = conveyor_installation(secret, tol, draw_fn) if variant else None
    counters = CONVEYOR_COUNTERS + ([VARIANT_TAG, variant] if variant else [])
    for attempt in range(256):
        u = _uniforms(draw_fn(CONVEYOR_PURPOSE, counters + [attempt], 8 * 8))
        v = []
        for i, k in enumerate(TOLERANCE_KEYS):
            lo, hi = CONVEYOR_SHARE[k]
            share = lo + (hi - lo) * u[2 * i]
            if record is None:
                sign = 1.0 if u[2 * i + 1] < 0.5 else -1.0
            else:
                rv = (record["d_xyz_m"] + [record["d_yaw_deg"]])[i]
                if variant == 1:
                    sign = -1.0 if rv > 0 else 1.0
                else:
                    sign = 1.0 if rv > 0 else -1.0
                    share = _other_part(abs(rv) / float(tol[k]), lo, hi, u[2 * i])
            v.append(sign * share * float(tol[k]))
        d = [round(float(x), 9) for x in v[:3]]
        yaw = round(float(v[3]), 9)
        if all(_off_grid(x, 0.001) for x in d) and _off_grid(yaw, 0.01):
            return {"d_xyz_m": d, "d_yaw_deg": yaw}
    raise ValueError("no conveyor installation off the grid")


def _rot_from_xyaxes(xy) -> np.ndarray:
    """MuJoCo camera frame (columns x right, y up, z backward) from ``xyaxes``."""
    x = np.asarray(xy[:3], float)
    x /= np.linalg.norm(x)
    y = np.asarray(xy[3:], float)
    y -= x * float(x @ y)
    y /= np.linalg.norm(y)
    return np.column_stack([x, y, np.cross(x, y)])


def _rotvec_matrix(rv) -> np.ndarray:
    rv = np.asarray(rv, float)
    a = float(np.linalg.norm(rv))
    if a < 1e-15:
        return np.eye(3)
    k = rv / a
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def _unit_vector(u1, u2) -> np.ndarray:
    z = 2.0 * u1 - 1.0
    phi = 2.0 * math.pi * u2
    r = math.sqrt(max(0.0, 1.0 - z * z))
    return np.array([r * math.cos(phi), r * math.sin(phi), z])


def _away_from(u, ref) -> np.ndarray:
    """The unit vector u mirrored into the half space away from ``ref`` (u . ref <= 0)."""
    r = np.asarray(ref, float)
    n = float(np.linalg.norm(r))
    if n < 1e-15:
        return u
    r = r / n
    dot = float(u @ r)
    return u - 2.0 * dot * r if dot > 0.0 else u


def camera_installation(secret: bytes, data: dict, draw_fn=None, variant: int = 0) -> dict:
    """{camera: {"d_pos_m", "d_rotvec_rad", "focal_scale"}}: each fixed camera's error against its drawing, inside the
    stated tolerance (position and angle in the world frame, the focal length against the data sheet's), its size a
    drawn share of the tolerance (``installation_draw``) so that the drawing alone never stands in for the camera.
    ``draw_fn(purpose, counters, n)``: the keyed draw to use (default: ``draw`` under ``secret``). Counters:
    ``["station", <camera>]``.

    ``variant`` 1 or 2: another installation of the same cameras (counters ``["station", <camera>, "variant",
    variant]``).
      1: each error vector turned into the half space away from the record's (variant 0) and the focal scale on the
         other side of 1: each error vector then differs from the record's by at least the root of the sum of the
         two sizes' squares;
      2: each error vector of the record's direction (every coordinate of the record's sign) and the focal scale on
         the record's side of 1, the three sizes (the position error's length, the angle, the focal scale's distance
         from 1) each drawn in the other half of its share window, at least ``OTHER_PART_LEAST`` of the window's
         width from the record's (``_other_part``): the position's length by at least 0.125 of its tolerance, the
         angle by at least 0.1 of its tolerance, the focal scale by at least 0.15 of the focal tolerance."""
    sd = data
    if draw_fn is None:
        def draw_fn(purpose, counters, n):
            return draw(secret, purpose, counters, n)
    variant = _variant(variant)
    record = camera_installation(secret, data, draw_fn) if variant else None
    shares = sd["installation_draw"]
    fr = float(sd["focal_rel"])
    out = {}
    for name in sorted(sd["cameras"]):
        tol = sd["cameras"][name]["tolerance"]
        counters = INSTALL_COUNTERS + [name] + ([VARIANT_TAG, variant] if variant else [])
        u = _uniforms(draw_fn(INSTALL_PURPOSE, counters, 8 * 8))
        a_sh = shares["angle_share"][0] + (shares["angle_share"][1] - shares["angle_share"][0]) * u[0]
        p_sh = shares["position_share"][0] + (shares["position_share"][1] - shares["position_share"][0]) * u[5]
        f_sh = shares["focal_share"][0] + (shares["focal_share"][1] - shares["focal_share"][0]) * u[7]
        ur, up = _unit_vector(u[1], u[2]), _unit_vector(u[3], u[4])
        sign = 1.0 if u[6] < 0.5 else -1.0
        if record is not None and variant == 1:
            ur = _away_from(ur, record[name]["d_rotvec_rad"])
            up = _away_from(up, record[name]["d_pos_m"])
            sign = -1.0 if record[name]["focal_scale"] > 1.0 else 1.0
        elif record is not None:
            rec = record[name]
            r_rv, r_dp = np.asarray(rec["d_rotvec_rad"], float), np.asarray(rec["d_pos_m"], float)
            ur, up = r_rv / float(np.linalg.norm(r_rv)), r_dp / float(np.linalg.norm(r_dp))
            sign = 1.0 if rec["focal_scale"] > 1.0 else -1.0
            a_sh = _other_part(float(np.linalg.norm(r_rv)) / math.radians(float(tol["angle_deg"])),
                               shares["angle_share"][0], shares["angle_share"][1], u[0])
            p_sh = _other_part(float(np.linalg.norm(r_dp)) / float(tol["position_m"]),
                               shares["position_share"][0], shares["position_share"][1], u[5])
            f_sh = _other_part(abs(float(rec["focal_scale"]) - 1.0) / fr,
                               shares["focal_share"][0], shares["focal_share"][1], u[7])
        ang = math.radians(float(tol["angle_deg"])) * a_sh
        rv = ur * ang
        dp = up * float(tol["position_m"]) * p_sh
        fs = 1.0 + sign * fr * f_sh
        out[name] = {"d_pos_m": [round(float(v), 9) for v in dp], "d_rotvec_rad": [round(float(v), 9) for v in rv],
                     "focal_scale": round(float(fs), 9)}
    return out


def installation_block(secret: bytes, data: dict) -> dict:
    """The installation in the station cell's configuration format (``installation.cameras``), for the site."""
    return {"cameras": camera_installation(secret, data)}


# ------------------------------------------------------------------------------------------------ geometry
def frame_boxes(st: dict) -> dict:
    """The belt frame's boxes {name: (centre, half sizes)}: the shell (its top 2 mm below the belt surface, 1 cm wider
    than the belt on each side, 0.1 m deep) and three legs (two 40 mm posts 0.11 m apart, a cap plate, a brace)."""
    cx, h, hx, L = float(st["belt_center_x"]), float(st["belt_height"]), float(st["belt_width"]) / 2, \
        float(st["visible_half_len"])
    out = {"belt_shell": ([cx, 0.0, h - 0.052], [hx + 0.01, L, 0.05])}
    for i, ys in enumerate((-L + 0.15, 0.0, L - 0.15)):
        top, bot = h - 0.102, 0.012
        pz, ph = (top + bot) / 2, (top - bot) / 2
        out["belt_leg_%d_near" % i] = ([cx - 0.055, ys, pz], [0.02, 0.02, ph])
        out["belt_leg_%d_far" % i] = ([cx + 0.055, ys, pz], [0.02, 0.02, ph])
        out["belt_leg_%d_cap" % i] = ([cx, ys, h - 0.105], [0.085, 0.03, 0.003])
        out["belt_leg_%d_brace" % i] = ([cx, ys, 0.2], [0.035, 0.015, 0.01])
    return out


def _rail_boxes(st: dict) -> dict:
    cx, h, hx, L = float(st["belt_center_x"]), float(st["belt_height"]), float(st["belt_width"]) / 2, \
        float(st["visible_half_len"])
    W = float(st["work_window_half"])
    out = {"belt_rail_far": ([cx + hx + 0.022, 0.0, h - 0.005], [0.012, L, 0.05])}
    seg = (L - W) / 2
    for nm, top_above, ys in (("belt_rail_near_up", float(st["near_guide_up_height"]), -(W + seg)),
                              ("belt_rail_near_down", float(st["near_guide_down_height"]), W + seg)):
        out[nm] = ([cx - hx - 0.022, ys, h + round((top_above - 0.05) / 2, 9)],
                   [0.012, seg, round((top_above + 0.05) / 2, 9)])
    lip_top, lip_bot = h + float(st["lip_height"]), h - 0.021
    lhz, lcz = (lip_top - lip_bot) / 2, (lip_top + lip_bot) / 2
    out["belt_lip_near_up"] = ([cx - hx - 0.018, -W / 2, lcz], [0.008, W / 2, lhz])
    if st.get("lip_full_window", False):
        out["belt_lip_near_down"] = ([cx - hx - 0.018, W / 2, lcz], [0.008, W / 2, lhz])
    return out


def conveyor_motion(station: dict, conveyor: dict | None):
    """(R, apply(point), pivot, d) of the conveyor's placement ``conveyor`` ({"d_xyz_m", "d_yaw_deg"}) about its own
    centre (the centre of its top run at belt height, from the drawing ``station``): p -> c + R (p - c) + d. A zero
    placement gives the identity exactly (apply returns its point unchanged)."""
    cv = _conveyor_block(conveyor)
    d = np.asarray(cv["d_xyz_m"], float)
    yaw = math.radians(float(cv["d_yaw_deg"]))
    pivot = np.array([float(station["belt_center_x"]), 0.0, float(station["belt_height"])])
    c, s = math.cos(yaw), math.sin(yaw)
    R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    zero = not (np.any(d != 0.0) or yaw != 0.0)

    def apply(p):
        if zero:
            return [float(v) for v in p]
        return (R @ (np.asarray(p, float) - pivot) + pivot + d).tolist()

    return (np.eye(3) if zero else R), apply, pivot.tolist(), d.tolist()


def _x_at(p0, a, y):
    """The x of the line through p0 along a where it meets S y."""
    if abs(float(a[1])) < 1e-12:
        return float("nan")
    return float(p0[0] + a[0] * (float(y) - p0[1]) / a[1])


@dataclass
class StationTruth:
    data: dict
    boxes: list                       # [(name, centre[3], half[3])] the station's solid parts (structure), installed
    belt: dict                        # surface box, travel direction, speeds, modes (installed)
    lines: dict                       # set_down_y, indexing_zone_y, scan_y, exit_y (installed, along the centre line)
    cameras: dict                     # name -> drawing / installed pose, intrinsics
    installation: dict = field(default_factory=dict)
    keep_outs: list = field(default_factory=list)   # [(name, centre[3], half[3])] published install keep-outs
    structure_volumes: list = field(default_factory=list)   # [(name, centre[3], half[3])] published structure volumes
    conveyor: dict = field(default_factory=lambda: json.loads(json.dumps(ZERO_CONVEYOR)))
    box_rot: dict = field(default_factory=dict)     # {part: 3x3 list} the conveyor parts' turn (identity: absent)
    mount_moves: bool = True

    def structure_box(self, name):
        for n, c, h in self.boxes:
            if n == name:
                return np.asarray(c, float), np.asarray(h, float)
        raise KeyError(name)

    def rot(self, name) -> np.ndarray:
        """The turn of a structure box (the identity for a part that is not turned)."""
        r = self.box_rot.get(name)
        return np.eye(3) if r is None else np.asarray(r, float)

    def aabb(self, name):
        """(centre, half) of the axis-aligned box that holds a structure box as installed (turned)."""
        c, h = self.structure_box(name)
        return c, np.abs(self.rot(name)) @ h

    def move(self, p):
        """The installed place of a point of the conveyor's drawing."""
        return conveyor_motion(self.data["station"], self.conveyor)[1](p)

    @property
    def belt_top(self) -> float:
        """The belt surface's height as installed (the drawing's height plus the conveyor's height error)."""
        return float(self.data["station"]["belt_height"]) + float(self.conveyor["d_xyz_m"][2])

    def belt_x(self, y) -> float:
        """The x of the belt's centre line as installed where it meets S y."""
        st = self.data["station"]
        p0 = self.move([float(st["belt_center_x"]), 0.0, float(st["belt_height"])])
        return _x_at(p0, self.belt["travel"], y)

    def belt_edge_x(self, sign, y) -> float:
        """The x of the belt's near (sign -1) or far (+1) edge as installed where it meets S y."""
        st = self.data["station"]
        cx, h, hx = float(st["belt_center_x"]), float(st["belt_height"]), float(st["belt_width"]) / 2
        return _x_at(self.move([cx + sign * hx, 0.0, h]), self.belt["travel"], y)

    def belt_velocity(self, speed: float, mode: str, parcel_y=None):
        """The belt surface's velocity (S, m/s) at a set speed: running, along the travel at ``speed``; indexing,
        zero while the parcel in the station has its centre (``parcel_y``) strictly inside the indexing zone."""
        v = float(speed)
        if mode not in self.belt["modes"]:
            raise ValueError("mode is running or indexing")
        if mode == "indexing" and parcel_y is not None:
            lo, hi = self.lines["indexing_zone_y"]
            if lo < float(parcel_y) < hi:
                v = 0.0
        return [v * float(t) for t in self.belt["travel"]]

    def quantities(self) -> dict:
        """The functional quantities the twin is judged on, by name (S, metres; as installed: an edge or a face
        across the belt at its part's centre along the travel, the belt's edges where they meet S y = 0)."""
        st = self.data["station"]
        L, W = float(st["visible_half_len"]), float(st["work_window_half"])
        fc, fh = self.structure_box("belt_rail_far")
        nc, nh = self.structure_box("belt_rail_near_up")
        lc, lh = self.structure_box("belt_lip_near_up")
        cx, h = float(st["belt_center_x"]), float(st["belt_height"])
        ends = [self.move([cx, s * L, h])[1] for s in (1.0, -1.0)]
        return {"belt_top_z": self.belt_top, "belt_near_edge_x": self.belt_edge_x(-1.0, 0.0),
                "belt_far_edge_x": self.belt_edge_x(1.0, 0.0),
                "belt_travel": list(self.belt["travel"]), "belt_end_down_y": ends[0], "belt_end_up_y": ends[1],
                "far_rail_inner_x": float(fc[0] - fh[0]), "far_rail_top_z": float(fc[2] + fh[2]),
                "near_guide_inner_x": float(nc[0] + nh[0]), "near_guide_top_z": float(nc[2] + nh[2]),
                "window_y": [-W, W], "lip_inner_x": float(lc[0] + lh[0]), "lip_top_z": float(lc[2] + lh[2]),
                "set_down_y": list(self.lines["set_down_y"]), "indexing_zone_y": list(self.lines["indexing_zone_y"]),
                "scan_y": float(self.lines["scan_y"]), "floor_z": 0.0}


def _camera(name: str, c: dict, inst: dict | None) -> dict:
    R0 = _rot_from_xyaxes(c["drawing"]["xyaxes"])
    p0 = np.asarray(c["drawing"]["pos"], float)
    fovy0 = float(c["fovy_deg"])
    W, H = int(c["size"][0]), int(c["size"][1])
    R, p, fovy = R0.copy(), p0.copy(), fovy0
    if inst:
        R = _rotvec_matrix(inst["d_rotvec_rad"]) @ R0
        p = p0 + np.asarray(inst["d_pos_m"], float)
        fovy = math.degrees(2.0 * math.atan(math.tan(math.radians(fovy0) / 2.0) / float(inst["focal_scale"])))

    def model(Rm, pm, fov):
        f = 0.5 * H / math.tan(math.radians(fov) / 2.0)
        T = np.eye(4)
        T[:3, :3] = Rm @ CV_FROM_MJ
        T[:3, 3] = pm
        return {"width": W, "height": H, "fx": f, "fy": f, "cx": 0.5 * W - 0.5, "cy": 0.5 * H - 0.5,
                "T_S_cam": T.tolist(), "fovy_deg": fov}

    return {"name": name, "size": [W, H], "depth_range_m": list(c["depth_range_m"]),
            "drawing": model(R0, p0, fovy0), "installed": model(R, p, fovy),
            "installed_mj": {"pos": p.tolist(), "xmat": R.tolist(), "fovy_deg": fovy},
            "tolerance": dict(c["tolerance"])}


def station_truth(data: dict, installation: dict | None = None, conveyor: dict | None = None,
                  mount_moves: bool = True) -> StationTruth:
    """The truth of the station from its drawing ``data``, the cameras' ``installation`` ({camera: {"d_pos_m",
    "d_rotvec_rad", "focal_scale"}}; None or {}: the cameras as drawn, tooling only) and the conveyor's placement
    ``conveyor`` ({"d_xyz_m", "d_yaw_deg"}; None: as drawn). ``mount_moves``: the infeed camera's mount moves with
    its camera's installed position error (False: the mount as drawn, a test's twin)."""
    sd = data
    st = sd["station"]
    cv = _conveyor_block(conveyor)
    R, mv, _pivot, _d = conveyor_motion(st, cv)
    turned = not np.allclose(R, np.eye(3), rtol=0.0, atol=0.0)
    inst = dict(installation or {})
    d_inf = (inst.get("infeed") or {}).get("d_pos_m") if mount_moves else None
    boxes, rot = [], {}

    def place(n, c, hs):
        c = [float(v) for v in c]
        if n.startswith("belt_"):
            c = mv(c)
            if turned:
                rot[n] = R.tolist()
        elif n.startswith("infeed_camera") and d_inf is not None and any(float(v) != 0.0 for v in d_inf):
            c = [a + float(b) for a, b in zip(c, d_inf)]
        boxes.append((n, list(c), [float(v) for v in hs]))

    for n, (c, hs) in _rail_boxes(st).items():
        place(n, c, hs)
    for n, (c, hs) in frame_boxes(st).items():
        place(n, c, hs)
    for n, c, hs in sd["hardware_boxes"]:
        place(str(n), c, hs)
    hc = sd["head_camera"]
    boxes.append(("head_camera_body", list(hc["housing"]["centre"]), list(hc["housing"]["half_size"])))
    if hc.get("rod"):
        boxes.append(("head_camera_rod", list(hc["rod"]["centre"]), list(hc["rod"]["half_size"])))
    cx, h, hx, L = float(st["belt_center_x"]), float(st["belt_height"]), float(st["belt_width"]) / 2, \
        float(st["visible_half_len"])
    travel = list(sd["belt"]["travel"]) if not turned else (R @ np.asarray(sd["belt"]["travel"], float)).tolist()
    belt = {"centre": mv([cx, 0.0, h - 0.02]), "half": [hx, L, 0.02], "travel": travel,
            "speed_range_m_s": list(sd["belt"]["speed_range_m_s"]), "modes": list(sd["belt"]["modes"]),
            "friction": float(st["belt_friction"])}
    if turned:
        belt["rot"] = R.tolist()
    ln = sd["lines"]

    def yline(y):
        return float(mv([cx, float(y), h])[1])

    lines = {"set_down_y": [yline(v) for v in ln["set_down_y"]],
             "indexing_zone_y": [yline(v) for v in ln["indexing_zone_y"]],
             "scan_y": yline(ln["scan_y"]), "exit_y": yline(ln["exit_y"])}
    cams = {n: _camera(n, c, inst.get(n)) for n, c in sd["cameras"].items()}
    pub = sd.get("keep_outs_published", [])
    keep = [(str(k["name"]), [float(v) for v in k["centre"]], [float(v) for v in k["half_size"]])
            for k in pub if k.get("kind", "install") == "install"]
    vols = [(str(k["name"]), [float(v) for v in k["centre"]], [float(v) for v in k["half_size"]])
            for k in pub if k.get("kind") == "structure"]
    return StationTruth(data=sd, boxes=boxes, belt=belt, lines=lines, cameras=cams, installation=inst,
                        keep_outs=keep, structure_volumes=vols, conveyor=cv, box_rot=rot, mount_moves=mount_moves)


def drawing_truth(tr: StationTruth) -> StationTruth:
    """The station exactly as its documents state it (the drawing: the conveyor where it is drawn, the infeed
    camera's mount as drawn), the fixed cameras as installed (a twin's cameras are calibrated on the site)."""
    return station_truth(tr.data, tr.installation, None, mount_moves=False)


# ------------------------------------------------------------------------------------------------ the reference twin
def _f(v) -> str:
    return " ".join(repr(float(x)) for x in v)


def _mat_quat(R) -> list:
    import mujoco
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.asarray(R, float).reshape(9))
    return q.tolist()


def _conveyor_xf(conveyor, pivot):
    """(R, apply(point)) of a rigid move of the conveyor: (dx, dy, dz, yaw) about the vertical through ``pivot``."""
    dx, dy, dz, yaw = (float(v) for v in (conveyor or (0.0, 0.0, 0.0, 0.0)))
    c, s = math.cos(yaw), math.sin(yaw)
    R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    pv = np.asarray(pivot, float)

    def apply(p):
        return (R @ (np.asarray(p, float) - pv) + pv + np.array([dx, dy, dz])).tolist()

    return R, apply


def export_true_twin(tr: StationTruth, folder: str, **kw) -> dict:
    """Write the reference twin (``station.xml`` + ``site.json``, see ``true_twin_texts``) into ``folder``.
    Returns {"station.xml": path, "site.json": path}."""
    os.makedirs(folder, exist_ok=True)
    text, site = true_twin_texts(tr, **kw)
    xml = os.path.join(folder, "station.xml")
    with open(xml, "w") as fh:
        fh.write(text)
    sj = os.path.join(folder, "site.json")
    with open(sj, "w") as fh:
        json.dump(site, fh, indent=1)
    return {"station.xml": xml, "site.json": sj}


def true_twin_texts(tr: StationTruth, drop=(), belt_joint=True, extra_geoms="", conveyor=None,
                    camera_turn=None, cameras_as_drawn=False, camera_error=None, line_shift=None,
                    split_boxes=False, replace=None, box_errors=None, belt_error=None, camera_models=None,
                    extra_volumes=False, zone_half_across=None, zone_across_offset=0.0, line_sites_mat=None,
                    line_sites_lift=0.0) -> tuple:
    """Write the reference twin (``station.xml`` + ``site.json`` on the twin contract) of the truth ``tr`` into
    ``folder``: the station as installed (the conveyor's parts turned and placed with it, the infeed camera's mount
    with its camera). For tests of the gate: ``drop`` structure box names left out; ``belt_joint`` False: a belt
    without its slide; ``conveyor`` (dx, dy, dz, yaw): the conveyor (belt, frame, legs, rails, lip, drive, the line
    sites) moved rigidly from where it is installed, about the vertical through its installed centre; ``camera_turn`` {camera: (axis, angle)}: a camera
    turned about its own centre (axis in S); ``cameras_as_drawn``: the cameras at the installation drawing;
    ``camera_error`` {camera: (d_pos, rotvec, focal_scale)}: an error on the installed camera; ``line_shift``
    {site: dy}: a zone or line moved along y; ``split_boxes``: every structure box written as two halves;
    ``replace`` {box name: (centre, half)}: a structure box written elsewhere; ``box_errors`` {box name: (d_centre,
    d_half)}: a structure box written with errors; ``belt_error`` (d_top_z, d_near_x, d_far_x): the belt surface's
    top and edges written with errors; ``camera_models`` {camera: {"T_S_cam", "fx", "fy", "cx", "cy"}}: a camera
    written as that model (the MJCF camera from its pose and its vertical field); ``extra_volumes``: the published
    structure volumes written as solid boxes; ``zone_half_across`` (m): the two zone sites written that wide across
    the belt (half extent; default the belt's half width), ``zone_across_offset`` (m): their centres moved across
    the belt in the conveyor's own frame (the scan line's site too); ``line_sites_mat`` (3 x 3 in S): the zone and
    scan line sites written with that orientation in place of the conveyor's; ``line_sites_lift`` (m): their centres
    lifted that far. Returns (the MJCF text, the site.json object)."""
    st = tr.data["station"]
    cx, h, hx = float(st["belt_center_x"]), float(st["belt_height"]), float(st["belt_width"]) / 2
    # the station as installed (tr), then a test's error ``conveyor`` about the installed conveyor's centre
    _Ri, mv_inst, _pv, d_inst = conveyor_motion(st, tr.conveyor)
    Rc, mv = _conveyor_xf(conveyor, [cx + d_inst[0], d_inst[1], 0.0])
    quats = {}

    def qbox(n):
        if n not in quats:
            quats[n] = _mat_quat(Rc @ tr.rot(n))
        return quats[n]

    R_belt = Rc @ np.asarray(tr.belt.get("rot", np.eye(3)), float)
    qc = _mat_quat(R_belt)
    lines = ['<mujoco model="station_twin">', '  <compiler angle="radian" autolimits="true"/>',
             '  <option timestep="0.002"/>', '  <worldbody>',
             '    <geom name="floor" type="plane" pos="0 0 0" size="4 4 0.1" rgba="0.42 0.45 0.48 1"/>']
    for n, c, hs in tr.boxes:
        if n in drop:
            continue
        if replace and n in replace:
            c, hs = [float(v) for v in replace[n][0]], [float(v) for v in replace[n][1]]
        if box_errors and n in box_errors:
            dc, dh = box_errors[n]
            c = [float(a) + float(b) for a, b in zip(c, dc)]
            hs = [max(1e-4, float(a) + float(b)) for a, b in zip(hs, dh)]
        parts = [(n, c, hs)]
        if split_boxes:
            # two halves along the box's longest own axis (turned with the box)
            k = int(np.argmax(hs))
            ax = tr.rot(n)[:, k]
            parts = []
            for j, sg in enumerate((-1.0, 1.0)):
                h2 = list(hs)
                h2[k] = hs[k] / 2
                c2 = (np.asarray(c, float) + ax * sg * hs[k] / 2).tolist()
                parts.append(("%s_%d" % (n, j), c2, h2))
        for nn, cc, hh in parts:
            if n.startswith("belt_"):
                lines.append('    <geom name="%s" type="box" pos="%s" quat="%s" size="%s" rgba="0.5 0.52 0.55 1"/>'
                             % (nn, _f(mv(cc)), _f(qbox(n)), _f(hh)))
            else:
                lines.append('    <geom name="%s" type="box" pos="%s" size="%s" rgba="0.5 0.52 0.55 1"/>'
                             % (nn, _f(cc), _f(hh)))
    b = tr.belt
    bcen, bhalf = list(b["centre"]), list(b["half"])
    if belt_error:
        # the errors of the top and of the edges across the belt, in the conveyor's own frame
        dz, dn, df = (float(v) for v in belt_error)
        across = R_belt[:, 0]
        bcen = (np.asarray(bcen, float) + across * (df - dn) / 2 + np.array([0.0, 0.0, dz])).tolist()
        bhalf = [bhalf[0] + (df + dn) / 2, bhalf[1], bhalf[2]]
    travel = (Rc @ np.asarray(b["travel"], float)).tolist()
    lines.append('    <body name="belt" pos="0 0 0">')
    if belt_joint:
        lines.append('      <joint name="belt_slide" type="slide" axis="%s" damping="50"/>' % _f(travel))
    lines.append('      <geom name="belt_surface" type="box" pos="%s" quat="%s" size="%s" rgba="0.1 0.1 0.1 1" '
                 'mass="200"/>' % (_f(mv(bcen)), _f(qc), _f(bhalf)))
    lines.append('    </body>')
    # the zones and the scan line as the drawing marks them on the conveyor, then placed with it
    dl = tr.data["lines"]
    sd0, sd1 = dl["set_down_y"]
    iz0, iz1 = dl["indexing_zone_y"]
    for nm, cy, hy in (("setdown_zone", (sd0 + sd1) / 2, (sd1 - sd0) / 2), ("indexing_zone", (iz0 + iz1) / 2,
                                                                            (iz1 - iz0) / 2),
                       ("scan_line", float(dl["scan_y"]), 0.001)):
        cy = cy + float((line_shift or {}).get(nm, 0.0))
        zone = nm != "scan_line"
        wx = float(zone_half_across) if (zone and zone_half_across is not None) else hx
        ox = float(zone_across_offset)
        qs = qc if line_sites_mat is None else _mat_quat(np.asarray(line_sites_mat, float))
        sp = mv(mv_inst([cx + ox, cy, h]))
        if line_sites_lift:
            sp = [sp[0], sp[1], sp[2] + float(line_sites_lift)]
        lines.append('    <site name="%s" type="box" pos="%s" quat="%s" size="%s"/>' % (nm, _f(sp), _f(qs),
                                                                                       _f([wx, hy, 0.001])))
    models = {}
    for n in ("infeed", "head"):
        cam = tr.cameras[n]
        src = cam["drawing"] if cameras_as_drawn else cam["installed"]
        T = np.asarray(src["T_S_cam"], float)
        Rcv, pos = T[:3, :3], T[:3, 3]
        fx, fy = src["fx"], src["fy"]
        fovy = float(src["fovy_deg"])
        if camera_turn and n in camera_turn:
            ax, ang = camera_turn[n]
            Rcv = _rotvec_matrix(np.asarray(ax, float) / np.linalg.norm(ax) * float(ang)) @ Rcv
        if camera_models and n in camera_models:
            cm = camera_models[n]
            T = np.asarray(cm["T_S_cam"], float)
            Rcv, pos = T[:3, :3], T[:3, 3]
            fx, fy = float(cm["fx"]), float(cm["fy"])
            fovy = math.degrees(2.0 * math.atan(0.5 * cam["size"][1] / fy))
            src = dict(src, cx=float(cm["cx"]), cy=float(cm["cy"]))
        if camera_error and n in camera_error:
            dpos, rv, fsc = camera_error[n]
            Rcv = _rotvec_matrix(rv) @ Rcv
            pos = pos + np.asarray(dpos, float)
            fx, fy = fx * float(fsc), fy * float(fsc)
            fovy = math.degrees(2.0 * math.atan(0.5 * cam["size"][1] / fy))
        Rmj = Rcv @ CV_FROM_MJ
        W, H = cam["size"]
        lines.append('    <camera name="%s" mode="fixed" pos="%s" quat="%s" fovy="%s" resolution="%d %d"/>'
                     % (n, _f(pos), _f(_mat_quat(Rmj)), repr(fovy), W, H))
        Tn = np.eye(4)
        Tn[:3, :3], Tn[:3, 3] = Rcv, pos
        models[n] = {"width": W, "height": H, "fx": fx, "fy": fy, "cx": src["cx"], "cy": src["cy"],
                     "T_S_cam": Tn.tolist()}
    if extra_volumes:
        for n, c, hs in tr.structure_volumes:
            lines.append('    <geom name="vol_%s" type="box" pos="%s" size="%s" rgba="0.6 0.3 0.3 0.4"/>'
                         % (n, _f(c), _f(hs)))
    if extra_geoms:
        lines.append(extra_geoms)
    lines.append('  </worldbody>')
    if belt_joint:
        lines.append('  <actuator>')
        lines.append('    <velocity name="belt_drive" joint="belt_slide" kv="5000" ctrlrange="-1 1" '
                     'forcerange="-2000 2000"/>')
        lines.append('  </actuator>')
    lines.append('</mujoco>')
    site = {"format": "mstwin-site/1", "travel_direction": [float(v) for v in travel], "cameras": models}
    return "\n".join(lines) + "\n", site
