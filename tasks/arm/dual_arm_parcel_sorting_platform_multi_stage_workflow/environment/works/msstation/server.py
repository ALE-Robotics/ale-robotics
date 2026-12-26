"""ParcelCellServer: the station's cell of the label-facing station with a robot
bundle installed (``robotbundle``). It owns the per-shift world (physics), the
cameras, the safety watch and the shift's record; the world advances only
inside ``step``. The program talks to it over the JSON-lines wire
(``handle``); nothing the program sends is a scoring input except through the
physics.

Public calls:
  describe()                              static facts
  get_state()                             the robot's own state (the drives' readings, the end
                                          effectors), budgets
  step(frames=None, ee=None, n=1)         n ticks (20 ms each, at most 50 per call) holding the
                                          drive frames (per arm, per joint: p, v, kp, kd, tau,
                                          within the joint module's register ranges) and the end
                                          effectors' commands; replies get_state()
  get_camera(name, depth=False)           the newest delivered frame of a camera
  finish()                                ends the shift
Privileged (the reference solution's cells only, opened by its token):
get_state_privileged(), reference_run(). Practice (a development mode): reset(...),
truth().

Boundary: every argument of a public call is checked before anything runs
(``ARG_KINDS``); a call that fails answers {"error": "bad_params", "detail"}
and changes nothing. Unknown methods answer {"error": "forbidden"} (counted).
``handle()`` never raises: any other exception is logged and answered
{"error": "internal_error"}; inside a call that changes the world it also
ends the shift (scored as it stands).

Attributes the wire relies on (cellkit.wire.serve_episode): done,
done_reason, _end(reason), wall_start, wall_used, work_wall (the cell's own
time: simulation inside step and rendering inside get_camera, never charged
to the program), program_used, steps_after_done.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import time
import traceback
from collections import deque

import numpy as np

from . import CELL_VERSION
from .cameras import CameraSystem, NoFrameYet, NoFramesLeft
from .cell import SET_DOWN_HEIGHT_M, Frames
from .cellkit.runner import GraderFault as _GraderFault
from .config import CAMERA_NAMES, camera_list, cell_config, load_config, score_config
from .look import RenderError
from .episode import ShiftRecord
from . import robotbundle as _rb
from .robotbundle import ARM_KEYS, REGISTER_FIELDS, BundleError, RobotInfo
from .safety import SafetyWatch
from .sensors import TorqueSensor
from .shiftgen import draw_line_shift, draw_shift, from_package, package_sha256, to_package
from .stream import Shift
from .world import ShiftOver, ShiftWorld

__all__ = ["ParcelCellServer", "PUBLIC_METHODS", "PRIVILEGED_METHODS", "PRACTICE_METHODS",
           "ARG_KINDS", "check_args", "BadParams", "shift_digest"]

PUBLIC_METHODS = ("describe", "get_state", "step", "get_camera", "finish")
PRIVILEGED_METHODS = ("get_state_privileged", "reference_run")
PRACTICE_METHODS = ("reset", "truth")
STATE_METHODS = ("step", "finish", "reference_run", "reset")
REFERENCE_WALL_GUARD = "reference_wall_guard"
KNOWN_METHODS = frozenset(PUBLIC_METHODS + PRIVILEGED_METHODS + PRACTICE_METHODS)

# The boundary. Kinds: frames? (null or an object {"left": FRAME or null, "right": ...}, FRAME
# = {"p": [...], "v": [...], "kp": [...], "kd": [...], "tau": [...]}, one number per joint of
# that arm, each clipped to its joint module's register range), ee2? (null or a list of 2
# numbers), ticks (an integer-valued number 1 .. TICKS_MAX; the cell runs at most
# budgets.max_ticks_per_step of them), word (a string of at most WORD_MAX characters), bool
# (true / false). A number is a JSON number (not a boolean), finite, at most NUM_MAX in
# magnitude.
NUM_MAX = 1.0e6
TICKS_MAX = 1.0e6
WORD_MAX = 64
ARG_KINDS = {
    "describe": {}, "get_state": {}, "finish": {},
    "step": {"frames": "frames?", "ee": "ee2?", "n": "ticks"},
    "get_camera": {"name": "word", "depth": "bool"},
}


class BadParams(Exception):
    pass


def public_of(public):
    """What ``describe()`` repeats of the robot descriptor's ``public`` block: everything but where the robot stands
    at the station (its ``mount``: the station's riser and the robot's place are the site's, not the wire's)."""
    out = json.loads(json.dumps(public or {}))
    if isinstance(out, dict):
        out.pop("mount", None)
    return out


def _num(name, v, lim=NUM_MAX):
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise BadParams("%s must be a number" % name)
    if isinstance(v, int):
        if not -lim <= v <= lim:
            raise BadParams("%s must be at most %g in magnitude" % (name, lim))
        return float(v)
    if not math.isfinite(v):
        raise BadParams("%s must be finite" % name)
    if abs(v) > lim:
        raise BadParams("%s must be at most %g in magnitude" % (name, lim))
    return float(v)


def _vec(name, v, n):
    if v is None:
        return None
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise BadParams("%s must be null or a list of %d numbers" % (name, n))
    return [_num("%s[%d]" % (name, i), x) for i, x in enumerate(v)]


def _arms(name, v):
    if not isinstance(v, dict):
        raise BadParams("%s must be null, a list or an object with the keys left and right" % name)
    for k in v:
        if k not in ARM_KEYS:
            raise BadParams("%s has no key %r (the arms are left and right)" % (name, str(k)[:WORD_MAX]))
    return v


def _frames_arg(v, binding):
    """Per arm: None or {field: np.ndarray} of the arm's joint count; each value is clipped to its joint module's
    register range (the module takes what its frame format can carry)."""
    if v is None:
        return None
    out = {}
    for k, f in _arms("frames", v).items():
        if f is None:
            out[k] = None
            continue
        sl = binding.arm_slices[k]
        n = sl.stop - sl.start
        if not isinstance(f, dict) or set(f) != set(REGISTER_FIELDS):
            raise BadParams("frames.%s must be null or an object with the keys %s (one list of %d numbers each)"
                            % (k, ", ".join(REGISTER_FIELDS), n))
        arm = {}
        for fld in REGISTER_FIELDS:
            x = np.asarray(_vec("frames.%s.%s" % (k, fld), f[fld], n), float)
            arm[fld] = np.clip(x, binding.reg_lo[fld][sl], binding.reg_hi[fld][sl])
        out[k] = arm
    return out


def check_args(method: str, params: dict, binding=None) -> dict:
    """The arguments of a public call, checked (ARG_KINDS; frames against the installed robot ``binding``);
    raises BadParams."""
    kinds = ARG_KINDS[method]
    for name in params:
        if name not in kinds:
            raise BadParams("%s has no argument %r" % (method, str(name)[:WORD_MAX]))
    out = {}
    for name, v in params.items():
        k = kinds[name]
        if k == "frames?":
            out[name] = _frames_arg(v, binding)
        elif k == "ee2?":
            out[name] = _vec(name, v, 2)
        elif k == "ticks":
            x = _num(name, v, TICKS_MAX)
            if x != int(x) or x < 1:
                raise BadParams("%s must be a whole number >= 1" % name)
            out[name] = int(x)
        elif k == "word":
            if not isinstance(v, str):
                raise BadParams("%s must be a string" % name)
            if len(v) > WORD_MAX:
                raise BadParams("%s has at most %d characters" % (name, WORD_MAX))
            out[name] = v
        elif k == "bool":
            if not isinstance(v, bool):
                raise BadParams("%s must be true or false" % name)
            out[name] = v
    return out


def quantise(x, lo, hi, bits):
    """A register's value as the joint module's frame encodes it: bits > 0 truncate (x - lo) / (hi - lo) to
    2^bits - 1 steps (the drive's own encoding); bits 0 keep x."""
    x = np.asarray(x, float).copy()
    q = bits > 0
    if q.any():
        n = (np.left_shift(1, bits[q]) - 1).astype(float)
        span = hi[q] - lo[q]
        k = np.floor((np.clip(x[q], lo[q], hi[q]) - lo[q]) * n / span)
        x[q] = lo[q] + k * span / n
    return x


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return _jsonable(x.tolist())
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, (float, np.floating)):
        v = float(x)
        return v if math.isfinite(v) else None
    return x


def _r(v, n=6):
    return [round(float(x), n) for x in v]


def shift_digest(package: dict) -> tuple[str, int]:
    """(sha256 hex of the shift package's canonical bytes, its first 8 bytes)."""
    h = package_sha256(package)
    return h, int(h[:16], 16)


