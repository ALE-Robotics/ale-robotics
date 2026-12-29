"""``ParcelCell``: a dual-arm robot (a robot bundle, ``robotbundle``) at a conveyor carrying a parcel stream.

Compiled once at construction; ``reset(shift)`` and every spawn only write
model / data fields. One ``step`` is one 20 ms control tick of ten 2 ms
physics steps.

    cell = ParcelCell(CellConfig(robot="<bundle dir>"))
    cell.reset(shift)
    while not cell.done:
        cell.step(q_target, grip2)              # position command with the drives' hold gains
        cell.step_frames(frames, grip2)         # or one drive frame per joint (p, v, kp, kd, tau)

The robot stands at the mount its bundle states, on a riser box on the floor;
the station's head camera hangs on its own bracket. Joint vectors are in the
bundle's joint order (left arm then right arm, base to tip).

Tick order: (1) belt command for the current shift time, slab wrap, idle
slots pinned in the parking area, due arrivals spawned at the entry (FIFO; an
arrival waits while the entry is occupied or no slot is free); (2) arm and
gripper commands (through the command gate, when one is set: a protective
stop replaces them); (3) ten physics steps; (4) truth bookkeeping: line
crossings, falls, exits (parcels past the exit line or fallen are removed);
(5) the tick listeners (the task cell's safety watch, sensors and record),
in the order they were added. Whoever calls ``step`` passes through (2) and
(5).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import mujoco
import numpy as np

from . import _geom
from . import robotbundle as _rb
from .robotbundle import ARM_KEYS, REGISTER_FIELDS, BundleError, RobotInfo, bind, robot_spec
from .sensors import (DEFAULT_CAMERAS, CameraRig, GripperState, JointState)
from .station import (BELT_HARDWARE, BELT_PROBES, STRUCTURE, WRAP_PERIOD,
                      StationConfig, add_station, belt_ctrl_for_speed, station_placement)
from .stream import Arrival, Parcel, Shift

__all__ = ["CellConfig", "ParcelCell", "CONTROL_DT", "PHYSICS_DT",
           "apply_solver", "Frames", "HEAD_CAMERA"]

PHYSICS_DT = 0.002
SET_DOWN_HEIGHT_M = 0.002          # a parcel is set down at rest this far above the belt
CONTROL_DT = 0.02
N_SUBSTEPS = 10
PARCEL_RGBA = (0.72, 0.55, 0.38, 1.0)          # kraft
_PLACEHOLDER_HALF = (0.12, 0.09, 0.045)        # compile-time slot (soft topology)


_INTEGRATORS = {"euler": mujoco.mjtIntegrator.mjINT_EULER,
                "rk4": mujoco.mjtIntegrator.mjINT_RK4,
                "implicit": mujoco.mjtIntegrator.mjINT_IMPLICIT,
                "implicitfast": mujoco.mjtIntegrator.mjINT_IMPLICITFAST}
_CONES = {"pyramidal": mujoco.mjtCone.mjCONE_PYRAMIDAL,
          "elliptic": mujoco.mjtCone.mjCONE_ELLIPTIC}


# the station's head camera on its own bracket (station frame): the camera's pose, its housing box (collision,
# drawn) and the rod it hangs from (collision, drawn)
HEAD_CAMERA = {"pos": [0.15, 0.0, 1.32], "xyaxes": [0.0, -1.0, 0.0, 0.8, 0.0, 0.6], "fovy_deg": 66.0,
               "housing": {"centre": [0.078, 0.0, 1.3045], "half_size": [0.0866, 0.044, 0.0425]},
               "rod": {"centre": [0.16, 0.0, 1.8835], "half_size": [0.015, 0.015, 0.5365]}}



@dataclass
class Frames:
    """One drive frame per joint (bundle joint order): position, speed, stiffness, damping, feed-forward torque."""
    p: np.ndarray
    v: np.ndarray
    kp: np.ndarray
    kd: np.ndarray
    tau: np.ndarray

    def copy(self) -> "Frames":
        return Frames(self.p.copy(), self.v.copy(), self.kp.copy(), self.kd.copy(), self.tau.copy())


_OPTION_DEFAULTS = None


def _reset_options(spec: mujoco.MjSpec) -> None:
    """The station owns the simulation options: every option field back to MuJoCo's default, then the station's
    timestep and its base solver (the configuration's solver block is written after the compile)."""
    global _OPTION_DEFAULTS
    if _OPTION_DEFAULTS is None:
        fresh = mujoco.MjSpec().option
        _OPTION_DEFAULTS = {}
        for k in dir(fresh):
            if k.startswith("_"):
                continue
            v = getattr(fresh, k)
            if callable(v):
                continue
            _OPTION_DEFAULTS[k] = np.array(v).copy() if isinstance(v, np.ndarray) else v
    for k, v in _OPTION_DEFAULTS.items():
        try:
            setattr(spec.option, k, v.copy() if isinstance(v, np.ndarray) else v)
        except (AttributeError, TypeError):
            pass
    spec.option.timestep = PHYSICS_DT
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    spec.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    spec.option.impratio = 10.0


def apply_solver(m: mujoco.MjModel, opts: dict | None) -> None:
    """Write solver options into a compiled model (None: keep the model's)."""
    for k, v in (opts or {}).items():
        if k == "integrator":
            m.opt.integrator = _INTEGRATORS[str(v)]
        elif k == "cone":
            m.opt.cone = _CONES[str(v)]
        elif k in ("impratio", "tolerance", "ls_tolerance", "noslip_tolerance"):
            setattr(m.opt, k, float(v))
        elif k in ("iterations", "ls_iterations", "noslip_iterations"):
            setattr(m.opt, k, int(v))
        else:
            raise ValueError(f"unknown solver option {k!r}")


def _park_pos(i: int) -> tuple:
    """Parking spot of idle slot i: below the floor box (no contact,
    hidden from the cameras by the floor)."""
    return (-2.0 + 0.9 * i, -2.5, -0.8)


@dataclass(frozen=True)
class CellConfig:
    robot: object = None
    """The robot bundle's directory (``robotbundle``) or its loaded ``RobotInfo``; required."""
    station: StationConfig = field(default_factory=StationConfig)
    n_slots: int = 6
    lines: tuple = (("scan", 0.80),)
    """Named lines across the belt (y positions); crossings are logged. The
    exit line (station.exit_y) is always logged as "exit"."""
    cameras: tuple = DEFAULT_CAMERAS
    target_slew_rad_s: float | tuple | None = None
    """Optional per-joint limit on how fast the applied position register
    may move (rad/s, scalar or one value per joint). None = off."""
    soft_finger_pads: bool = True
    """Compliant, high-friction end-effector pads (solref 0.005 1, mu 1.8):
    the pad geoms the bundle names."""
    belt_speed_compensation: bool = True
    home: tuple | dict | None = None
    """Start posture (one value per joint, or a {joint: angle} dict over the
    bundle's park posture). None = the bundle's park posture."""
    settle_s: float = 0.3                 # arms settle at home in reset
    entry_clearance: float = 0.06         # extra clearance at the entry (m)
    # contact / solver settings: torsional pad friction (condim 4) and
    # impratio 100 keep a held parcel from creeping and turning in the pads
    pad_solref: float = 0.005
    pad_condim: int = 4
    pad_friction: float = 1.8
    impratio: float = 100.0
    noslip_iterations: int = 0
    head_camera: dict | None = None
    """The station's head camera and its bracket (None: ``HEAD_CAMERA``)."""
    site: dict | None = None
    """The site's public facts (``site_public.json``: the bay, the plate, the riser rule, the keep-outs; None: the
    package's file)."""
    install_check: bool = True
    """Check at construction that the robot can be installed (``install.check`` at zero clearance, and no contact
    of the robot with the station at park); False: tooling only."""
    riser: bool = True
    """Stand the robot on a riser box of the mount's riser height."""
    midphase: bool | None = None
    """The collision midphase: None = on wherever no geom size is written at run time (a shift's world without
    spare slots), False = off."""
    monitor_substeps: bool = False
    """Instrument every 2 ms physics step: peak contact forces of the robot
    on station structure, on the moving belt surface, arm on arm, arm on the
    base, end effector on parcel (``monitor.ContactMonitor``). Off by
    default (cost about 5-10 % of the physics time)."""
    solver: dict | None = None
    """Solver options written into the compiled model's ``opt`` after the
    fields above (keys:
    integrator, cone, impratio, iterations, ls_iterations,
    noslip_iterations, tolerance). None = the station's base options."""
    finger_pad: dict | None = None
    """Overrides of the finger pad values {"solref": [t, d], "condim": n,
    "friction": mu} (used when ``soft_finger_pads``). None = the fields
    pad_solref (damping ratio 1), pad_condim and pad_friction."""
    parcel_contact: dict | None = None
    """Overrides of the parcel models' contact values: {"rigid": {solimp,
    solref}, "soft_geom": {...}, "soft_pad": {...}} (see ``_geom``)."""


@dataclass
class _Slot:
    active: bool = False
    arrival: int = -1          # index into shift.arrivals
    parcel: Parcel | None = None
    t_spawn: float = 0.0
    prev_y: float = 0.0
    uid: int = -1              # running parcel number within the shift


class ParcelCell:
    """The simulator. ``model`` / ``data`` are public for tooling but a
    controller under test should only see ``sensors`` quantities
    (``joint_state``, ``gripper_state``, ``render``)."""

    def __init__(self, config: CellConfig | None = None):
        self.cfg = cfg = config or CellConfig()
        if not cfg.robot:
            raise BundleError("the cell needs a robot bundle (CellConfig.robot)")
        self.robot_info = cfg.robot if isinstance(cfg.robot, RobotInfo) else _rb.load_bundle(cfg.robot)
        self.station = st = cfg.station
        # the conveyor as installed (``installed``): where its lines are along it, its travel, its heights
        self.placement = station_placement(st)
        self.travel = np.array(self.placement.travel, float)
        self.n_slots = int(cfg.n_slots)
        self.spec = self._build_spec()
        self.spec.compiler.usethread = False          # the compiler's mesh threads (one per mesh, up to the CPUs): off
        self.model = m = self.spec.compile()
        # rule 2 (station.py): the midphase BVH is baked at compile time; it stays on only where no geom size is
        # written at run time (``_midphase_ok``) and the configuration allows it
        mp = cfg.midphase
        if not (self._midphase_ok() and (mp is None or bool(mp))):
            m.opt.disableflags |= mujoco.mjtDisableBit.mjDSBL_MIDPHASE
        assert abs(m.opt.timestep - PHYSICS_DT) < 1e-12
        self.data = mujoco.MjData(m)
        self.tick_listeners: list = []
        """Callables f(cell) run after every tick's physics and truth."""
        self.settle_listeners: list = []
        """Callables f(cell, k) run after each settle tick of ``reset``; k is
        the tick's index relative to the shift's start (the last settle tick
        is 0: its end state is the state at t = 0)."""
        self.command_gate = None
        """None or a callable gate(cell, q, grip) -> (q, grip): may replace
        the tick's commands (a protective stop holds them)."""
        self.n_ticks = 0

        name2id = mujoco.mj_name2id
        G, B, J, S, A = (mujoco.mjtObj.mjOBJ_GEOM, mujoco.mjtObj.mjOBJ_BODY,
                         mujoco.mjtObj.mjOBJ_JOINT, mujoco.mjtObj.mjOBJ_SITE,
                         mujoco.mjtObj.mjOBJ_ACTUATOR)
        self._gid = lambda n: name2id(m, G, n)

        # ---- robot: everything from the bundle's descriptor ----
        self.binding = rb = bind(m, self.robot_info, self._robot_names,
                                 station_codes=bool(getattr(self.robot_info.drives_factory, "station_codes", False)))
        self.joint_names = rb.joint_names
        self.n_joints = nj = len(rb.joint_names)
        self.arm_slices = dict(rb.arm_slices)
        self._arm_aid = rb.aid.copy()
        self._arm_jid = rb.jid.copy()
        self._arm_qadr = rb.qadr.copy()
        self._arm_dadr = rb.dadr.copy()
        self._ctrl_lo = rb.p_lo.copy()
        self._ctrl_hi = rb.p_hi.copy()
        from . import drives as _drives
        self.drives = _drives.make(self)
        self.hold_kp = self.drives.hold_kp.copy()
        self.hold_kd = self.drives.hold_kd.copy()
        self.protection = []
        """[(t, joint)]: drive modules that tripped (thermal or overspeed); the shift ends at the first."""
        self._grip_aid = rb.ee_aid.copy()
        self._grip_on = self._grip_aid >= 0
        self._grip_ctrl = rb.ee_ctrl.copy()
        self._grip_driver = []
        for k in ARM_KEYS:
            ee = self.robot_info.arms[k].ee
            if ee.get("driver_joint"):
                j = name2id(m, J, str(ee["driver_joint"]))
                lo, hi = (float(v) for v in ee.get("driver_range", m.jnt_range[j]))
                self._grip_driver.append((int(m.jnt_qposadr[j]), lo, hi))
            else:
                self._grip_driver.append(None)
        self.home = self.robot_info.park.copy()
        if isinstance(cfg.home, dict):
            for k, v in cfg.home.items():
                self.home[list(self.joint_names).index(k)] = float(v)
        elif cfg.home is not None:
            self.home = np.asarray(cfg.home, float).reshape(nj).copy()
        self._tcp_sid = {k: rb.tool_sid[k] for k in ARM_KEYS}

        # end-effector pads (compliant, high friction)
        if cfg.soft_finger_pads:
            fp = dict({"solref": (float(cfg.pad_solref), 1.0),
                       "condim": int(cfg.pad_condim),
                       "friction": float(cfg.pad_friction)},
                      **(cfg.finger_pad or {}))
            for k in ARM_KEYS:
                for gid in rb.pad_geoms[k]:
                    m.geom_solref[gid] = tuple(float(v) for v in fp["solref"])
                    m.geom_condim[gid] = int(fp["condim"])
                    m.geom_friction[gid][0] = float(fp["friction"])
        m.opt.impratio = float(cfg.impratio)
        m.opt.noslip_iterations = int(cfg.noslip_iterations)
        apply_solver(m, cfg.solver)

        # ---- robot geom set (collision geoms of the bundle's bodies) ----
        self._robot_body = rb.robot_body.copy()
        self.robot_geoms = np.array([
            g for g in range(m.ngeom)
            if self._robot_body[m.geom_bodyid[g]]
            and (m.geom_contype[g] or m.geom_conaffinity[g])])
        # robot collision geoms that can move (not welded to the world)
        self.robot_moving_geoms = np.array([
            g for g in self.robot_geoms if m.body_weldid[m.geom_bodyid[g]] != 0])

        # ---- belt ----
        self._belt_aid = name2id(m, A, "belt_drive")
        self._slab_qadr = m.jnt_qposadr[name2id(m, J, "belt_slide")]
        self._slab_dadr = m.jnt_dofadr[name2id(m, J, "belt_slide")]
        self._belt_surface = self._gid("belt_surface")
        self.belt_geoms = np.array([g for g in (self._gid(n) for n in
                                                BELT_HARDWARE) if g >= 0])
        self.structure_geoms = np.array([g for g in (self._gid(n) for n in
                                                     STRUCTURE + tuple(
                                                         str(h[0]) for h in
                                                         st.hardware))
                                         if g >= 0], dtype=int)
        self.probe_geoms = np.array([self._gid(n) for n in BELT_PROBES]) \
            if (st.frame_probes and not st.solid_frame) else np.zeros(0, int)

        # ---- parcel slots ----
        K = self.n_slots
        self._slot_bid = np.array([name2id(m, B, f"parcel{i}") for i in range(K)], dtype=int)
        self._slot_qadr = np.array([m.jnt_qposadr[name2id(m, J, f"parcel{i}_free")]
                                    for i in range(K)], dtype=int)
        self._slot_dadr = np.array([m.jnt_dofadr[name2id(m, J, f"parcel{i}_free")]
                                    for i in range(K)], dtype=int)
        self._slot_sid = np.array([name2id(m, S, f"parcel{i}_label_site")
                                   for i in range(K)], dtype=int)
        self._slot_g = [self._slot_geoms(i) for i in range(K)]
        for i in range(K):
            self._check_slot_geoms(i)
        self._post_compile()
        self.parcel_geom_slot = np.full(m.ngeom, -1, dtype=int)
        for i in range(K):
            for g in range(m.ngeom):
                if m.geom_bodyid[g] == self._slot_bid[i]:
                    self.parcel_geom_slot[g] = i
        self._geom_is_robot = np.zeros(m.ngeom, bool)
        self._geom_is_robot[self.robot_geoms] = True
        self._geom_is_belt = np.zeros(m.ngeom, bool)
        self._geom_is_belt[self.belt_geoms] = True
        self._geom_is_probe = np.zeros(m.ngeom, bool)
        self._geom_is_probe[self.probe_geoms] = True

        # compile-time copy of every slot field written at run time: reset
        # restores it, so a replay never depends on earlier episodes
        self._slot_snapshot = self._snapshot_slot_fields()

        self.cameras = CameraRig(m, cfg.cameras) if cfg.cameras else None
        self.lines = tuple((str(n), float(y)) for n, y in cfg.lines) + \
            (("exit", float(st.exit_y)),)
        if cfg.target_slew_rad_s is None:
            self._slew = None
        else:
            self._slew = np.broadcast_to(
                np.asarray(cfg.target_slew_rad_s, float), (nj,)).copy()
        # limiter instrumentation: ticks in which the slew limit changed the
        # applied target, and the largest excess (rad/s above the limit)
        self.n_slew_clip_ticks = 0
        self.slew_clip_max_excess = 0.0
        self.monitor = None
        if cfg.monitor_substeps:
            from .monitor import ContactMonitor
            self.monitor = ContactMonitor(self)

        from .truth import Truth
        self.truth = Truth(self)
        self.shift: Shift | None = None
        self.reset(Shift(arrivals=(), duration=0.0))

    # ================================================================
    # build
    # ================================================================
    def _robot_station_spec(self) -> mujoco.MjSpec:
        """The robot (its bundle at its mount) and the station: the station's options, lights and visual settings,
        the belt, the head camera on its bracket and the robot's riser."""
        spec, self._robot_names = robot_spec(self.robot_info)
        _reset_options(spec)
        spec.modelname = "dual_arm_parcel_station"
        hl = spec.visual.headlight
        hl.ambient, hl.diffuse = [0.4, 0.4, 0.42], [0.7, 0.7, 0.7]
        add_station(spec, self.station)
        add_head_camera(spec, self.cfg.head_camera or HEAD_CAMERA)
        if self.cfg.riser and self.robot_info.riser_height > 0:
            add_riser(spec, self.robot_info)
        self._explicit_inertia = spec.compiler.inertiafromgeom == mujoco.mjtInertiaFromGeom.mjINERTIAFROMGEOM_FALSE
        if self._explicit_inertia:
            # a bundle compiled without inertia from geoms: the station's moving bodies state theirs
            _box_inertial(spec.body("belt_slab"), spec.geom("belt_surface"))
        return spec

    def _build_spec(self) -> mujoco.MjSpec:
        spec = self._robot_station_spec()
        w = spec.worldbody
        for i in range(self.n_slots):
            self._add_slot_body(w, i)
            if self._explicit_inertia:
                _box_inertial(spec.body(f"parcel{i}"), spec.geom(f"parcel{i}_geom"), mass=0.8)
        return spec

    def _add_slot_body(self, w, i: int, pos=None) -> None:
        """A run-time-written parcel slot body (placeholder fields)."""
        ph = _PLACEHOLDER_HALF
        rgba_pad = [c * 0.95 for c in PARCEL_RGBA[:3]] + [1.0]
        body = w.add_body(name=f"parcel{i}",
                          pos=list(self._park(i) if pos is None else pos))
        body.add_freejoint(name=f"parcel{i}_free")
        # collision pair (the soft topology holds both: box + pad)
        body.add_geom(name=f"parcel{i}_geom", type=mujoco.mjtGeom.mjGEOM_BOX,
                      size=[ph[0], ph[1], ph[2] * 0.85], mass=0.72,
                      rgba=list(PARCEL_RGBA), friction=[0.7, 0.01, 0.0003],
                      solimp=_geom.SOFT_GEOM["solimp"],
                      solref=_geom.SOFT_GEOM["solref"], group=3)
        body.add_geom(name=f"parcel{i}_pad",
                      type=mujoco.mjtGeom.mjGEOM_ELLIPSOID,
                      size=[ph[0] * 0.92, ph[1] * 0.92, ph[2]], mass=0.08,
                      rgba=rgba_pad, friction=[0.7, 0.01, 0.0003],
                      solimp=_geom.SOFT_PAD["solimp"],
                      solref=_geom.SOFT_PAD["solref"], group=3)
        # visual twins
        body.add_geom(name=f"parcel{i}_geom_visual",
                      type=mujoco.mjtGeom.mjGEOM_BOX,
                      size=[ph[0], ph[1], ph[2] * 0.85], mass=0,
                      rgba=list(PARCEL_RGBA), contype=0, conaffinity=0,
                      group=0)
        body.add_geom(name=f"parcel{i}_pad_visual",
                      type=mujoco.mjtGeom.mjGEOM_ELLIPSOID,
                      size=[ph[0] * 0.92, ph[1] * 0.92, ph[2]], mass=0,
                      rgba=rgba_pad, contype=0, conaffinity=0, group=0)
        # label: white sheet + two dark code blocks + centre site
        n = _geom.FACE_NORMALS[1]
        pos = n * (ph[2] + _geom.LABEL_T)
        body.add_geom(name=f"parcel{i}_label", type=mujoco.mjtGeom.mjGEOM_BOX,
                      pos=pos.tolist(),
                      size=[ph[0] * 0.62, ph[1] * 0.62, _geom.LABEL_T],
                      rgba=[0.97, 0.97, 0.95, 1], contype=0, conaffinity=0,
                      mass=0, group=0)
        for nm in ("label_qr", "label_bar"):
            body.add_geom(name=f"parcel{i}_{nm}",
                          type=mujoco.mjtGeom.mjGEOM_BOX,
                          pos=(pos + [0.02, 0.02, 0]).tolist(),
                          size=[0.02, 0.02, _geom.LABEL_T],
                          rgba=[0.08, 0.08, 0.08, 1], contype=0,
                          conaffinity=0, mass=0, group=0)
        body.add_site(name=f"parcel{i}_label_site", pos=pos.tolist(),
                      zaxis=n.tolist(), size=[0.005] * 3, group=4)

    # ---- slot geoms (overridden by the per-shift world) ----
    _SLOT_GEOM_NAMES = ("geom", "pad", "geom_visual", "pad_visual", "label",
                        "label_qr", "label_bar")

    def _slot_geoms(self, i: int) -> dict:
        """{role: geom id} of slot i (the fields run-time writes touch)."""
        return {n: self._gid(f"parcel{i}_{n}") for n in self._SLOT_GEOM_NAMES}

    def _check_slot_geoms(self, i: int) -> None:
        m = self.model
        g = self._slot_g[i]
        assert min(g.values()) >= 0
        for n in ("label", "label_qr", "label_bar"):
            # rule 1: run-time geom_pos writes need sameframe != 1
            assert m.geom_sameframe[g[n]] != 1, n
        for n in ("geom", "pad", "geom_visual", "pad_visual"):
            # never inertia-framed: a com_offset write must not move them
            assert m.geom_sameframe[g[n]] in (0, 1, 3), n

    def _park(self, i: int) -> tuple:
        """Parking spot of idle slot i."""
        return _park_pos(i)

    def _post_compile(self) -> None:
        """Hook after slot discovery, before the compile-time snapshot."""
        return None

    def _midphase_ok(self) -> bool:
        """The generic simulator writes its slots' geom sizes at run time: no midphase."""
        return False

    _SLOT_GEOM_FIELDS = ("geom_size", "geom_pos", "geom_friction",
                         "geom_solref", "geom_solimp", "geom_rbound", "geom_aabb")
    _SLOT_BODY_FIELDS = ("body_mass", "body_inertia", "body_iquat", "body_ipos")
    _SLOT_SITE_FIELDS = ("site_pos", "site_quat")

    def _snapshot_slot_fields(self) -> dict:
        m = self.model
        gids = np.array(sorted({g for d in self._slot_g for g in d.values()}), dtype=int)
        snap = {"gids": gids}
        for f in self._SLOT_GEOM_FIELDS:
            snap[f] = getattr(m, f)[gids].copy()
        for f in self._SLOT_BODY_FIELDS:
            snap[f] = getattr(m, f)[self._slot_bid].copy()
        for f in self._SLOT_SITE_FIELDS:
            snap[f] = getattr(m, f)[self._slot_sid].copy()
        return snap

    def _restore_slot_fields(self) -> None:
        m, s = self.model, self._slot_snapshot
        for f in self._SLOT_GEOM_FIELDS:
            getattr(m, f)[s["gids"]] = s[f]
        for f in self._SLOT_BODY_FIELDS:
            getattr(m, f)[self._slot_bid] = s[f]
        for f in self._SLOT_SITE_FIELDS:
            getattr(m, f)[self._slot_sid] = s[f]

    # ================================================================
    # reset
    # ================================================================
    def reset(self, shift: Shift) -> None:
        """Start a shift: robot at home (grippers open), every slot parked,
        belt at the shift's initial speed, arms settled for ``settle_s``; the
        shift clock (``time``) then starts at 0."""
        m, d = self.model, self.data
        self.shift = shift
        self._restore_slot_fields()
        mujoco.mj_setConst(m, d)
        mujoco.mj_resetData(m, d)
        d.qpos[self._arm_qadr] = self.home
        self._frames = self.hold_frames(self.home)
        self._q_applied = self._frames.p.copy()
        self.drives.reset(self.home)
        self.protection = []
        self._grip_cmd = np.zeros(2)
        d.ctrl[self._grip_aid[self._grip_on]] = self._grip_ctrl[self._grip_on, 0]
        self.slots = [_Slot() for _ in range(self.n_slots)]
        self._pin_parked()
        self._next_arrival = 0
        self._n_spawned = 0
        self._belt_cmd = shift.speed_at(0.0)
        d.ctrl[self._belt_aid] = belt_ctrl_for_speed(
            self._belt_cmd, self.cfg.belt_speed_compensation)
        mujoco.mj_forward(m, d)
        n_settle = int(round(self.cfg.settle_s / CONTROL_DT))
        for k in range(n_settle):
            self._wrap_slab()
            self._pin_parked()
            for _ in range(N_SUBSTEPS):
                self.drives.substep(m, d)
                mujoco.mj_step(m, d)
            for fn in self.settle_listeners:
                fn(self, k + 1 - n_settle)      # tick index; 0 = the shift's t = 0
        d.time = 0.0
        self.n_ticks = 0
        self.n_slew_clip_ticks = 0
        self.slew_clip_max_excess = 0.0
        if getattr(self, "monitor", None) is not None:
            self.monitor.reset()
        self.truth.reset()

    # ================================================================
    # stepping
    # ================================================================
    @property
    def time(self) -> float:
        """Shift clock (s)."""
        return float(self.data.time)

    @property
    def done(self) -> bool:
        """The shift's duration is over and no parcel remains active or due."""
        return (self.time >= self.shift.duration - 1e-9
                and self._next_arrival >= len(self.shift.arrivals)
                and not any(s.active for s in self.slots))

    # ---- drives ----
    def hold_frames(self, q) -> Frames:
        """Frames that hold the joint posture q (joint coordinates) with the drives' hold gains."""
        return self.drives.hold(np.asarray(q, float).reshape(self.n_joints))

    def _write_drives(self, f: Frames) -> None:
        """The tick's frames to the drives (``drives``)."""
        self.drives.write(f)

    def _substeps(self) -> None:
        m, d = self.model, self.data
        mon = self.monitor
        if mon is not None:
            mon.begin_tick()
        for _ in range(N_SUBSTEPS):
            new = self.drives.substep(m, d)
            if new:
                names = list(getattr(self.drives, "tripped_names", []))
                for j in names[len(self.protection):]:
                    self.protection.append((round(float(d.time), 4), j))
            mujoco.mj_step(m, d)
            if mon is not None:
                mon.substep()
        if mon is not None:
            mon.end_tick(self.time)

    def step(self, q_target, grip=(0.0, 0.0)) -> None:
        """One 20 ms control tick holding position targets with the drives' hold gains. ``q_target``: one target
        per joint (rad, bundle joint order) or a {joint name: target} dict (missing joints keep their previous
        target). ``grip``: 2 values, 0 = open .. 1 = closed (left, right)."""
        q = self._target_vector(q_target)
        self.step_frames(self.hold_frames(q), grip)

    def step_frames(self, frames: Frames, grip=(0.0, 0.0)) -> None:
        """One 20 ms control tick with one drive frame per joint (``Frames``)."""
        m, d = self.model, self.data
        self._pre_tick()
        f = frames.copy()
        g = np.asarray(grip, float).reshape(2)
        if self.command_gate is not None:
            f, g = self.command_gate(self, f, g)
        q = np.clip(f.p, self._ctrl_lo, self._ctrl_hi)
        if self._slew is not None:
            dq = self._slew * CONTROL_DT
            step = q - self._q_applied
            exc = np.abs(step) - dq
            if np.any(exc > 1e-12):
                self.n_slew_clip_ticks += 1
                self.slew_clip_max_excess = max(
                    self.slew_clip_max_excess,
                    float(np.max(exc / CONTROL_DT)))
            q = self._q_applied + np.clip(step, -dq, dq)
        self._q_applied = q
        f.p = q
        self._frames = f
        self._write_drives(f)
        g = np.clip(g, 0.0, 1.0)
        self._grip_cmd = g
        lo, hi = self._grip_ctrl[:, 0], self._grip_ctrl[:, 1]
        on = self._grip_on
        d.ctrl[self._grip_aid[on]] = (lo + (hi - lo) * g)[on]
        self._substeps()
        self.n_ticks += 1
        self.truth._post_tick()
        for fn in self.tick_listeners:
            fn(self)

    def hold(self) -> None:
        """One tick holding the current frames."""
        f = self._frames.copy()
        f.p = self._q_applied.copy()
        self.step_frames(f, self._grip_cmd)

    def _target_vector(self, q_target) -> np.ndarray:
        if isinstance(q_target, dict):
            to_joint = getattr(self.drives, "joint_of", None)          # the applied target, in joint coordinates
            q = to_joint(self._q_applied) if to_joint is not None else self._q_applied.copy()
            for k, v in q_target.items():
                q[list(self.joint_names).index(k)] = float(v)
            return q
        q = np.asarray(q_target, dtype=float).reshape(-1)
        if q.shape != (self.n_joints,):
            raise ValueError("q_target must have %d values (bundle joint order)" % self.n_joints)
        return q

    # ---- scheduler ----
    def _pre_tick(self) -> None:
        d = self.data
        self._belt_cmd = self.shift.speed_at(self.time)
        d.ctrl[self._belt_aid] = belt_ctrl_for_speed(
            self._belt_cmd, self.cfg.belt_speed_compensation)
        self._wrap_slab()
        self._pin_parked()
        arr = self.shift.arrivals
        while self._next_arrival < len(arr) and \
                arr[self._next_arrival].t <= self.time + 1e-9:
            if not self._try_spawn(self._next_arrival, arr[self._next_arrival]):
                break                      # FIFO: the head waits
            self._next_arrival += 1

    def _wrap_slab(self) -> None:
        """Slab slide position back by whole periods: the surface is uniform,
        so this is physically neutral and keeps the slab from running out."""
        d, P = self.data, WRAP_PERIOD
        a = self._slab_qadr
        d.qpos[a] = (d.qpos[a] + P / 2) % P - P / 2

    def _pin_parked(self) -> None:
        d = self.data
        for i, s in enumerate(self.slots):
            if s.active:
                continue
            q, v = self._slot_qadr[i], self._slot_dadr[i]
            d.qpos[q:q + 3] = self._park(i)
            d.qpos[q + 3:q + 7] = (1.0, 0.0, 0.0, 0.0)
            d.qvel[v:v + 6] = 0.0

    def entry_pose(self, p: Parcel, y=None) -> tuple[np.ndarray, np.ndarray]:
        """The set-down pose of parcel p: on the belt's centre line (plus its lateral offset) at the entry (or at the
        drawing's ``y`` along the conveyor), its heading against the conveyor's; on the conveyor as installed."""
        st = self.station
        z0 = st.belt_height + p.size[2] / 2 + SET_DOWN_HEIGHT_M
        pos = np.array([st.belt_center_x + p.lateral, st.entry_y, z0])
        if y is not None:
            pos[1] = float(y)
        yaw = p.yaw
        pl = self.placement
        if not pl.zero:
            pos = np.array(pl.site(pos), float)
            yaw = pl.yaw(p.yaw)
        quat = np.array([math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)])
        return pos, quat

    def along(self, pos) -> float:
        """Where a point of S is along the conveyor (the drawing's y of its place on the conveyor as installed)."""
        return self.placement.along(pos)

    def _entry_clear(self, p: Parcel, pos: np.ndarray) -> bool:
        d = self.data
        for i, s in enumerate(self.slots):
            if not s.active:
                continue
            q = self._slot_qadr[i]
            dist = float(np.linalg.norm(d.qpos[q:q + 2] - pos[:2]))
            if dist < 0.5 * (s.parcel.diag + p.diag) + self.cfg.entry_clearance:
                return False
        return True

    def _try_spawn(self, k: int, a: Arrival) -> bool:
        free = [i for i, s in enumerate(self.slots) if not s.active]
        if not free:
            return False
        pos, quat = self.entry_pose(a.parcel)
        if not self._entry_clear(a.parcel, pos):
            return False
        i = free[0]
        self.place_parcel(i, a.parcel, pos, quat)
        s = self.slots[i]
        s.active, s.arrival, s.parcel = True, k, a.parcel
        s.t_spawn, s.prev_y = self.time, self.along(pos)
        s.uid, self._n_spawned = self._n_spawned, self._n_spawned + 1
        self.truth._on_spawn(i, k, a)
        return True

    def inject(self, parcel: Parcel, pos, quat=(1.0, 0.0, 0.0, 0.0),
               vel=None) -> int:
        """Put a parcel into a free slot at an arbitrary pose (tests, tooling,
        reference solutions); not part of a shift. Returns the slot. The
        spawn event carries ``"injected": True`` and arrival index -1."""
        free = [i for i, s in enumerate(self.slots) if not s.active]
        if not free:
            raise RuntimeError("no free parcel slot")
        i = free[0]
        pos = np.asarray(pos, float)
        self.place_parcel(i, parcel, pos, np.asarray(quat, float), vel)
        s = self.slots[i]
        s.active, s.arrival, s.parcel = True, -1, parcel
        s.t_spawn, s.prev_y = self.time, self.along(pos)
        s.uid, self._n_spawned = self._n_spawned, self._n_spawned + 1
        self.truth._on_spawn(i, -1, Arrival(t=self.time, parcel=parcel),
                             injected=True)
        return i

    # ---- slot field writes ----
    def apply_parcel_fields(self, i: int, p: Parcel) -> None:
        """Write parcel ``p`` into slot ``i``'s model fields (geometry,
        contact parameters, mass properties, label placement)."""
        m = self.model
        g = self._slot_g[i]
        f = _geom.parcel_fields(p.kind, p.size, p.mass, p.friction,
                                self.cfg.parcel_contact)
        for col, vis in (("geom", "geom_visual"), ("pad", "pad_visual")):
            sz = f["box_size"] if col == "geom" else f["pad_size"]
            m.geom_size[g[col]] = sz
            m.geom_size[g[vis]] = sz
        m.geom_friction[g["geom"]] = f["box_friction"]
        m.geom_solimp[g["geom"]] = f["box_solimp"]
        m.geom_solref[g["geom"]] = f["box_solref"]
        if f["pad_friction"] is not None:
            m.geom_friction[g["pad"]] = f["pad_friction"]
            m.geom_solimp[g["pad"]] = f["pad_solimp"]
            m.geom_solref[g["pad"]] = f["pad_solref"]
        b = self._slot_bid[i]
        m.body_mass[b] = f["mass"]
        # body-frame diagonal inertia + identity iquat: the compiler's
        # principal-axis permutation of the placeholder must not survive
        m.body_inertia[b] = f["inertia"]
        m.body_iquat[b] = (1.0, 0.0, 0.0, 0.0)
        m.body_ipos[b] = p.com_offset
        lay = _geom.label_layout(p.size, p.label_face, p.label_uv)
        for nm in ("label", "label_qr", "label_bar"):
            m.geom_pos[g[nm]], m.geom_size[g[nm]] = lay[nm]
        m.site_pos[self._slot_sid[i]] = lay["site_pos"]
        m.site_quat[self._slot_sid[i]] = lay["site_quat"]
        for gid in g.values():
            _geom.refresh_bounds(m, gid)

    def place_parcel(self, i: int, p: Parcel, pos, quat, vel=None) -> None:
        """Put parcel ``p`` into slot ``i`` at pose (pos, quat wxyz) with zero
        (or the given 6-vector) velocity and refresh the derived constants
        while keeping the rest of the world state."""
        self.apply_parcel_fields(i, p)
        d = self.data
        q, v = self._slot_qadr[i], self._slot_dadr[i]
        d.qpos[q:q + 3] = pos
        d.qpos[q + 3:q + 7] = quat
        d.qvel[v:v + 6] = 0.0 if vel is None else vel
        self._set_const_preserving()

    def _set_const_preserving(self) -> None:
        """mj_setConst recomputes derived constants at qpos0 and uses data as
        scratch; keep the world state across it."""
        m, d = self.model, self.data
        snap = (d.qpos.copy(), d.qvel.copy(), d.ctrl.copy(), d.act.copy(),
                d.time, d.qacc_warmstart.copy())
        mujoco.mj_setConst(m, d)
        d.qpos[:], d.qvel[:], d.ctrl[:] = snap[0], snap[1], snap[2]
        d.act[:] = snap[3]
        d.time = snap[4]
        d.qacc_warmstart[:] = snap[5]
        mujoco.mj_forward(m, d)

    def _despawn(self, i: int) -> None:
        s = self.slots[i]
        s.active, s.arrival, s.parcel, s.uid = False, -1, None, -1
        self._pin_parked()

    # ================================================================
    # public side (what a controller may be given)
    # ================================================================
    def joint_state(self) -> JointState:
        d = self.data
        return JointState(names=self.joint_names,
                          q=d.qpos[self._arm_qadr].copy(),
                          qd=d.qvel[self._arm_dadr].copy(),
                          tau=d.actuator_force[self._arm_aid].copy(),
                          q_target=self._q_applied.copy())

    def gripper_state(self) -> GripperState:
        d = self.data
        cl = []
        for drv in self._grip_driver:
            if drv is None:
                cl.append(float("nan"))
            else:
                a, lo, hi = drv
                cl.append(float(np.clip((d.qpos[a] - lo) / (hi - lo), 0.0, 1.0)))
        return GripperState(
            command=self._grip_cmd.copy(),
            closure=np.array(cl),
            force=np.where(self._grip_on, d.actuator_force[self._grip_aid], 0.0))

    def park_check(self) -> list:
        """The install check of the robot at its start posture (``install.check`` at zero clearance over the robot's
        collision geoms) and, in the compiled station, no contact of the robot with a station part at park: the
        failed items' texts ([] = the robot can be installed). Made twice: with the end effectors at the posture
        their closed command holds and with every end-effector joint at the open end of its range (a coupled joint
        where its coupling puts it)
        (``install.hand_postures``; the open posture's items end in ``.open``); a finding names the hand when a
        piece it lists is one of the hand's pieces (robot.json's ``end_effector.collision_geoms``)."""
        from . import install
        m = self.model
        info = self.robot_info
        base_geoms = [g for g in self.robot_geoms if self.binding.side_of_body[int(m.geom_bodyid[g])] == 3]
        hands = install.hand_map(self.binding)
        site = self.cfg.site or install.load_site()
        rob = self._robot_body
        out = []
        for posture, q in install.hand_postures(m, self.data, self.binding, self.home).items():
            d = mujoco.MjData(m)
            d.qpos[:] = q
            mujoco.mj_forward(m, d)
            pieces = install.pieces_from_model(m, d, self.robot_geoms, base_geoms, hands)
            items = install.failures(install.check(pieces, site, info.mount, info.base_footprint, 0.0))
            for k in range(d.ncon):
                c = d.contact[k]
                b1, b2 = int(m.geom_bodyid[c.geom[0]]), int(m.geom_bodyid[c.geom[1]])
                r1, r2 = bool(rob[b1]), bool(rob[b2])
                if r1 != r2 and c.dist < 0 and c.exclude == 0:
                    rg = c.geom[0] if r1 else c.geom[1]
                    og = c.geom[1] if r1 else c.geom[0]
                    if self.binding.side_of_body[int(m.geom_bodyid[rg])] == 3 and m.geom(og).name == "robot_riser":
                        continue                       # the base unit rests on its riser
                    items.append({"id": "install.station_contact", "ok": False,
                                  "text": "part %s touches the station (%s) at its park posture%s"
                                          % (m.geom(rg).name, m.geom(og).name,
                                             " - the %s hand" % hands[int(rg)] if int(rg) in hands else "")})
            out += ["%s: %s" % (f["id"], f["text"]) for f in install.posture_items(items, posture)]
        return out

    def render(self, camera: str) -> np.ndarray:
        """RGB image (H, W, 3) uint8 of a configured camera."""
        return self.cameras.rgb(self.data, camera)

    def render_depth(self, camera: str) -> np.ndarray:
        return self.cameras.depth(self.data, camera)

    def camera_intrinsics(self, camera: str) -> np.ndarray:
        return self.cameras.intrinsics(camera)

    def camera_extrinsics(self, camera: str) -> np.ndarray:
        return self.cameras.extrinsics(self.data, camera)

    def tcp_pose(self, side: str) -> tuple[np.ndarray, np.ndarray]:
        """Tool site position and rotation matrix of arm ``side`` ("left" /
        "right"; forward kinematics of the robot's own joints)."""
        sid = self._tcp_sid[str(side).lower()]
        return (self.data.site_xpos[sid].copy(),
                self.data.site_xmat[sid].reshape(3, 3).copy())

    def state_digest(self) -> str:
        """sha256 of qpos and qvel (replay checks)."""
        import hashlib
        h = hashlib.sha256()
        h.update(np.ascontiguousarray(self.data.qpos).tobytes())
        h.update(np.ascontiguousarray(self.data.qvel).tobytes())
        return h.hexdigest()

    def close(self) -> None:
        if self.cameras is not None:
            self.cameras.close()


