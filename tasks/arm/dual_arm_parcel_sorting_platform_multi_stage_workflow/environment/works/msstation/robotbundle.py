"""The station's robot: the as-built robot bundle of the works (``robot.xml`` + ``robot.json`` + the drive file),
installed at the station on a riser at its mount.

A robot bundle is a directory:

    robot.xml    MJCF of the robot as built, its base unit at the robot frame R; exactly one body at the world level
                 (the base unit's subtree root); meshes relative to the file
    robot.json   the descriptor (format ``ms-robot/2``, keys below)
    <drive>      the drive bank's file (``robot.json["drive"]``): the as-built drive of every joint

The station never finds a robot part by a name pattern: every class it uses (left arm, right arm, base; pads;
drives; camera sites) comes from the descriptor, and a robot part the descriptor does not account for is an error at
load. A missing key, a key of the wrong type and a non-finite number are errors at load (``BundleError``); nothing
has a default.

Descriptor keys (SI units; angles in rad unless a key ends in ``_deg``):

    format            "ms-robot/2"
    mount             {"xyz": [x, y, z], "yaw_deg": psi, "riser_m": h}   the pose of R in the station frame S and the
                      height of the riser the station puts under the base unit (a box from the floor to h over the
                      base unit's footprint)
    base              {"subtree_root": body, "footprint": {"x": [lo, hi], "y": [lo, hi], "z": z_low}}   the
                      base unit's root body (the one world-level body) and its footprint: a rectangle in R, z = the
                      base unit's lowest point in R (the kit's ``base_footprint``, copied unchanged; other keys of the
                      footprint are not read)
    joint_order       [joint, ...] the left arm's joints then the right arm's, each base to tip
    joints            {joint: JOINT}
    arms              {"left": ARM, "right": ARM}
    links             [LINK, ...] the robot's links (index, arm, joint, parent, root, bodies); kept for the records
    drive             the drive bank's file name in the bundle (a plain file name)
    protective_hold   {"kp_frac": a, "kd_frac": b}   the gains a module holds with during a protective stop and at
                      park, as fractions of its frame format's kp and kd ranges (0 < a, b <= 1)
    public            {...} what ``describe()`` may repeat to the program (may be empty)

    JOINT = {"actuator": actuator,            the joint's drive actuator (gear 1, no dynamics, fixed gain, affine bias:
                                              the drive bank writes its bias every physics step)
             "module": designation,           the joint module of the catalogue
             "peak_torque_Nm": t, "rated_torque_Nm": t, "no_load_speed_rad_s": w,
             "registers": {"p", "v", "t", "kp", "kd": [lo, hi]},   the frame format's ranges (kp, kd from 0)
             "bits": {"p", "v", "t", "kp", "kd"},          the frame format's code widths
             "sense": +1 | -1,                the module's sense against the joint
             "park_rad": q}                   the joint's park angle (joint coordinates)

    ARM = {"subtree_root": body,              the body under which the whole arm hangs (below the base root)
           "joints": [joint, ...],            5 to 7 hinge joints, base to tip, each limited
           "tool_site": site,                 the end effector's reference point (+z out of the palm)
           "camera": site,                    the wrist camera's mounting site (the station's wrist camera looks along
                                              the site's -z, image x along the site's x, image up along its y)
           "end_effector": EE}

    EE = {"actuator": actuator or null,       the end effector's drive (its control, ``ctrl_open`` .. ``ctrl_closed``);
                                              null: an end effector without fingers (no pads, nothing to command)
          "ctrl_open": c, "ctrl_closed": c,
          "pad_geoms": [geom, ...],           the contact pads (their contacts with a parcel are its grip)
          "opening": {"kind": "pad_distance" | "none",  how the opening is read: the smallest gap between a pair's
                      "pairs": [[geom, geom], ...],     pads, along axis i of the body (box pads) when "body" and
                      "body": body, "axis": i}          "axis" are given, else their geometric gap (the station
                                                        reads its pairs of two tip pads: server.tip_pad_pairs);
                                                        a key "free_m" is not read (the station reads every hand's
                                                        opening itself; the cell's log names the key)
          "collision_geoms": {"palm": [geom, ...], "fingers": {finger: [geom, ...]}, ...}
                                              the hand's collision geoms (the palm's pieces and each finger body's
                                              pieces; other keys are not read): required with an actuator, optional
                                              without; every name a colliding geom of the arm's end effector}

Every arm joint is driven by the works' drive bank (``drives.BankDrives``): frames in the module's own sense and zero,
clipped to the frame format's ranges and coded, the speed-torque envelope, the thermal estimate and the overspeed
limit.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

import mujoco
import numpy as np

__all__ = ["FORMAT", "ARM_KEYS", "BundleError", "RobotInfo", "ArmInfo", "load_bundle", "robot_spec",
           "RobotBinding", "bind", "body_subtree", "REGISTER_FIELDS", "FRAME_FIELDS", "WRIST_CAMERA_NAME",
           "RISER_RANGE_M", "mount_matrix", "bundle_digest", "ignored_opening_keys"]

FORMAT = "ms-robot/2"
ARM_KEYS = ("left", "right")
REGISTER_FIELDS = ("p", "v", "kp", "kd", "tau")
FRAME_FIELDS = ("p", "v", "t", "kp", "kd")           # the drive file's names (t = the wire's tau)
MIN_JOINTS, MAX_JOINTS = 5, 7
RISER_RANGE_M = (0.0, 1.30)
WRIST_CAMERA_NAME = {"left": "station_wrist_left", "right": "station_wrist_right"}


class BundleError(ValueError):
    """The robot bundle cannot be installed (its descriptor, its model or its park posture)."""


@dataclass(frozen=True)
class ArmInfo:
    key: str
    root: str
    joints: tuple
    actuators: tuple
    modules: tuple
    park: tuple
    tool_site: str
    camera: dict
    ee: dict


@dataclass(frozen=True)
class RobotInfo:
    directory: str
    xml: str
    descriptor: dict
    base_root: str
    arms: dict
    mount: dict
    base_footprint: dict
    public: dict = field(default_factory=dict)
    drive_json: dict | None = None
    protective_hold: dict | None = None
    drives_factory: object = None

    @property
    def joint_names(self) -> tuple:
        return tuple(j for k in ARM_KEYS for j in self.arms[k].joints)

    @property
    def n_joints(self) -> int:
        return len(self.joint_names)

    @property
    def park(self) -> np.ndarray:
        return np.array([v for k in ARM_KEYS for v in self.arms[k].park], float)

    @property
    def mount_xyz(self) -> tuple:
        return tuple(float(v) for v in self.mount["xyz"])

    @property
    def mount_yaw(self) -> float:
        return math.radians(float(self.mount["yaw_deg"]))

    @property
    def riser_height(self) -> float:
        return float(self.mount["riser_m"])

    def footprint_corners_S(self) -> np.ndarray:
        """The base unit's footprint rectangle in the station frame (4 x 2: x, y), the riser's outline."""
        fp = self.base_footprint
        c = np.array([[fp["x"][0], fp["y"][0]], [fp["x"][1], fp["y"][0]], [fp["x"][1], fp["y"][1]],
                      [fp["x"][0], fp["y"][1]]], float)
        R = mount_matrix(self.mount)
        return c @ R[:2, :2].T + np.asarray(self.mount["xyz"][:2], float)


def mount_matrix(mount: dict) -> np.ndarray:
    """The rotation of R in S (a yaw about z)."""
    a = math.radians(float(mount["yaw_deg"]))
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


# ------------------------------------------------------------------------------------------------ the descriptor
def _req(d, key, where, kind=None):
    if not isinstance(d, dict) or key not in d:
        raise BundleError("robot.json: %s needs %r" % (where, key))
    v = d[key]
    if kind is not None and (not isinstance(v, kind) or (kind is not bool and isinstance(v, bool))):
        raise BundleError("robot.json: %s.%s has the wrong type" % (where, key))
    return v


def _num(v, where, lo=None, hi=None, positive=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise BundleError("robot.json: %s must be a finite number" % where)
    x = float(v)
    if positive and not x > 0:
        raise BundleError("robot.json: %s must be positive" % where)
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise BundleError("robot.json: %s must lie in [%s, %s]" % (where, lo, hi))
    return x


def _nums(v, n, where):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise BundleError("robot.json: %s must be %d numbers" % (where, n))
    return [_num(x, where) for x in v]


def _name(v, where):
    if not isinstance(v, str) or not v:
        raise BundleError("robot.json: %s must be a name" % where)
    return v


def _range(v, where):
    lo, hi = _nums(v, 2, where)
    if not lo < hi:
        raise BundleError("robot.json: %s must be [lo, hi] with lo < hi" % where)
    return [lo, hi]


def _joint(jj, j):
    w = "joints.%s" % j
    act = _name(_req(jj, "actuator", w), w + ".actuator")
    mod = _name(_req(jj, "module", w), w + ".module")
    peak = _num(_req(jj, "peak_torque_Nm", w), w + ".peak_torque_Nm", positive=True)
    rated = _num(_req(jj, "rated_torque_Nm", w), w + ".rated_torque_Nm", positive=True)
    if rated > peak:
        raise BundleError("robot.json: %s.rated_torque_Nm exceeds its peak" % w)
    speed = _num(_req(jj, "no_load_speed_rad_s", w), w + ".no_load_speed_rad_s", positive=True)
    rg = _req(jj, "registers", w, dict)
    fb = _req(jj, "bits", w, dict)
    ranges, bits = {}, {}
    for f in FRAME_FIELDS:
        lo, hi = _range(_req(rg, f, w + ".registers"), "%s.registers.%s" % (w, f))
        if f in ("kp", "kd") and lo != 0.0:
            raise BundleError("robot.json: %s.registers.%s must start at 0" % (w, f))
        ranges[f] = (lo, hi)
        b = _req(fb, f, w + ".bits")
        if isinstance(b, bool) or not isinstance(b, int) or not 2 <= b <= 32:
            raise BundleError("robot.json: %s.bits.%s must be a whole number 2 .. 32" % (w, f))
        bits[f] = int(b)
    sense = _req(jj, "sense", w)
    if isinstance(sense, bool) or sense not in (1, -1):
        raise BundleError("robot.json: %s.sense must be +1 or -1" % w)
    park = _num(_req(jj, "park_rad", w), w + ".park_rad")
    wire = {"p": "p", "v": "v", "kp": "kp", "kd": "kd", "tau": "t"}
    return {"name": mod, "actuator": act, "torque_limit_Nm": peak, "rated_torque_Nm": rated,
            "speed_limit_rad_s": speed, "registers": {f: ranges[wire[f]] for f in REGISTER_FIELDS},
            "bits": {f: bits[wire[f]] for f in REGISTER_FIELDS}, "sense": int(sense), "park_rad": park}


def _hand_geoms(cg, w):
    """The hand's collision geoms of a bundle from ``collision_geoms``: the palm's pieces and every finger body's
    pieces (``palm`` [geom, ...], ``fingers`` {finger: [geom, ...]}; other keys of the record are not read)."""
    w = w + ".collision_geoms"
    palm = _req(cg, "palm", w, list)
    fingers = _req(cg, "fingers", w, dict)
    out = [_name(g, w + ".palm[]") for g in palm]
    for f in sorted(fingers):
        v = fingers[f]
        if not isinstance(v, list):
            raise BundleError("robot.json: %s.fingers.%s must list geoms" % (w, f))
        out += [_name(g, "%s.fingers.%s[]" % (w, f)) for g in v]
    if len(set(out)) != len(out):
        raise BundleError("robot.json: %s names a geom twice" % w)
    return out


def _end_effector(ee, k):
    w = "arms.%s.end_effector" % k
    act = _req(ee, "actuator", w)
    c0 = _num(_req(ee, "ctrl_open", w), w + ".ctrl_open")
    c1 = _num(_req(ee, "ctrl_closed", w), w + ".ctrl_closed")
    pads = _req(ee, "pad_geoms", w, list)
    pads = [_name(p, w + ".pad_geoms[]") for p in pads]
    op = _req(ee, "opening", w, dict)
    kind = _req(op, "kind", w + ".opening")
    pairs = _req(op, "pairs", w + ".opening", list)
    if act is None:
        if pads or pairs or kind != "none":
            raise BundleError("robot.json: %s: an end effector without an actuator has no pads (opening kind none)"
                              % w)
        cg = ee.get("collision_geoms")
        return {"actuator": None, "ctrl": [c0, c1], "pads": [], "opening": {"pairs": []},
                "hand_geoms": _hand_geoms(cg, w) if isinstance(cg, dict) else []}
    _name(act, w + ".actuator")
    if c0 == c1:
        raise BundleError("robot.json: %s: ctrl_open and ctrl_closed must differ" % w)
    if not pads:
        raise BundleError("robot.json: %s.pad_geoms must name at least one geom" % w)
    if kind != "pad_distance" or not pairs or not all(
            isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p) for p in pairs):
        raise BundleError("robot.json: %s.opening must be of kind pad_distance with pairs of pad geoms" % w)
    opening = {"pairs": [list(p) for p in pairs]}
    if "body" in op or "axis" in op:
        opening["body"] = _name(_req(op, "body", w + ".opening"), w + ".opening.body")
        ax = _req(op, "axis", w + ".opening")
        if isinstance(ax, bool) or ax not in (0, 1, 2):
            raise BundleError("robot.json: %s.opening.axis must be 0, 1 or 2" % w)
        opening["axis"] = int(ax)
    out = {"actuator": act, "ctrl": [c0, c1], "pads": pads, "opening": opening,
           "hand_geoms": _hand_geoms(_req(ee, "collision_geoms", w, dict), w)}
    if "free_m" in op:
        out["free_m_ignored"] = True          # the station reads the opening itself (server.measure_free_openings)
    return out


def ignored_opening_keys(info) -> list:
    """The bundle's keys of an opening table the station does not read (``opening.free_m`` of robot.json, or a
    descriptor's ``free_opening_m``): [where]. The station reads every hand's opening itself; the cell writes one line
    per key in its log."""
    out = []
    for k in ARM_KEYS:
        ee = info.arms[k].ee or {}
        if ee.get("free_m_ignored"):
            out.append("arms.%s.end_effector.opening.free_m" % k)
        if "free_opening_m" in ee:
            out.append("arms.%s.end_effector.free_opening_m" % k)
    return out


def read_descriptor(directory: str) -> dict:
    p = os.path.join(directory, "robot.json")
    try:
        with open(p, encoding="utf-8") as fh:
            desc = json.load(fh, parse_constant=_no_constant)
    except (OSError, ValueError) as e:
        raise BundleError("robot.json is not readable JSON: %s" % e)
    if not isinstance(desc, dict) or desc.get("format") != FORMAT:
        raise BundleError("robot.json: format must be %r" % FORMAT)
    return desc


def _no_constant(name):
    raise ValueError("%s is not a JSON number" % name)


_DIGESTS = {}


def bundle_digest(directory: str) -> str:
    """sha256 over the lines "<relative path>\0<sha256 of the file>\n" of every regular file of a bundle's folder in
    sorted order (folders named __pycache__ left out; a file this process may not read stands by its size and
    modification time): what a result measured on a bundle is kept under. The files are read
    again whenever any file's name, size, modification time or inode differs from the last reading in this process."""
    import hashlib
    import stat
    d = os.path.abspath(str(directory))
    files = []
    for dp, dns, fns in os.walk(d):
        dns[:] = sorted(x for x in dns if x != "__pycache__")
        for f in sorted(fns):
            q = os.path.join(dp, f)
            try:
                st = os.stat(q)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):             # regular files only (never a pipe or a device opened)
                continue
            files.append((os.path.relpath(q, d), st.st_size, st.st_mtime_ns, st.st_ino))
    files.sort()
    seen = tuple(files)
    got = _DIGESTS.get(d)
    if got is not None and got[0] == seen:
        return got[1]
    lines = []
    for rel, n, t, _i in files:
        h = hashlib.sha256()
        try:
            with open(os.path.join(d, rel), "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            dig = h.hexdigest()
        except OSError:                                   # a file this process may not read: its size and time
            dig = "unreadable:%d:%d" % (n, t)
        lines.append("%s\0%s\n" % (rel, dig))
    out = hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
    _DIGESTS[d] = (seen, out)
    return out


def load_bundle(directory: str) -> RobotInfo:
    """Read and check a bundle's descriptor and its drive file (the model is checked when it is bound, ``bind``)."""
    d = os.path.abspath(str(directory))
    xml = os.path.join(d, "robot.xml")
    if not os.path.isfile(xml) or not os.path.isfile(os.path.join(d, "robot.json")):
        raise BundleError("a robot bundle holds robot.xml and robot.json")
    desc = read_descriptor(d)
    # mount and base
    mt = _req(desc, "mount", "robot.json")
    if not isinstance(mt, dict):
        raise BundleError("robot.json: the bundle states no mount (the design's mount pose)")
    mount = {"xyz": _nums(_req(mt, "xyz", "mount"), 3, "mount.xyz"),
             "yaw_deg": _num(_req(mt, "yaw_deg", "mount"), "mount.yaw_deg", -360.0, 360.0),
             "riser_m": _num(_req(mt, "riser_m", "mount"), "mount.riser_m")}
    base = _req(desc, "base", "robot.json", dict)
    base_root = _name(_req(base, "subtree_root", "base"), "base.subtree_root")
    fp = _req(base, "footprint", "base", dict)
    footprint = {"x": _range(_req(fp, "x", "base.footprint"), "base.footprint.x"),
                 "y": _range(_req(fp, "y", "base.footprint"), "base.footprint.y"),
                 "z": _num(_req(fp, "z", "base.footprint"), "base.footprint.z")}
    # joints
    order = _req(desc, "joint_order", "robot.json", list)
    order = [_name(j, "joint_order[]") for j in order]
    if len(set(order)) != len(order):
        raise BundleError("robot.json: a joint is listed twice in joint_order")
    jt = _req(desc, "joints", "robot.json", dict)
    if set(jt) != set(order):
        raise BundleError("robot.json: joints must describe exactly the joints of joint_order")
    mods = {j: _joint(_req(jt, j, "joints", dict), j) for j in order}
    acts = [mods[j]["actuator"] for j in order]
    if len(set(acts)) != len(acts):
        raise BundleError("robot.json: two joints name the same actuator")
    # arms
    arms_d = _req(desc, "arms", "robot.json", dict)
    if set(arms_d) != set(ARM_KEYS):
        raise BundleError("robot.json: arms must be exactly left and right")
    arms = {}
    for k in ARM_KEYS:
        a = _req(arms_d, k, "arms", dict)
        w = "arms.%s" % k
        js = [_name(j, w + ".joints[]") for j in _req(a, "joints", w, list)]
        if not MIN_JOINTS <= len(js) <= MAX_JOINTS:
            raise BundleError("robot.json: %s has %d joints (%d to %d)" % (w, len(js), MIN_JOINTS, MAX_JOINTS))
        cam = _name(_req(a, "camera", w), w + ".camera")
        ee = _end_effector(_req(a, "end_effector", w, dict), k)
        arms[k] = ArmInfo(key=k, root=_name(_req(a, "subtree_root", w), w + ".subtree_root"), joints=tuple(js),
                          actuators=tuple(mods[j]["actuator"] for j in js),
                          modules=tuple(mods[j] for j in js), park=tuple(mods[j]["park_rad"] for j in js),
                          tool_site=_name(_req(a, "tool_site", w), w + ".tool_site"),
                          camera={"site": cam, "name": WRIST_CAMERA_NAME[k]}, ee=ee)
    if list(arms["left"].joints) + list(arms["right"].joints) != order:
        raise BundleError("robot.json: joint_order must be the left arm's joints then the right arm's")
    if not isinstance(_req(desc, "links", "robot.json"), list) or not desc["links"]:
        raise BundleError("robot.json: links must list the robot's links")
    drive = _name(_req(desc, "drive", "robot.json"), "drive")
    if os.path.basename(drive) != drive or drive in (".", ".."):
        raise BundleError("robot.json: drive must be a plain file name in the bundle")
    ph = _req(desc, "protective_hold", "robot.json", dict)
    hold = {f: _num(_req(ph, f + "_frac", "protective_hold"), "protective_hold.%s_frac" % f, 0.0, 1.0,
                    positive=True) for f in ("kp", "kd")}
    public = _req(desc, "public", "robot.json", dict)
    try:
        with open(os.path.join(d, drive), encoding="utf-8") as fh:
            dj = json.load(fh, parse_constant=_no_constant)
    except (OSError, ValueError) as e:
        raise BundleError("the drive file %s is not readable JSON: %s" % (drive, e))
    if not isinstance(dj, dict) or not isinstance(dj.get("joints"), dict) or set(dj["joints"]) != set(order):
        raise BundleError("the drive file must describe exactly the joints of joint_order")
    return RobotInfo(directory=d, xml=xml, descriptor=desc, base_root=base_root, arms=arms, mount=mount,
                     base_footprint=footprint, public=json.loads(json.dumps(public)), drive_json=dj,
                     protective_hold=hold)


# ------------------------------------------------------------------------------------------------ the model
def _quat_mul(a, b):
    out = np.zeros(4)
    mujoco.mju_mulQuat(out, np.asarray(a, float), np.asarray(b, float))
    return out


def robot_spec(info: RobotInfo) -> tuple:
    """The robot's MjSpec, its base placed at the mount (R in the station frame), with the station's wrist cameras
    at the bundle's camera sites. Returns (spec, robot names): robot names = {"body", "geom", "joint", "actuator",
    "site", "camera"} -> the set of names of robot.xml's elements (the station's parts are added to the same spec
    afterwards). Keyframes, lights, sensors and cameras of robot.xml are dropped (the station owns its lights, its
    options, its sensors and its cameras)."""
    try:
        spec = mujoco.MjSpec.from_file(info.xml)
    except Exception as e:  # noqa: BLE001 - the bundle's own failure
        raise BundleError("robot.xml does not load: %s" % e)
    for kind in ("keys", "lights", "sensors", "cameras"):
        for x in list(getattr(spec, kind)):
            spec.delete(x)
    world = spec.worldbody
    top = [b for b in spec.bodies if b.parent is not None and b.parent.name == world.name and b.name != world.name]
    if len(top) != 1 or top[0].name != info.base_root:
        raise BundleError("robot.xml must hold exactly one world-level body, the base root %r (has %s)"
                          % (info.base_root, [b.name for b in top]))
    for kind in ("geoms", "sites", "frames"):
        if list(getattr(world, kind)):
            raise BundleError("robot.xml: world-level %s are not part of a robot" % kind)
    base = top[0]
    if base.first_joint() is not None:
        raise BundleError("robot.xml: the base unit is fixed (its root body has a joint)")
    R = mount_matrix(info.mount)
    qm = np.zeros(4)
    mujoco.mju_mat2Quat(qm, R.reshape(-1))
    p0 = np.asarray(base.pos, float)
    if info.mount_yaw != 0.0:
        base.pos = (R @ p0 + np.asarray(info.mount_xyz)).tolist()
        base.quat = _quat_mul(qm, np.asarray(base.quat, float)).tolist()
    elif any(info.mount_xyz):
        base.pos = (p0 + np.asarray(info.mount_xyz)).tolist()
    names = {"body": {b.name for b in spec.bodies if b.name != world.name},
             "geom": {g.name for g in spec.geoms}, "joint": {j.name for j in spec.joints},
             "actuator": {a.name for a in spec.actuators}, "site": {s.name for s in spec.sites},
             "camera": set()}
    for k in ARM_KEYS:
        cam = info.arms[k].camera
        site = spec.site(cam["site"])
        if site is None:
            raise BundleError("robot.json names camera site %r, which robot.xml does not have" % cam["site"])
        if any(cam["name"] in v for v in names.values()):
            raise BundleError("robot.xml uses the station's camera name %r" % cam["name"])
        body = site.parent
        c = body.add_camera(name=cam["name"], pos=[float(v) for v in site.pos], quat=[float(v) for v in site.quat])
        c.alt.type = site.alt.type
        for f in ("axisangle", "xyaxes", "zaxis", "euler"):
            setattr(c.alt, f, np.array(getattr(site.alt, f), float).tolist())
    return spec, names


def body_subtree(m: mujoco.MjModel, root: int) -> np.ndarray:
    """Boolean mask over the bodies: True for ``root`` and its descendants."""
    out = np.zeros(m.nbody, bool)
    for b in range(m.nbody):
        x = b
        while x > 0:
            if x == root:
                out[b] = True
                break
            x = int(m.body_parentid[x])
    return out


@dataclass
class RobotBinding:
    """The robot as bound to a compiled station model (ids, classes, limits)."""
    info: RobotInfo
    joint_names: tuple
    arm_slices: dict                 # arm key -> slice into the joint vector
    jid: np.ndarray
    aid: np.ndarray
    qadr: np.ndarray
    dadr: np.ndarray
    p_lo: np.ndarray                 # the position register range (command coordinates)
    p_hi: np.ndarray
    reg_lo: dict                     # field -> per joint low bound of the register
    reg_hi: dict
    bits: dict                       # field -> per joint bits the station codes (0: the drive codes it)
    torque_limit: np.ndarray
    ee_aid: np.ndarray               # (2,) left, right
    ee_ctrl: np.ndarray              # (2, 2) [open, closed]
    tool_sid: dict                   # arm key -> site id
    camera_names: dict               # arm key -> the station's wrist camera in the model
    robot_body: np.ndarray           # bool over bodies
    side_of_body: np.ndarray         # int over bodies: 0 not robot, 1 left, 2 right, 3 base
    pad_geoms: dict                  # arm key -> tuple of geom ids
    opening: dict                    # arm key -> {"body": id or -1, "axis": i or -1, "pairs": [(g, g)]}
    free_opening: dict               # arm key -> (commands, openings) or None
    max_opening: dict                # arm key -> float
    hand_geoms: dict = field(default_factory=dict)   # arm key -> tuple of the hand's collision geom ids (robot.json)
    ee_joints: dict = field(default_factory=dict)    # arm key -> tuple of joint ids inside the end effector


def _id(m, kind, name, what):
    i = mujoco.mj_name2id(m, kind, name)
    if i < 0:
        raise BundleError("robot.json names %s %r, which robot.xml does not have" % (what, name))
    return i


def bind(m: mujoco.MjModel, info: RobotInfo, names: dict, station_codes=False) -> RobotBinding:
    """Bind the bundle to the compiled station model and check that the descriptor accounts for every robot part:
    every body of robot.xml lies in the base root's subtree; the arm roots are disjoint subtrees inside it; every
    joint of robot.xml is an arm joint or lies in an arm's subtree after its last arm joint (its end effector);
    every actuator of robot.xml is an arm actuator or an end effector's. ``station_codes``: the station codes the
    frames' registers itself (a drive that does not code them)."""
    O = mujoco.mjtObj
    base = _id(m, O.mjOBJ_BODY, info.base_root, "body")
    robot_body = body_subtree(m, base)
    for n in names["body"]:
        b = mujoco.mj_name2id(m, O.mjOBJ_BODY, n)
        if b < 0 or not robot_body[b]:
            raise BundleError("robot.xml body %r is outside the base root's subtree" % n)
    if int(robot_body.sum()) != len(names["body"]):
        raise BundleError("robot.xml has unnamed bodies: every robot body needs a name")
    side = np.zeros(m.nbody, np.int8)
    side[robot_body] = 3
    arm_mask = {}
    for i, k in enumerate(ARM_KEYS):
        a = info.arms[k]
        r = _id(m, O.mjOBJ_BODY, a.root, "body")
        if not robot_body[r] or r == base:
            raise BundleError("arm %s root %r must be a body below the base root" % (k, a.root))
        mask = body_subtree(m, r)
        if (side[mask] != 3).any():
            raise BundleError("the arms' subtrees overlap")
        side[mask] = i + 1
        arm_mask[k] = mask
    jn, jid, aid, sl = [], [], [], {}
    for k in ARM_KEYS:
        a = info.arms[k]
        s0 = len(jn)
        prev_body = None
        for j, an in zip(a.joints, a.actuators):
            ji = _id(m, O.mjOBJ_JOINT, j, "joint")
            if int(m.jnt_type[ji]) != int(mujoco.mjtJoint.mjJNT_HINGE):
                raise BundleError("arm joint %r must be a hinge" % j)
            if not int(m.jnt_limited[ji]):
                raise BundleError("arm joint %r must be limited" % j)
            b = int(m.jnt_bodyid[ji])
            if not arm_mask[k][b]:
                raise BundleError("arm joint %r is not in the %s arm's subtree" % (j, k))
            if prev_body is not None and not body_subtree(m, prev_body)[b]:
                raise BundleError("the %s arm's joints are not in base-to-tip order (%r)" % (k, j))
            prev_body = b
            ai = _id(m, O.mjOBJ_ACTUATOR, an, "actuator")
            if int(m.actuator_trntype[ai]) != int(mujoco.mjtTrn.mjTRN_JOINT) or int(m.actuator_trnid[ai, 0]) != ji:
                raise BundleError("actuator %r must drive joint %r" % (an, j))
            if abs(float(m.actuator_gear[ai, 0]) - 1.0) > 1e-12 or int(m.actuator_dyntype[ai]) != 0 or \
                    int(m.actuator_gaintype[ai]) != int(mujoco.mjtGain.mjGAIN_FIXED) or \
                    int(m.actuator_biastype[ai]) != int(mujoco.mjtBias.mjBIAS_AFFINE):
                raise BundleError("actuator %r must be a gear-1 drive with fixed gain and affine bias" % an)
            jn.append(j)
            jid.append(ji)
            aid.append(ai)
        sl[k] = slice(s0, len(jn))
    jid = np.array(jid, int)
    aid = np.array(aid, int)
    arm_set = set(int(x) for x in jid)
    last_body = {k: int(m.jnt_bodyid[jid[sl[k]][-1]]) for k in ARM_KEYS}
    ee_joint_ok = {k: body_subtree(m, last_body[k]) for k in ARM_KEYS}
    for n in names["joint"]:
        ji = mujoco.mj_name2id(m, O.mjOBJ_JOINT, n)
        if ji in arm_set:
            continue
        b = int(m.jnt_bodyid[ji])
        if not any(ee_joint_ok[k][b] and b != last_body[k] for k in ARM_KEYS):
            raise BundleError("robot.xml joint %r is neither an arm joint nor inside an end effector" % n)
        if int(m.jnt_type[ji]) == int(mujoco.mjtJoint.mjJNT_FREE):
            raise BundleError("robot.xml joint %r is a free joint" % n)
    ee_aid, ee_ctrl = [], []
    for k in ARM_KEYS:
        e = info.arms[k].ee
        if e.get("actuator") is None:
            ee_aid.append(-1)
            ee_ctrl.append([float(v) for v in e["ctrl"]])
            continue
        ai = _id(m, O.mjOBJ_ACTUATOR, e["actuator"], "actuator")
        if ai in set(int(x) for x in aid):
            raise BundleError("the %s end effector's actuator is an arm joint's" % k)
        tid = int(m.actuator_trnid[ai, 0])
        ok_t = False
        if int(m.actuator_trntype[ai]) == int(mujoco.mjtTrn.mjTRN_JOINT) and tid >= 0:
            ok_t = bool(ee_joint_ok[k][int(m.jnt_bodyid[tid])]) and tid not in arm_set
        elif int(m.actuator_trntype[ai]) == int(mujoco.mjtTrn.mjTRN_TENDON):
            ok_t = True
        if not ok_t:
            raise BundleError("the %s end effector's actuator must move a joint of its end effector" % k)
        ee_aid.append(ai)
        ee_ctrl.append([float(v) for v in e["ctrl"]])
    listed = set(int(a) for a in aid) | set(a for a in ee_aid if a >= 0)
    for n in names["actuator"]:
        if mujoco.mj_name2id(m, O.mjOBJ_ACTUATOR, n) not in listed:
            raise BundleError("robot.xml actuator %r is not in the descriptor" % n)
    if len(names["actuator"]) != len(listed):
        raise BundleError("robot.xml has unnamed or unlisted actuators")
    # registers and limits
    regs = {f: ([], []) for f in REGISTER_FIELDS}
    bits = {f: [] for f in REGISTER_FIELDS}
    tl = []
    for k in ARM_KEYS:
        for mod in info.arms[k].modules:
            for f in REGISTER_FIELDS:
                regs[f][0].append(mod["registers"][f][0])
                regs[f][1].append(mod["registers"][f][1])
                bits[f].append(int(mod["bits"].get(f, 0)) if station_codes else 0)
            tl.append(mod["torque_limit_Nm"])
    tl = np.array(tl, float)
    reg_lo = {f: np.array(regs[f][0], float) for f in REGISTER_FIELDS}
    reg_hi = {f: np.array(regs[f][1], float) for f in REGISTER_FIELDS}
    tool, cams, pads, opening, free, maxw, hands, eej = {}, {}, {}, {}, {}, {}, {}, {}
    for i, k in enumerate(ARM_KEYS):
        a = info.arms[k]
        hg = []
        for g in a.ee.get("hand_geoms") or []:
            gi = _id(m, O.mjOBJ_GEOM, g, "geom")
            b = int(m.geom_bodyid[gi])
            if not (ee_joint_ok[k][b]):
                raise BundleError("hand geom %r is not on the %s arm's end effector" % (g, k))
            if not (m.geom_contype[gi] or m.geom_conaffinity[gi]):
                raise BundleError("hand geom %r has no contacts" % g)
            hg.append(gi)
        hands[k] = tuple(hg)
        eej[k] = tuple(j for j in range(m.njnt) if int(j) not in arm_set and robot_body[int(m.jnt_bodyid[j])]
                       and ee_joint_ok[k][int(m.jnt_bodyid[j])] and int(m.jnt_bodyid[j]) != last_body[k]
                       and int(m.jnt_type[j]) in (int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE)))
        s = _id(m, O.mjOBJ_SITE, a.tool_site, "site")
        if not arm_mask[k][int(m.site_bodyid[s])]:
            raise BundleError("tool site %r is not on the %s arm" % (a.tool_site, k))
        tool[k] = s
        cs = _id(m, O.mjOBJ_SITE, a.camera["site"], "site")
        if not arm_mask[k][int(m.site_bodyid[cs])]:
            raise BundleError("camera site %r is not on the %s arm" % (a.camera["site"], k))
        cams[k] = a.camera["name"]
        pg = []
        for g in a.ee["pads"]:
            gi = _id(m, O.mjOBJ_GEOM, g, "geom")
            if not arm_mask[k][int(m.geom_bodyid[gi])]:
                raise BundleError("pad %r is not on the %s arm" % (g, k))
            if not (m.geom_contype[gi] or m.geom_conaffinity[gi]):
                raise BundleError("pad %r has no contacts" % g)
            pg.append(gi)
        pads[k] = tuple(pg)
        op = a.ee["opening"]
        ob = _id(m, O.mjOBJ_BODY, op["body"], "body") if "body" in op else -1
        ax = int(op.get("axis", -1)) if "body" in op else -1
        prs = [(_id(m, O.mjOBJ_GEOM, x, "geom"), _id(m, O.mjOBJ_GEOM, y, "geom")) for x, y in op.get("pairs", [])]
        for x, y in prs:
            if x not in pg or y not in pg:
                raise BundleError("the %s end effector's opening pairs must be its pad geoms" % k)
        if ob >= 0:
            for x, y in prs:
                if int(m.geom_type[x]) != int(mujoco.mjtGeom.mjGEOM_BOX) or \
                        int(m.geom_type[y]) != int(mujoco.mjtGeom.mjGEOM_BOX):
                    raise BundleError("an opening measured along a body axis needs box pads")
        opening[k] = {"body": ob, "axis": ax, "pairs": prs}
        free[k] = None                        # never the bundle's: the station reads it (ignored_opening_keys)
        maxw[k] = float(a.ee.get("max_opening_m", 0.0))
    return RobotBinding(info=info, joint_names=tuple(jn), arm_slices=sl, jid=jid, aid=aid,
                        qadr=m.jnt_qposadr[jid].copy(), dadr=m.jnt_dofadr[jid].copy(), p_lo=reg_lo["p"].copy(),
                        p_hi=reg_hi["p"].copy(), reg_lo=reg_lo, reg_hi=reg_hi,
                        bits={f: np.array(v, int) for f, v in bits.items()}, torque_limit=tl,
                        ee_aid=np.array(ee_aid, int), ee_ctrl=np.array(ee_ctrl, float), tool_sid=tool,
                        camera_names=cams, robot_body=robot_body, side_of_body=side, pad_geoms=pads,
                        opening=opening, free_opening=free, max_opening=maxw, hand_geoms=hands, ee_joints=eej)