class GripperStatus:
    """The end effectors' "object detected" status, as a real gripper reports
    it: true when the fingers stopped short of (or beyond) the opening the
    command gives on nothing by more than ``short_m`` and moved less than
    ``still_m`` over ``hold_s``. The free opening per command is the station's
    own reading (``measured``: ``measure_free_openings``, never a table of the
    bundle), else (an arm without a finger drive) its largest opening x
    (1 - command)."""

    def __init__(self, cfg: dict, binding, tick_s: float = 0.02, measured=None, unread=False):
        self.unread = bool(unread)          # the table was not read (a drive tripped twice in the reading)
        self.n = max(1, int(round(float(cfg.get("hold_s", 0.2)) / tick_s)))
        self.short = float(cfg.get("short_m", 0.003))
        self.still = float(cfg.get("still_m", 0.0005))
        self.tables = [(measured or {}).get(k) for k in ARM_KEYS]
        self.max_w = [float(binding.max_opening.get(k, 0.0)) for k in ARM_KEYS]
        self.hist = deque(maxlen=self.n)
        self.detected = [False, False]

    def free_opening(self, command, i=0) -> float:
        tab = self.tables[i]
        if tab is None:
            return self.max_w[i] * (1.0 - float(command))
        return float(np.interp(float(command), *tab))

    def update(self, openings, commands) -> list:
        self.hist.append((list(openings), list(commands)))
        h = self.hist
        det = []
        for i in range(2):
            if len(h) < self.n or self.unread:
                det.append(False)
                continue
            ops = [e[0][i] for e in h]
            short = all(abs(e[0][i] - self.free_opening(e[1][i], i)) > self.short for e in h)
            det.append(bool(short and (max(ops) - min(ops)) < self.still))
        self.detected = det
        return det


def opening_gaps(m, d, binding) -> list:
    """Each end effector's opening at the state d: the smallest gap between its pad pairs (along the closing axis of
    the bundle's body for box pads, else the pads' geometric distance)."""
    import mujoco
    out = []
    for k in ARM_KEYS:
        op = binding.opening[k]
        gaps = []
        if op["body"] >= 0:
            R = d.xmat[op["body"]].reshape(3, 3)
            ax = op["axis"]
            for a, b in op["pairs"]:
                gaps.append(abs(float((R.T @ (d.geom_xpos[a] - d.geom_xpos[b]))[ax]))
                            - m.geom_size[a][ax] - m.geom_size[b][ax])
        else:
            ft = np.zeros(6)
            for a, b in op["pairs"]:
                gaps.append(float(mujoco.mj_geomDistance(m, d, a, b, 0.5, ft)))
        out.append(max(0.0, min(gaps)) if gaps else 0.0)
    return out


def no_space(exc) -> bool:
    """Whether an exception is a write that failed for lack of disk space (or of the account's disk quota)."""
    import errno
    return isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT)


_FREE_OPENINGS = {}
_CLOSING_PAIRS = {}
FREE_COMMANDS = (0.0, 0.25, 0.5, 0.75, 1.0)
# The opening is read between the fingers' TIP PADS. A hand's pads are the pad geoms of robot.json (the catalogue names
# every collision piece of a finger as its pad: the finger has no separate pad part). A pad's reach is how far it
# extends from its finger's tip toward the hinge: the distance of the finger's tip (the farthest point of the finger's
# pads from the finger's hinge line) less the distance of the pad's nearest point from that line. A tip pad reaches at
# most TIP_PAD_REACH_M; the opening's pairs are the end effector's pad pairs of two tip pads (one rule for every hand:
# the same pairs on every unit of a module, whatever its attitude). On the catalogue's two-finger modules every pad
# reaches either at most 22.3 mm or at least 44.4 mm: no pad lies within TIP_PAD_CLEARANCE (a share of
# TIP_PAD_REACH_M) of the limit on either hand, so that a pad's small change cannot move a pair in or out. The pads
# farther from the tip are not read: with fingers cut from one solid they include pieces at the hinges, whose gap (10.5
# mm at the open end, under 3 mm from the half-closed command on) would read a held block as a hand nearly closed.
TIP_PAD_REACH_M = 0.033
TIP_PAD_CLEARANCE = 0.2
TIP_PAD_FAR_M = 0.044      # every other pad of the catalogue's two-finger modules reaches farther than this
# describe()'s openings are this unit's own reading at its park posture: the arms held at park by their drives with
# the hold gains, as every shift starts (a drive bank of the reading's own on a copy of the state: no joint's angle is
# ever set during the reading), gravity on, nothing held, the fingers settled at each command in turn, read on the tip
# pads' pairs, WITH THE FINGERS FREE: the reading runs on a copy of the model in which every piece of a hand's fingers
# touches the pieces of that hand's own fingers as in a shift and no other body (``fingers_free_model``), so that the
# table is the hand's own stroke on every unit. Every hand of every unit is read so; get_state's opening reads the
# same pairs in the shift's own physics, and object_detected compares it with the table: a finger stopped by another
# body (the robot's own links included) reads narrower. A drive module that trips during the reading stops that try
# (OpeningReadingFault); the cell's start tries the reading twice (``ParcelCellServer.reset``).
FREE_SETTLE_S = 1.5    # the fingers' settling time at each command of the reading (2.5 s reads within 0.05 mm of it)
# The catalogue's two-finger modules' fingertip opening at FREE_COMMANDS with the fingers at the angle the command gives
# and no load (the smallest gap between a tip pad of one finger and a tip pad of the other, on the catalogue's own hand
# pieces): the fixed figures a unit's reading at park is compared with.
CATALOGUE_OPENING_M = {"EE-2F-L": (0.1341, 0.1031, 0.0696, 0.0348, 0.0),
                       "EE-2F-R": (0.1348, 0.1038, 0.0701, 0.0350, 0.0)}
# The table (the fingers free) of every fixture unit lies within this of its module's CATALOGUE_OPENING_M at every
# command of FREE_COMMANDS, whatever the hand's attitude (a sweep of the model's gravity over 400 directions on each of
# the four fixture units, with a stated margin over the worst direction: INTERFACE section 11). An opening in a shift
# is what the fingers have: where an open finger is stopped by another body, the robot's own links included (on some
# designs an open outer finger rests on the link between its arm's first and second joint), get_state's opening is
# narrower than the table; the same settle with the shift's contacts lies within this wherever no finger piece
# touches another body (``finger_contacts``).
FREE_OPENING_TOLERANCE_M = 0.002
# THE SWITCH: the two-finger end effector sheets the engineer is given print CATALOGUE_OPENING_M (their fingertip
# opening line; a build test holds the switch to the sheets' line). While False, describe() and the site's documents
# say what the reading is and nothing of the sheet (no text refers to a figure the engineer is not given); True adds
# the sentence and describe()'s catalogue_tolerance_m (regenerate docs/ with docs/gen_site_docs.py after turning it).
CATALOGUE_SHEET_PRINTS_OPENING = True
FREE_OPENING_READING = ("this unit's own reading at its park posture: the arms held at park by their drives' hold "
                        "gains, as a shift starts, gravity on, nothing held, the fingers settled %g s at each command "
                        "in turn, with the fingers free (touching nothing but each other): the hand's free stroke"
                        % FREE_SETTLE_S)
FREE_OPENING_SHEET = ("; it agrees with the catalogue sheet's fingertip opening of the module at the same command (the "
                      "fingers at the angle the command gives, no load) within catalogue_tolerance_m")
FREE_OPENING_IS = FREE_OPENING_READING + (FREE_OPENING_SHEET if CATALOGUE_SHEET_PRINTS_OPENING else "")


def _bundle_key(world):
    """The key of the per-bundle measurements: the robot bundle's digest (and its folder, so that a folder that
    cannot be read is never shared with another)."""
    from .robotbundle import bundle_digest
    d = os.path.abspath(world.robot_info.directory)
    return (bundle_digest(d), d if not os.path.isfile(os.path.join(d, "robot.xml")) else None)


class OpeningReadingFault(_GraderFault):
    """A drive module tripped while the opening reading held the arms at park: that try of the reading stops (no
    table is read on a limp arm). ``modules``: the modules that tripped. The cell's start tries the reading twice
    (``ParcelCellServer.reset``): a trip that repeats is the unit's own protection (the shift ends at its first tick as
    ``drive_protection``), a trip that does not repeat is logged and the second reading stands."""

    def __init__(self, text, modules=()):
        super().__init__(text)
        self.modules = list(modules)