def _box_inertial(body, geom, mass=None) -> None:
    """An explicit inertial for ``body`` from its box ``geom`` (solid box of ``mass``, default the geom's)."""
    m = float(mass if mass is not None else geom.mass)
    a, b, c = (float(x) for x in geom.size[:3])
    body.explicitinertial = True
    body.mass = m
    body.ipos = [float(x) for x in geom.pos]
    body.iquat = [1.0, 0.0, 0.0, 0.0]
    body.inertia = [m / 3.0 * (b * b + c * c), m / 3.0 * (a * a + c * c), m / 3.0 * (a * a + b * b)]


def add_head_camera(spec: mujoco.MjSpec, hc: dict) -> None:
    """The head camera (``head_cam``) on the station's bracket: its housing box and its rod, collision boxes in
    their own static bodies with drawn twins."""
    w = spec.worldbody
    w.add_camera(name="head_cam", pos=[float(v) for v in hc["pos"]], xyaxes=[float(v) for v in hc["xyaxes"]],
                 fovy=float(hc.get("fovy_deg", 66.0)))
    for nm in ("housing", "rod"):
        b = hc.get(nm)
        if not b:
            continue
        body = w.add_body(name="head_camera_%s_body" % nm)
        kw = dict(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[float(v) for v in b["centre"]],
                  size=[float(v) for v in b["half_size"]], rgba=[0.06, 0.06, 0.065, 1.0])
        body.add_geom(name="head_camera_%s" % nm, friction=[0.6, 0.005, 0.0001], mass=5.0, group=3, **kw)
        body.add_geom(name="head_camera_%s_visual" % nm, contype=0, conaffinity=0, mass=0, group=0, **kw)


def add_riser(spec: mujoco.MjSpec, info) -> None:
    """The robot's riser: a box from the floor to the mount's riser height over the base unit's footprint at the
    mount (collision, drawn; ``install.riser_box``)."""
    from .install import riser_box
    rb = riser_box(info.mount, info.base_footprint)
    a = math.radians(rb["yaw_deg"])
    body = spec.worldbody.add_body(name="robot_riser_body")
    kw = dict(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[float(v) for v in rb["centre"]],
              size=[float(v) for v in rb["half_size"]], quat=[math.cos(a / 2), 0.0, 0.0, math.sin(a / 2)],
              rgba=[0.32, 0.34, 0.37, 1.0])
    body.add_geom(name="robot_riser", friction=[0.6, 0.005, 0.0001], mass=50.0, group=3, **kw)
    body.add_geom(name="robot_riser_visual", contype=0, conaffinity=0, mass=0, group=0, **kw)