class _HeldAtPark(object):
    """The reading's hold: a drive bank of its own (``drives.make``: the bundle's drives, as the world's) holding the
    park posture with the hold gains, as at a shift's start. The bank writes the actuators' bias on the model it holds
    (``model``: the reading's own copy, else the world's) before each physics step; that model's own values are put
    back bit for bit on exit (the world's bank writes them again before its next step in any case). ``settle(d,
    command, n)``: the end effectors commanded to ``command`` and n physics steps on d, each after the drives' step,
    then the positions forwarded."""

    def __init__(self, world, model=None):
        from . import drives as _drives
        self.world, self.m = world, (world.model if model is None else model)
        self.bank = _drives.make(world)
        self.bank.reset(world.home)

    def __enter__(self):
        self.bias0 = self.m.actuator_biasprm.copy()
        return self

    def __exit__(self, *exc):
        self.m.actuator_biasprm[:] = self.bias0
        return False

    def settle(self, d, command, n):
        """Raises OpeningReadingFault when a drive module trips (it would leave its arm limp under the reading)."""
        import mujoco
        m, b = self.m, self.world.binding
        lo, hi = b.ee_ctrl[:, 0], b.ee_ctrl[:, 1]
        on = b.ee_aid >= 0
        d.ctrl[b.ee_aid[on]] = (lo + (hi - lo) * command)[on]
        for i in range(n):
            tripped = self.bank.substep(m, d)
            if tripped:
                names = list(getattr(self.bank, "tripped_names", None) or [])
                raise OpeningReadingFault("a drive module tripped while the opening reading held the arms at park "
                                          "(%s, command %g, after %.3f s): no table is read on a limp arm"
                                          % (", ".join(names) or "a module", command, i * m.opt.timestep),
                                          modules=names)
            mujoco.mj_step(m, d)
        mujoco.mj_forward(m, d)


def _park_copy(world, model=None):
    import mujoco
    d = mujoco.MjData(world.model if model is None else model)
    d.qpos[:] = world.data.qpos
    d.qpos[world._arm_qadr] = world.home
    return d


_MASK_BITS = 31          # the collision bits a geom's contype / conaffinity may use (the sign bit is left alone)


def _bits(v) -> list:
    return [i for i in range(_MASK_BITS) if int(v) >> i & 1]


def fingers_free_model(world):
    """A copy of the world's model for the table's reading in which every collision piece of a hand's fingers
    (``finger_bodies``) touches the pieces of that hand's own fingers exactly as in the shift and no other body: the
    collision bits of each hand's finger pieces are mapped one to one onto bits that no other geom uses (one set of
    bits per hand), the finger bodies' own bits follow their pieces', and an explicit contact pair of a finger piece
    with any other geom is given a margin that no contact reaches. The world's model is not changed."""
    import copy
    m = copy.deepcopy(world.model)
    b = world.binding
    fingers = {k: finger_bodies(m, b, k) for k in ARM_KEYS}
    every = set().union(*fingers.values())
    gbody = np.asarray(m.geom_bodyid, int)
    used = 0
    for g in range(m.ngeom):
        if int(gbody[g]) not in every:
            used |= int(m.geom_contype[g]) | int(m.geom_conaffinity[g])
    spare = [i for i in range(_MASK_BITS) if not used >> i & 1]
    hand_of = {}
    for k in ARM_KEYS:
        gs = [g for g in range(m.ngeom) if int(gbody[g]) in fingers[k]]
        mine = sorted({i for g in gs for i in _bits(int(m.geom_contype[g]) | int(m.geom_conaffinity[g]))})
        if len(mine) > len(spare):
            raise _GraderFault("the opening reading found no spare collision bits for the %s hand's fingers" % k)
        to = {i: spare.pop(0) for i in mine}
        for g in gs:
            hand_of[g] = k
            for arr in (m.geom_contype, m.geom_conaffinity):
                arr[g] = sum(1 << to[i] for i in _bits(arr[g]))
    for bid in every:
        gs = [g for g in range(m.ngeom) if int(gbody[g]) == bid]
        m.body_contype[bid] = int(np.bitwise_or.reduce([int(m.geom_contype[g]) for g in gs])) if gs else 0
        m.body_conaffinity[bid] = int(np.bitwise_or.reduce([int(m.geom_conaffinity[g]) for g in gs])) if gs else 0
    for p in range(m.npair):
        g1, g2 = int(m.pair_geom1[p]), int(m.pair_geom2[p])
        if (g1 in hand_of or g2 in hand_of) and hand_of.get(g1) != hand_of.get(g2):
            m.pair_margin[p] = -1.0e9
    return m


def _geom_points(m, g) -> np.ndarray:
    """The points of geom g in its body's frame: a mesh's vertices, else the corners of the geom's bounding box."""
    import mujoco
    R = np.zeros(9)
    mujoco.mju_quat2Mat(R, m.geom_quat[g])
    R = R.reshape(3, 3)
    if int(m.geom_type[g]) == int(mujoco.mjtGeom.mjGEOM_MESH) and int(m.geom_dataid[g]) >= 0:
        i = int(m.geom_dataid[g])
        a, n = int(m.mesh_vertadr[i]), int(m.mesh_vertnum[i])
        v = np.asarray(m.mesh_vert[a:a + n], float)
    else:
        c, h = np.asarray(m.geom_aabb[g][:3], float), np.asarray(m.geom_aabb[g][3:], float)
        v = np.array([c + h * np.array([sx, sy, sz]) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    return v @ R.T + np.asarray(m.geom_pos[g], float)


def pad_reaches(world) -> dict:
    """{arm: {pad geom id: its reach in m}}: for every pad of the arm's end effector on a finger body with a hinge joint
    of the end effector, how far it extends from the finger's tip toward the hinge (the distance of the finger's tip,
    the farthest point of the finger's pads from the hinge line, less the distance of the pad's nearest point from
    that line). Pads on a body without such a hinge (slides, rigid pads) are left out. Pure geometry of the model:
    the same on every unit of a module, whatever its posture."""
    import mujoco
    m, b = world.model, world.binding
    out = {}
    for k in ARM_KEYS:
        hinge = {}
        for j in b.ee_joints.get(k, []):
            if int(m.jnt_type[j]) == int(mujoco.mjtJoint.mjJNT_HINGE):
                hinge.setdefault(int(m.jnt_bodyid[j]), int(j))
        near, far, body_of = {}, {}, {}
        for g in b.pad_geoms.get(k, ()):
            g = int(g)
            body = int(m.geom_bodyid[g])
            j = hinge.get(body)
            if j is None:
                continue
            ax = np.asarray(m.jnt_axis[j], float)
            ax = ax / max(float(np.linalg.norm(ax)), 1e-12)
            r = _geom_points(m, g) - np.asarray(m.jnt_pos[j], float)
            r = r - np.outer(r @ ax, ax)
            dist = np.linalg.norm(r, axis=1)
            near[g], body_of[g] = float(dist.min()), body
            far[body] = max(far.get(body, 0.0), float(dist.max()))
        out[k] = {g: far[body_of[g]] - near[g] for g in near}
    return out


def tip_pad_clearance(world) -> dict:
    """{arm: the smallest distance of a pad's reach from TIP_PAD_REACH_M, as a share of TIP_PAD_REACH_M} (None for an
    arm without hinged pads): at least TIP_PAD_CLEARANCE on every hand of the catalogue's modules."""
    out = {}
    for k, rs in pad_reaches(world).items():
        out[k] = min(abs(r - TIP_PAD_REACH_M) / TIP_PAD_REACH_M for r in rs.values()) if rs else None
    return out


def tip_pad_pairs(world, pairs=None) -> dict:
    """{arm: the opening's pairs}: of the arm's candidate pairs (``pairs`` per arm, default the binding's), those of two
    tip pads (``pad_reaches`` at most TIP_PAD_REACH_M); every candidate when none is, for box pads read along a body
    axis, for an arm without a finger drive and for pads without a hinged finger (a slide moves every pad alike)."""
    b = world.binding
    reach = pad_reaches(world)
    out = {}
    for i, k in enumerate(ARM_KEYS):
        cand = [tuple(p) for p in ((pairs or {}).get(k) or b.opening[k]["pairs"])]
        if b.opening[k]["body"] >= 0 or b.ee_aid[i] < 0 or not cand or not reach.get(k):
            out[k] = list(cand)
            continue
        tip = {g for g, r in reach[k].items() if r <= TIP_PAD_REACH_M}
        keep = [p for p in cand if int(p[0]) in tip and int(p[1]) in tip]
        out[k] = keep or list(cand)
    return out


def _commanded_angles(world, command) -> dict:
    """{joint id: angle} of the end-effector joints the command holds with nothing in the hand, by the installation
    check's rule (``install._held_by_command``: a position servo's target clipped to the joint's range;
    ``install._coupled``: the joints a joint coupling of the model ties to them); a joint neither fixes is left out."""
    from .install import _coupled, _held_by_command
    m, b = world.model, world.binding
    joints = {int(j) for k in ARM_KEYS for j in b.ee_joints.get(k, [])}
    lo, hi = b.ee_ctrl[:, 0], b.ee_ctrl[:, 1]
    known = {}
    for i in range(len(b.ee_aid)):
        if b.ee_aid[i] >= 0:
            known.update(_held_by_command(m, int(b.ee_aid[i]), lo[i] + (hi[i] - lo[i]) * float(command)))
    known = {j: q for j, q in known.items() if j in joints}
    return _coupled(m, known, joints)


def commanded_openings(world, pairs=None) -> dict:
    """{arm: [m per command of FREE_COMMANDS]}: the smallest gap of the arm's opening pairs (``pairs``, default the
    binding's) with the end-effector joints at the angles each command gives (``_commanded_angles``) and every other
    joint at park: the hand's own figure, no load and no physics (on the catalogue's pieces: CATALOGUE_OPENING_M)."""
    import mujoco
    m, b = world.model, world.binding
    at = _park_copy(world)
    ft = np.zeros(6)
    out = {k: [] for k in ARM_KEYS}
    for c in FREE_COMMANDS:
        for j, q in _commanded_angles(world, c).items():
            at.qpos[int(m.jnt_qposadr[j])] = q
        mujoco.mj_forward(m, at)
        for k in ARM_KEYS:
            prs = (pairs or {}).get(k) or b.opening[k]["pairs"]
            g = [float(mujoco.mj_geomDistance(m, at, int(x), int(y), 0.5, ft)) for x, y in prs]
            out[k].append(max(0.0, min(g)) if g else 0.0)
    return out


def finger_bodies(m, binding, k) -> set:
    """The bodies of arm k's fingers: every body that carries a joint of the end effector, and what those bodies
    carry."""
    roots = {int(m.jnt_bodyid[j]) for j in binding.ee_joints.get(k, [])}
    out = set(roots)
    for bid in range(1, m.nbody):
        p = bid
        while p > 0 and p not in roots:
            p = int(m.body_parentid[p])
        if p > 0:
            out.add(bid)
    return out


def finger_contacts(m, d, binding, k, held=()) -> list:
    """The contacts at the state d in which a piece of arm k's fingers touches a body that is neither one of that
    hand's fingers nor a body of ``held`` (the fingers touching each other is the closed hand itself):
    [(finger geom, other geom, other body)], ids, in the order of d.contact. Read only: the state is not changed."""
    fb = finger_bodies(m, binding, k)
    held = {int(x) for x in held}
    out = []
    for c in d.contact[:d.ncon]:
        g1, g2 = int(c.geom1), int(c.geom2)
        b1, b2 = int(m.geom_bodyid[g1]), int(m.geom_bodyid[g2])
        if (b1 in fb) == (b2 in fb):
            continue
        fg, og, ob = (g1, g2, b2) if b1 in fb else (g2, g1, b1)
        if ob not in held:
            out.append((fg, og, ob))
    return out


def read_free_openings(world, settle_s=FREE_SETTLE_S, with_angles=False, with_contacts=False, fingers_free=True):
    """The reading of the openings with nothing held, uncached: on a copy of the world's state at park (every parcel
    parked) with the arms held by their drives (``_HeldAtPark``), the fingers settled at each command of FREE_COMMANDS
    in turn and the opening read on the binding's pairs. ``fingers_free`` (the table's reading): on the reading's own
    model in which the fingers touch nothing but each other (``fingers_free_model``); False: on the world's model, with
    the shift's contacts (a finger stopped by another body, the robot's own links included, reads the opening the
    fingers then have). {arm: [m per command]}; with_angles: also {arm: [[finger angles] per command]};
    with_contacts: (openings, angles, {arm: [finger_contacts at the end of each command]}), the contacts read on the
    model the reading ran on."""
    b = world.binding
    m = fingers_free_model(world) if fingers_free else world.model
    d = _park_copy(world, m)
    n = int(round(settle_s / m.opt.timestep))
    res, ang = {k: [] for k in ARM_KEYS}, {k: [] for k in ARM_KEYS}
    con = {k: [] for k in ARM_KEYS}
    with _HeldAtPark(world, m) as hold:
        for c in FREE_COMMANDS:
            hold.settle(d, c, n)
            for k, gp in zip(ARM_KEYS, opening_gaps(m, d, b)):
                res[k].append(gp)
                ang[k].append([float(d.qpos[m.jnt_qposadr[j]]) for j in b.ee_joints.get(k, [])])
                if with_contacts:
                    con[k].append(finger_contacts(m, d, b, k))
    if with_contacts:
        return res, ang, con
    return (res, ang) if with_angles else res


def closing_pairs(world) -> dict:
    """The pad pairs of each end effector the opening is read on (``tip_pad_pairs``: the pairs of two tip pads),
    found once per robot bundle. Sets them on the world's binding and returns {arm: [(geom, geom), ...]}. Kept under
    the bundle's digest (``robotbundle.bundle_digest``): two bundles read from one folder in one process are found
    each."""
    key = _bundle_key(world)
    b = world.binding
    if key not in _CLOSING_PAIRS:
        _CLOSING_PAIRS[key] = tip_pad_pairs(world)
    for k, prs in _CLOSING_PAIRS[key].items():
        b.opening[k]["pairs"] = list(prs)
    return _CLOSING_PAIRS[key]


def measure_free_openings(world, settle_s=FREE_SETTLE_S) -> dict:
    """The end effectors' openings with nothing held, at the commands FREE_COMMANDS (``read_free_openings``: the arms
    held at park by their drives, on the kept pairs): measured once per robot bundle; {arm: (commands, openings)}.
    Kept under the bundle's digest (``robotbundle.bundle_digest``), as ``closing_pairs``."""
    key = _bundle_key(world)
    if key in _FREE_OPENINGS:
        return _FREE_OPENINGS[key]
    on = world.binding.ee_aid >= 0
    res = read_free_openings(world, settle_s)
    out = {k: (np.array(FREE_COMMANDS, float), np.array(res[k], float)) for i, k in enumerate(ARM_KEYS) if on[i]}
    _FREE_OPENINGS[key] = out
    return out


class ParcelCellServer(object):
    def __init__(self, config=None, robot=None, mode="hidden", privileged=False, allow_reset=False,
                 render=True, log=None, reference_dir=None, look=None, visuals=None):
        """config: the cell configuration (a dict or a JSON path, deep-merged over
        config.DEFAULTS). robot: the robot bundle's directory (``robotbundle``).
        mode: hidden | practice. privileged: the reference's calls.
        reference_dir: the folder of the privileged reference program
        (controller.py). look: the camera backend (default config
        look.backend). visuals: the parcel visuals ("plain", "kit:<dir>" or an
        object)."""
        if not robot:
            raise BundleError("the station needs a robot bundle")
        if isinstance(robot, RobotInfo):
            self.robot_info = robot
            self.robot_dir = robot.directory
        else:
            self.robot_dir = os.path.abspath(str(robot))
            self.robot_info = _rb.load_bundle(self.robot_dir)
        self.cfg = load_config(config)
        self.cfg["cameras"]["list"] = camera_list(self.cfg, self.robot_info)
        from .installed import installed_station
        # the station as installed (the privileged state's ``station``): the conveyor where it stands, its lines
        self.installed = installed_station(self.cfg)
        self.mode = mode
        self.privileged = bool(privileged)
        self.allow_reset = bool(allow_reset)
        self.render_enabled = bool(render)
        self.log = log or (lambda s: None)
        self.reference_dir = reference_dir
        self.look_name = look or self.cfg["look"]["backend"]
        self.visuals = visuals
        self.world = None
        self.wall_start = None
        self.wall_used = 0.0
        self.program_used = 0.0
        self.steps_after_done = 0
        self._t_reset = None
        self._extra_work = 0.0
        self.internal_errors = 0
        self.internal_errors_live = 0
        self.calls = {}
        self.illegal_calls = 0
        self.bad_params = 0
        self.step_calls = 0
        self.refused_calls = 0
        self.opening_table = {"read": None, "tripped": []}

    # ================================================================ shift setup
    def reset(self, shift, meta=None):
        """Build the cell for one shift: a Shift, a shift package (dict) or a
        path to one. Returns describe()."""
        if isinstance(shift, (str, bytes)) or hasattr(shift, "__fspath__"):
            with open(shift, "rb") as fh:
                shift = json.loads(fh.read())
        if isinstance(shift, dict):
            package = shift
            shift, m2 = from_package(package)
            meta = dict(m2, **(meta or {}))
        else:
            package = to_package(shift, meta)
        self.shift = shift
        self.meta = dict(meta or {})
        self.shift_sha256, digest = shift_digest(package)
        if self.world is not None:
            self.close()
        t0 = time.time()
        cc = cell_config(self.cfg, self.robot_info)
        vis = self.visuals if self.visuals is not None else \
            (self.cfg.get("look") or {}).get("parcel_visuals", "plain")
        if isinstance(vis, str):
            from .kitcache import cache_dir
            from .visuals import make_visuals
            vis = make_visuals(vis, cache_dir=cache_dir(self.cfg.get("look")))
        self.world = w = ShiftWorld(shift, cc, visuals=vis, depth_meshes=self._depth_meshes())
        problems = w.park_check() if w.cfg.install_check else []
        if problems:
            w.close()
            self.world = None
            from .install import InstallError
            raise InstallError([{"id": p.split(":", 1)[0], "ok": False, "text": p.split(":", 1)[-1].strip()}
                                for p in problems])
        self.cams = CameraSystem(w, self.cfg, digest, look=self.look_name,
                                 render=self.render_enabled, log=self.log)
        wcfg = self.cfg["world"]
        self.watch = SafetyWatch(w, self.cfg["safety"], log=self.log)
        self.cams.damage_fn = lambda: self.watch.damaged          # a damaged parcel is drawn crushed (cameras.py)
        self.line = bool(shift.setting)
        self.score_cfg = score_config(self.cfg, shift)
        self.record = ShiftRecord(w, self.watch, self.score_cfg)
        if self.line:
            w.damage_source = lambda: self.watch.damaged      # a damaged parcel is settled: the next one is fed
        self.watch.on_halt.append(self._on_halt)
        w.command_gate = self.watch.gate
        w.settle_listeners.append(self.cams.on_settle)
        w.tick_listeners += [self.cams.on_tick, self.watch.on_tick,
                             self.record.on_tick, self._on_tick]
        b = self.cfg["budgets"]
        self.duration = float(shift.duration)
        self.program_budget_s = float(b["program_time_factor"]) * self.duration + \
            float(b["program_time_extra_s"])
        self.frame_budget = int(math.floor(float(b["frames_per_shift_s"]) * self.duration))
        sn = self.cfg["sensors"]
        self.tau_sensor = TorqueSensor([float(x) for x in w.drives.torque_limit], digest,
                                       float(sn.get("tau_noise_rel", 0.0)), float(sn.get("tau_offset_rel", 0.0)),
                                       sn.get("tau_offset_period_s", (40.0, 240.0)))
        self.cams.reset_counters(self.frame_budget)
        self.watch.reset()
        self.record.reset()
        w.reset(force=True)   # again, now with the listeners (deterministic): the settle's exposures
        self.build_wall_s = time.time() - t0
        for where in _rb.ignored_opening_keys(self.robot_info):
            self.log("[cell] robot bundle: %s is not read (the station reads every hand's opening itself)" % where)
        closing_pairs(w)
        measured, tripped = self._read_opening_table(w)
        self.opening_table = {"read": tripped is None, "tripped": list(tripped or [])}
        self.gripper_status = GripperStatus(wcfg.get("gripper_object") or {}, w.binding, measured=measured,
                                            unread=tripped is not None)
        if tripped is not None:
            # the unit's own protection: a drive module that trips under the hold at park trips at the shift's first
            # tick (the world ends the shift as ``drive_protection`` once ``protection`` names a module)
            w.protection = [(0.0, j) for j in tripped]
        self._hold = w.hold_frames(w.home)
        self._grip_hold = np.zeros(2)
        self.calls = {}
        self.illegal_calls = 0
        self.bad_params = 0
        self.internal_errors = 0
        self.internal_errors_live = 0
        self.step_calls = 0
        self.steps_after_done = 0
        self.refused_calls = 0
        self.wall_start = None
        self.wall_used = 0.0
        self.program_used = 0.0
        self._extra_work = 0.0
        self._t_reset = time.time()
        self._ref = None                   # (t0, work0) while reference_run runs
        self.reference_result = None
        self._describe = None
        return self.describe()

    def _read_opening_table(self, w):
        """describe()'s opening table, read with the fingers free (``measure_free_openings``) and tried twice: (table,
        None) when a try reads it (a trip of the first try that does not repeat is logged and the second reading
        stands); (None, [the modules that tripped]) when the trip repeats: the unit's own protection, and every shift
        of the unit then ends at its first tick as ``drive_protection`` (never a table read on a sagging arm, never a
        failure of the works)."""
        try:
            return measure_free_openings(w), None
        except OpeningReadingFault as e:
            self.log("[cell] the opening reading stopped: %s; it is read again" % e)
        try:
            out = measure_free_openings(w)
        except OpeningReadingFault as e:
            self.log("[cell] the opening reading stopped again: %s; the table is not read, and the shift ends at its "
                     "first tick as drive_protection" % e)
            return None, (list(e.modules) or ["a module"])
        self.log("[cell] the second opening reading stands (the first try's trip did not repeat)")
        return out, None

    def _depth_meshes(self):
        """The depth twin's meshes [(V, F)] from the render bundle (``depth_near.npz``), when the look asks for it
        and the bundle has them; else None. config look.depth_twin: "auto" (the default: on with the filament
        backend, whose colour images draw the bundle's surroundings; off with the classic backend, whose colour
        images draw the cell's own geometry only, so that depth never shows what colour does not), true, or false."""
        lk = self.cfg.get("look") or {}
        twin = lk.get("depth_twin", "auto")
        if twin == "auto":
            twin = self.look_name == "filament"
        if not twin or not self.render_enabled:
            return None
        from .look_depth import load_depth_twin
        return load_depth_twin(lk, required=(self.look_name == "filament"), log=self.log)

    def close(self):
        """Free the shift's renderers, model and data (and return the freed heap
        to the system: a grader runs its shifts one after another in one
        process)."""
        if self.world is not None:
            try:
                self.cams.close()
            finally:
                self.world.close()
                self.world = None
                self.cams = self.watch = self.record = None
                import gc
                gc.collect()
                try:
                    import ctypes
                    ctypes.CDLL("libc.so.6").malloc_trim(0)
                except (OSError, AttributeError):
                    pass

    # ================================================================ wire attributes
    @property
    def done(self) -> bool:
        return self.world is not None and self.world.done

    @property
    def done_reason(self):
        return None if self.world is None else self.world.over_reason

    def _end(self, reason):
        if self.world is not None:
            self.world.end(reason)

    @property
    def work_wall(self) -> float:
        if self.world is None or self.cams is None:
            return float(self._extra_work)
        return float(self.world.tick_wall + self.cams.render_wall + self._extra_work)

    def program_time(self) -> float:
        t0 = self.wall_start if self.wall_start is not None else self._t_reset
        return max(0.0, (time.time() - t0) - self.work_wall) if t0 else 0.0

    # ================================================================ listeners
    def _on_halt(self, q):
        self._hold = self.world.hold_frames(q)        # a stop: the drives hold the measured posture
        self._grip_hold = self.watch.frozen_grip.copy()

    def _on_tick(self, world):
        self._gripper_tick()
        if self._ref is not None:
            t0, w0 = self._ref
            used = (time.time() - t0) - (self.work_wall - w0)
            if used > self.privileged_budget_s:
                world.end(REFERENCE_WALL_GUARD)

    @property
    def privileged_budget_s(self) -> float:
        """The wall-clock guard of the privileged reference's own compute (a multiple of the shift's duration). The
        reference's budget is the shift's simulated time (it ends with the shift, at the same tick on every replay);
        a run that passes the guard ends as ``reference_wall_guard``, a fault of the grader, never a result."""
        b = self.cfg["budgets"]
        if "privileged_program_time_factor" in b:
            return float(b["privileged_program_time_factor"]) * float(self.duration)
        return float(b.get("privileged_program_time_s", 7200.0))

    def _gripper_tick(self):
        self.gripper_status.update(self._openings(rounded=False), [float(v) for v in self.world._grip_cmd])

    # ================================================================ public API
    def describe(self):
        if self._describe is not None:
            return json.loads(json.dumps(self._describe))
        w = self.world
        m = w.model
        b, S, sc, wc = (self.cfg["budgets"], self.cfg["safety"], self.cfg["score"],
                        self.cfg["world"])
        st = w.station
        info = self.robot_info
        rb = w.binding

        arms = {}
        unread = self.gripper_status.unread           # the table was not read: its entries are null
        for k in ARM_KEYS:
            a = info.arms[k]
            arms[k] = {"joints": list(a.joints),
                       "modules": [{"name": md["name"], "torque_limit_Nm": md["torque_limit_Nm"],
                                    "registers": {f: list(md["registers"][f]) for f in REGISTER_FIELDS},
                                    "bits": dict(md["bits"])} for md in a.modules],
                       "park": _r(a.park, 6),
                       "end_effector": {"command": "0 open .. 1 closed",
                                        "max_opening_m": None if unread else
                                        round(max(self.gripper_status.free_opening(c, ARM_KEYS.index(k))
                                                  for c in (0.0, 0.25, 0.5, 0.75, 1.0)), 4),
                                        "free_opening_m": [None if unread else
                                                           round(self.gripper_status.free_opening(c, ARM_KEYS.index(k)), 4)
                                                           for c in (0.0, 0.25, 0.5, 0.75, 1.0)],
                                        "free_opening_at_command": [0.0, 0.25, 0.5, 0.75, 1.0],
                                        "free_opening_is": FREE_OPENING_IS}}
            if CATALOGUE_SHEET_PRINTS_OPENING:
                arms[k]["end_effector"]["catalogue_tolerance_m"] = FREE_OPENING_TOLERANCE_M
        out = {
            "cell_version": CELL_VERSION,
            "units": {"length": "m", "angle": "rad", "time": "s", "force": "N", "torque": "N m",
                      "frame": "station: origin on the floor at the centre of the robot's floor plate, x toward the "
                               "belt, y along the belt's travel as drawn (downstream positive), z up"},
            "tick_s": 0.02, "physics_step_s": 0.002,
            "robot": {
                "arms": arms,
                "drive": ("per joint and tick, the frame (p, v, kp, kd, tau) the program sent last for that arm: "
                          "the joint module applies torque = kp (p - q) + kd (v - dq) + tau, limited to its torque "
                          "limit; a value outside a register's range is clipped to it; a register with bits b is "
                          "encoded in 2^b - 1 steps over its range"),
                "position_speed_limit_rad_s": float(wc["target_speed_limit_rad_s"]),
                "position_limit": ("each tick the applied position register moves toward the commanded p by at "
                                   "most position_speed_limit_rad_s x tick_s"),
                "start": "every shift starts at the park posture, held by the drives' own hold gains",
                "protective_stop": ("during a stop the drives hold the measured posture with their hold gains and no "
                                    "feed-forward torque; motion commands are refused"),
                "public": public_of(info.public),
            },
            "cameras": self.cams.describe(w.data),
            "sensor_models": {"rgb_noise_sigma": float(self.cfg["sensors"]["rgb_noise_sigma"]),
                              "depth_noise": "%g x distance (1 sigma)" % float(self.cfg["sensors"]["depth_noise_rel"]),
                              "depth_dropout": float(self.cfg["sensors"]["depth_dropout"]),
                              "depth_png": "16-bit, millimetres, 0 = no reading",
                              "tau": "the drives' torque readings: zero-mean noise of %g x the joint's torque limit "
                                     "(1 sigma, independent per joint and tick) plus a slowly wandering offset of at "
                                     "most %g x the limit; q and dq are exact"
                                     % (float(self.cfg["sensors"]["tau_noise_rel"]),
                                        float(self.cfg["sensors"]["tau_offset_rel"]))},
            "shift": self._shift_describe(),
            "budgets": {"program_time_s": self.program_budget_s,
                        "program_time": "the shift's wall clock minus the cell's own time "
                                        "(simulation in step, rendering in get_camera)",
                        "silence_s": float(b["silence_s"]), "frames": self.frame_budget,
                        "frames_pooled": list(CAMERA_NAMES),
                        "max_ticks_per_step": int(b["max_ticks_per_step"]),
                        "program_address_space_bytes": int(b.get("program_address_space_bytes", 8 * 1024 ** 3)),
                        "after_over": {"steps": int(b["after_over_steps"]),
                                       "requests": int(b["after_over_requests"]),
                                       "seconds": float(b["after_over_s"])}},
            "safety": dict({k: S[k] for k in ("structure_N", "self_N", "belt_N", "press_ticks",
                                              "stop_lock_s", "damage_N", "max_stops", "squeeze_N",
                                              "squeeze_ticks")},
                           damage_look="from the tick a parcel counts as damaged, every camera draws it crushed: "
                                       "darker, greyer faces crossed by dark irregular creases (board) or a scuffed, "
                                       "creased film, the waybill creased too; the mean grey level of its faces drops "
                                       "(by a fifth or more in the infeed and head cameras) and their share of edge "
                                       "pixels grows; its shape, pose and depth image do not change; the wire reports "
                                       "no damage"),
            "score": self._score_describe() if self.line else {"label_tilt_deg": float(sc["label_tilt_deg"]),
                      "max_angular_speed_rad_s": float(sc["max_angular_speed_rad_s"]),
                      "max_rel_speed_m_s": float(sc["max_rel_speed_m_s"]),
                      "rest_window_s": float(sc["rest_window_s"]),
                      "rest_clearance_max_m": float(sc["rest_clearance_max_m"]),
                      "readable": ("at the tick the parcel's centre first crosses the scan line going downstream: "
                                   "label within label_tilt_deg of vertical up; it rests on the belt (it touched "
                                   "the belt surface in at least one tick of the last rest_window_s, that tick "
                                   "included, and its lowest point is at most rest_clearance_max_m above the belt "
                                   "surface; one tick's contact never decides), turns slower than "
                                   "max_angular_speed_rad_s and moves slower than max_rel_speed_m_s relative to "
                                   "the belt (horizontal velocity); no part of the robot and no other parcel "
                                   "touches it; it has not been damaged"),
                      "duty": {"kinds": [str(k) for k in (sc.get("duty") or {}).get("kinds", [])],
                               "label_positions": [str(k) for k in (sc.get("duty") or {}).get("label_positions", [])]},
                      "classes": {"W": "in the station's duty (kind and label position at arrival), label not up",
                                  "U": "arrived label up (any kind)",
                                  "X": "outside the duty, label not up: passes untouched to the exception chute"},
                      "credit": "W readable - U not readable - lost (any class)"},
        }
        self._describe = _jsonable(out)
        return json.loads(json.dumps(self._describe))

    READABLE_TEXT = ("at the tick the parcel's centre first crosses the scan line going downstream: label within "
                     "label_tilt_deg of vertical up; it rests on the belt (it touched the belt surface in at least one "
                     "tick of the last rest_window_s, that tick included, and its lowest point is at most "
                     "rest_clearance_max_m above the belt surface; one tick's contact never decides), turns slower than "
                     "max_angular_speed_rad_s and moves slower than max_rel_speed_m_s relative to the belt (horizontal "
                     "velocity); no part of the robot and no other parcel touches it; it has not been damaged")

    def _shift_describe(self):
        if not self.line:
            return {"duration_s": self.duration}
        return {"duration_s": self.duration,
                "end": "the shift ends at duration_s, or at the end of the tick in which the last parcel of its list "
                       "is settled, whichever comes first",
                "arrivals": ("one parcel of the shift's list in the station at a time: the first is set down at the "
                             "shift's first tick, each next one at the first tick after the one before it is settled "
                             "(its centre crossed the scan line going downstream, it fell off the belt, or it was "
                             "damaged); set down at rest %g m above the belt on the belt's centre line, upstream of "
                             "the work window, at any yaw" % SET_DOWN_HEIGHT_M),
                "list": ("the list holds as many parcels as fit into duration_s at the station's rated cycle: the "
                         "belt's ride from the set-down to the scan line plus %g s per parcel"
                         % float(self.cfg["line"]["shifts"]["rated_handling_s"])),
                "due": ("each parcel is due at the scan line by its set-down time plus its free ride (from where it "
                        "was set down to the scan line at the shift's belt speed) plus due_margin_s: the station's "
                        "rated cycle allows it that much delay; a parcel that crosses later is not readable"),
                "due_margin_s": float(self.score_cfg["due_margin_s"]),
                "belt": ("one speed for the whole shift, along the line's travel; on an indexing line the belt "
                         "stands while the centre of the parcel in the station is inside the line's indexing zone "
                         "and runs again when it has left that zone")}

    def _score_describe(self):
        sc = self.score_cfg
        return {"label_tilt_deg": float(sc["label_tilt_deg"]),
                "max_angular_speed_rad_s": float(sc["max_angular_speed_rad_s"]),
                "max_rel_speed_m_s": float(sc["max_rel_speed_m_s"]),
                "rest_window_s": float(sc["rest_window_s"]),
                "rest_clearance_max_m": float(sc["rest_clearance_max_m"]),
                "readable": self.READABLE_TEXT + "; and it crossed in time: at the latest at its due time (shift.due)",
                "duty": {"kinds": [str(k) for k in (sc.get("duty") or {}).get("kinds", [])],
                         "label_positions": [str(k) for k in (sc.get("duty") or {}).get("label_positions", [])]},
                "classes": {"W": "arrived with its label not up (any kind, any label position)",
                            "U": "arrived label up (any kind)"},
                "done": "a parcel of the list is done when it was judged at the scan line, fell off the belt or was "
                        "damaged; a parcel not done when the shift ends (never set down, or in the station and not "
                        "across) costs nothing and earns nothing",
                "lost": "a parcel that fell off the belt or was damaged",
                "credit": "W readable - U done and not readable - lost",
                "shift_score": "max(0, credit) / (number of W parcels in the list)"}

    def _state(self, consume=True, true_tau=False):
        """The robot's state as the wire gives it: ``tau`` is the torque sensor's reading (noise and offset,
        sensors.TorqueSensor); ``true_tau``: the true motor torques (the privileged state)."""
        w = self.world
        gs = w.gripper_state()
        stop = self.watch.state()
        noise = None if true_tau else (lambda x: self.tau_sensor.read(x, int(w.n_ticks), float(w.time)))
        q, qd, tau = w.drives.readings(w.data, noise)      # the drives' readings, in command coordinates
        f = w._frames
        per = lambda x, n=6: {k: _r(np.asarray(x)[w.arm_slices[k]], n) for k in ARM_KEYS}  # noqa: E731
        return {
            "t": round(float(w.time), 6),
            "q": per(q), "dq": per(qd), "tau": per(tau, 4),
            "frame": {k: {fld: _r(getattr(f, fld)[w.arm_slices[k]]) for fld in REGISTER_FIELDS} for k in ARM_KEYS},
            "ee": {"command": _r(gs.command, 4), "opening_m": self._openings(),
                   "object_detected": [bool(v) for v in self.gripper_status.detected]},
            "stop": stop,
            "frames_left": int(self.cams.frames_left),
            "program_time_left": round(max(0.0, self.program_budget_s - self.program_time()), 3),
            "shift_over": bool(w.done),
            "over_reason": w.over_reason,
        }

    def _openings(self, rounded=True):
        """Each end effector's opening (``opening_gaps``)."""
        w = self.world
        g = opening_gaps(w.model, w.data, w.binding)
        return [round(x, 4) for x in g] if rounded else g

    def get_state(self):
        return self._state(consume=True)

    def step(self, frames=None, ee=None, n=1):
        w = self.world
        self.step_calls += 1
        n = max(1, min(int(n), int(self.cfg["budgets"]["max_ticks_per_step"])))
        refused = None
        if frames is not None or ee is not None:
            if self.watch.stopped:
                refused = "locked_out" if self.watch.locked_out else "protective_stop"
                self.refused_calls += 1
            else:
                if frames:
                    h = self._hold.copy()
                    rb = w.binding
                    for k, arm in frames.items():
                        if arm is None:
                            continue
                        sl = w.arm_slices[k]
                        for fld in REGISTER_FIELDS:
                            x = quantise(arm[fld], rb.reg_lo[fld][sl], rb.reg_hi[fld][sl], rb.bits[fld][sl])
                            getattr(h, fld)[sl] = x
                    self._hold = h
                if ee is not None:
                    self._grip_hold = np.clip(np.asarray(ee, float).reshape(2), 0.0, 1.0)
        ran = 0
        if not w.done:
            for _ in range(n):
                if w.done:
                    break
                w.step_frames(self._hold, self._grip_hold)
                ran += 1
        out = self._state(consume=True)
        out["ticks"] = ran
        out["refused"] = refused
        return out

    def get_camera(self, name, depth=False):
        if name not in self.cams.specs:
            return {"error": "bad_params", "detail": "unknown camera %r (cameras: %s)"
                    % (str(name)[:WORD_MAX], ", ".join(CAMERA_NAMES))}
        try:
            return self.cams.get(name, bool(depth))
        except NoFramesLeft:
            return {"error": "no_frames_left"}
        except NoFrameYet:
            return {"error": "no_frame_yet"}
        except RenderError as e:
            self.log("[cell] camera %s: %s" % (name, e))
            return {"error": "camera_unavailable"}

    def finish(self):
        self._end("finished")
        return {"ok": True, "t": round(float(self.world.time), 6)}

    # ================================================================ privileged
    def get_state_privileged(self):
        w = self.world
        parcels = []
        for ps in w.truth.parcel_states():
            p = w.slots[ps.slot].parcel
            parcels.append({"i": ps.slot, "arrival": ps.arrival, "kind": ps.kind,
                            "size": list(ps.size), "mass": p.mass, "friction": p.friction,
                            "label_face": p.label_face, "label_uv": list(p.label_uv),
                            "com_offset": list(p.com_offset),
                            "pos": ps.pos, "quat": ps.quat, "linvel": ps.linvel, "angvel": ps.angvel,
                            "label_normal": ps.label_normal,
                            "label_angle_deg": math.degrees(ps.label_angle),
                            "on_belt": ps.on_belt, "touching_robot": ps.touching_robot,
                            "touching_parcel": ps.touching_parcel,
                            "damaged": ps.slot in self.watch.damaged})
        pending = [{"i": k, "t": a.t, "parcel": json.loads(json.dumps(_parcel_dict(a.parcel)))}
                   for k, a in enumerate(self.shift.arrivals) if k >= w._next_arrival]
        tcp = {k: {"pos": w.tcp_pose(k)[0], "R": w.tcp_pose(k)[1]} for k in ARM_KEYS}
        return _jsonable({"t": float(w.time), "state": self._state(consume=False, true_tau=True),
                          "parcels": parcels, "pending": pending,
                          "belt": w.truth.belt_speed(), "tcp": tcp, "station": self.installed,
                          "record_so_far": self.record.so_far(),
                          "safety": self.watch.summary(),
                          "events": w.truth.events[-200:]})

    def truth(self):
        return self.get_state_privileged()

    def reference_run(self):
        """Runs the reference program inside the cell: reference_dir/controller.py,
        run(server). The reference acts through the cell's own command path (step,
        or world.step), so the speed limit, the safety watch and the damage rule
        apply to it."""
        path = os.path.join(self.reference_dir, "controller.py") if self.reference_dir else None
        if not path or not os.path.isfile(path):
            return {"error": "no_reference", "detail": "this cell has no reference program"}
        spec = importlib.util.spec_from_file_location("msstation_reference_controller", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        t0 = time.time()
        self._ref = (t0, self.work_wall)
        try:
            result = mod.run(self)
        except ShiftOver:
            result = {"note": "stepped past the shift's end"}
        finally:
            self._ref = None
        self.reference_result = _jsonable(result)
        return _jsonable({"ok": True, "wall_s": round(time.time() - t0, 3),
                          "t": round(float(self.world.time), 4),
                          "summary": (result or {}).get("summary") if isinstance(result, dict) else None})

    # ================================================================ dispatch
    def accepts(self, method, params):
        """None when the cell takes the request as it stands (the checks of ``handle`` before anything runs), else
        the error it answers. Nothing runs and nothing is counted here."""
        method = str(method)
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return {"error": "bad_params", "detail": "params must be an object"}
        if method in PRIVILEGED_METHODS:
            return None if self.privileged else {"error": "forbidden"}
        if method not in PUBLIC_METHODS:
            return {"error": "forbidden"}
        if self.world is None:
            return {"error": "no_shift", "detail": "the shift has not started"}
        try:
            check_args(method, params, self.world.binding)
        except BadParams as e:
            return {"error": "bad_params", "detail": str(e)[:200]}
        return None

    def handle(self, method, params):
        method = str(method)
        key = method if method in KNOWN_METHODS else "_unknown"
        self.calls[key] = self.calls.get(key, 0) + 1
        live = not self.done
        try:
            return self._dispatch(method, params)
        except Exception as exc:  # noqa: BLE001 - nothing a request does may crash the wire
            hook = getattr(self, "on_no_space", None)
            if hook is not None and no_space(exc):
                # a write of the cell failed for lack of space while a program runs: the watch's steps decide
                # whose it is (the program's processes ended, the free space read again) before anything else
                self.no_space_errors = int(getattr(self, "no_space_errors", 0)) + 1
                hook(exc)
                return {"error": "internal_error"}
            self.internal_errors += 1
            if live:
                self.internal_errors_live += 1
            self.log("[cell] internal error in %s\n%s" % (method, traceback.format_exc()))
            if method in STATE_METHODS:
                self._end("internal_error")
            return {"error": "internal_error"}

    def _dispatch(self, method, params):
        if params is None:
            params = {}
        if not isinstance(params, dict):
            self.bad_params += 1
            return {"error": "bad_params", "detail": "params must be an object"}
        if method in PRACTICE_METHODS:
            if not (self.mode == "practice" and (self.allow_reset or method == "truth")):
                self.illegal_calls += 1
                return {"error": "forbidden"}
            if method == "truth":
                return self.truth()
            return self._practice_reset(params)
        if method in PRIVILEGED_METHODS:
            if not self.privileged:
                self.illegal_calls += 1
                return {"error": "forbidden"}
            return getattr(self, method)()
        if method not in PUBLIC_METHODS:
            self.illegal_calls += 1
            return {"error": "forbidden"}
        if self.world is None:
            return {"error": "no_shift", "detail": "the shift has not started"}
        try:
            params = check_args(method, params, self.world.binding)   # the boundary: nothing runs for a failing call
        except BadParams as e:
            self.bad_params += 1
            return {"error": "bad_params", "detail": str(e)[:200]}
        out = getattr(self, method)(**params)
        if isinstance(out, dict) and out.get("error") == "bad_params":
            self.bad_params += 1
        return _jsonable(out)

    def _practice_reset(self, params):
        if "package" in params:
            self.reset(params["package"])
        else:
            seed = int(params.get("seed", 0))
            prof = str(params.get("profile", "full"))
            if prof.startswith("line"):
                sh, meta = draw_line_shift(seed, self.cfg, profile="bench" if prof == "line_bench" else "full")
            else:
                sh, meta = draw_shift(seed, self.cfg, profile=prof)
            self.reset(sh, meta)
        return {"ok": True, "shift_sha256": self.shift_sha256, "duration_s": self.duration}

    # ================================================================ end of shift
    def finalize(self):
        """The shift's record (idempotent; never raises on a built cell)."""
        w = self.world
        if not w.done:
            self._end("finished")
        score = self.record.finalize()
        cams = self.cams
        rt = {n: (sorted(v)[len(v) // 2] if v else None) for n, v in cams.render_times.items()}
        summary = {
            "cell_version": CELL_VERSION,
            "shift": {"sha256": self.shift_sha256, "seed": self.shift.seed, "meta": self.meta,
                      "duration_s": self.duration, "belt_speed": self.shift.belt_speed[0][1],
                      "n_parcels": len(self.shift.arrivals)},
            "done_reason": w.over_reason, "t_end": round(float(w.time), 4), "ticks": int(w.n_ticks),
            "shift_score": score["shift_score"], "credit": score["credit"],
            "n_W": score["n_W"], "n_U": score["n_U"], "n_X": score["n_X"], "W_readable": score["W_readable"],
            "U_not_readable": score["U_not_readable"], "lost": score["lost"],
            "lost_by": score["lost_by"], "lost_by_class": score["lost_by_class"], "duty": score["duty"], "max_entry_delay_s": score["max_entry_delay_s"],
            "parcels": score["parcels"],
            "safety": self.watch.summary(),
            "parcel_damage": {str(k): v for k, v in self.watch.damaged.items()},
            "drive_protection": [[t, j] for t, j in w.protection],
            "opening_table": dict(self.opening_table),
            "frames": {"used": cams.used, "budget": cams.budget, "by_camera": dict(cams.by_camera),
                       "repeats": cams.repeats, "render_wall_s": round(cams.render_wall, 3),
                       "render_failures": cams.render_failures, "frames_lost": cams.frames_lost,
                       "render_median_s": rt, "look": self.look_name, "renderer": self._renderer_state()},
            "robot": {"bundle_sha256": self.robot_sha256(), "joints": len(w.joint_names)},
            "program_time_s": round(float(self.program_used or self.program_time()), 3),
            "program_budget_s": self.program_budget_s,
            "cell_work_s": round(self.work_wall, 3), "tick_wall_s": round(w.tick_wall, 3),
            "wall_time_s": round(float(self.wall_used), 3), "build_wall_s": round(self.build_wall_s, 3),
            "calls": dict(self.calls), "step_calls": int(self.step_calls),
            "steps_after_done": int(self.steps_after_done),
            "illegal_calls": int(self.illegal_calls), "bad_params": int(self.bad_params),
            "refused_calls": int(self.refused_calls),
            "internal_errors": int(self.internal_errors),
            "internal_errors_live": int(self.internal_errors_live),
            "privileged": self.privileged, "reference": self.reference_result,
            "safety_events": [[round(t, 3), e] for t, e in self.watch.events][:2000],
        }
        if cams.crushed:                       # the crushed looks drawn (a damaged parcel in a rendered frame)
            summary["frames"]["crushed"] = {str(k): v for k, v in cams.crushed.items()}
        if self.line:
            for k in ("setting", "not_done", "done", "list_done_t", "belt_halts", "belt_halted_s", "spawned", "late",
                      "due_margin_s"):
                summary[k] = score[k]
        return _jsonable(summary)

    def robot_sha256(self):
        """sha256 over the bundle's robot.xml and robot.json (the record's name of the installed robot)."""
        h = hashlib.sha256()
        for f in ("robot.xml", "robot.json"):
            with open(os.path.join(self.robot_dir, f), "rb") as fh:
                h.update(hashlib.sha256(fh.read()).digest())
        return h.hexdigest()

    def _renderer_state(self):
        """The filament renderer's view state for the record (dithering off, the view found, the probe tries of the
        search, the renderer's starts in this process: ``attempts``, at most 3); None otherwise."""
        lk = getattr(self.cams, "_look", None)
        if lk is None or getattr(lk, "name", "") != "filament":
            return None
        try:
            if getattr(lk, "engine", None) is None:      # no renderer: none started yet, or every start failed
                from .filament_engine import Engine
                st = Engine.start_state()
                if st is None:
                    return None
                return {"view_found": False, "dithering": None, "tries": None, "attempts": st.get("attempts")}
            v = dict(lk.engine.view_state)
        except Exception:  # noqa: BLE001 - a record of the renderer is never a scoring input
            return None
        return {"view_found": v.get("view_found"), "dithering": v.get("dithering"), "tries": len(v.get("tries") or []),
                "attempts": v.get("attempts")}

    def log_lines(self, summary=None):
        """A few lines for the service log."""
        s = summary or self.finalize()
        lines = ["shift %s (%s, %d parcels, belt %.3f m/s, %.0f s): score %.4f credit %d "
                 "(W %d readable %d, U %d not readable %d, X %d, lost %d) end %s"
                 % (s["shift"]["sha256"][:12], s["shift"]["meta"].get("belt_class", "?"),
                    s["shift"]["n_parcels"], s["shift"]["belt_speed"], s["shift"]["duration_s"],
                    s["shift_score"], s["credit"], s["n_W"], s["W_readable"], s["n_U"],
                    s["U_not_readable"], s["n_X"], s["lost"], s["done_reason"]),
                 "  stops %d locked_out %s peaks %s frames %d/%d program %.1f s cell %.1f s"
                 % (s["safety"]["protective_stop_count"], s["safety"]["locked_out"],
                    s["safety"]["peak_force_N"], s["frames"]["used"], s["frames"]["budget"],
                    s["program_time_s"], s["cell_work_s"])]
        for r in s["parcels"]:
            lines.append("  #%02d %s %-5s %-10s arr %.2f scan %s readable %s %s lost %s"
                         % (r["i"], r["cls"], r["kind"], r["label_position"], r["t_arrival"],
                            None if r["scan"] is None else r["scan"]["t"], r["readable"],
                            ",".join(r["failed"]), r["lost_reason"]))
        return lines


def _parcel_dict(p):
    from dataclasses import asdict
    return asdict(p)
