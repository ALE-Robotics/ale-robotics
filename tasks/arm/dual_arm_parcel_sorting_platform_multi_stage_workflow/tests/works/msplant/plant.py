"""`Plant`: the as-built robot of a bundle on its own, stepped with its drives (2 ms physics, 20 ms ticks).

The plant adds to the bundle's model only what a test stand has: a floor far below the robot (drawn, never touched)
and one clip-on check weight per arm, hung at the tool site and weightless until it is put on. The world advances only
in `step_ticks`. Every physics step the drives are evaluated (`drive.DriveBank`) and three events are watched:
  self_contact   a contact between two links of the robot (pairs inside a link or across one joint are excluded in
                 the bundle, so every contact the model reports is one of these)
  stop           a joint pressed beyond one of its hard stops
  protection     a module's protection tripped (its thermal estimate reached its limit, or overspeed)
"""
import json
import os

import numpy as np

from .drive import DriveBank
from .geom import fmtv

WEIGHT = {"mass_kg": 1.0, "offset_m": 0.03, "radius_m": 0.03, "height_m": 0.045}
STOP_TOL_RAD = 1e-4
STOP_PRESS_NM = 1.0
STOP_SPEED_RAD_S = 0.05


def load_bundle(bundle_dir):
    with open(os.path.join(bundle_dir, "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    with open(os.path.join(bundle_dir, "drive.json"), "r", encoding="utf-8") as f:
        dj = json.load(f)
    return rj, dj


GRIP_DEFAULT = 1.0          # the end effector's command at the start and after a reset: closed

def bench_model(bundle_dir, weight=WEIGHT):
    """The bundle's robot with a floor and the two check weights, compiled with the compiler on one thread (its own
    pool would make the bench's threads and memory follow the host; the model is the same)."""
    import mujoco
    rj, _ = load_bundle(bundle_dir)
    spec = mujoco.MjSpec.from_file(os.path.join(bundle_dir, "robot.xml"))
    spec.compiler.usethread = False
    w = spec.worldbody
    w.add_light(name="bench_sun", pos=[0.6, -0.6, 2.0], dir=[-0.3, 0.3, -1.0], diffuse=[0.7, 0.7, 0.7])
    w.add_geom(name="bench_floor", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[3.0, 3.0, 0.1], pos=[0.0, 0.0, -1.2],
               rgba=[0.35, 0.35, 0.37, 1.0], contype=0, conaffinity=0)
    m, r, h = weight["mass_kg"], weight["radius_m"], weight["height_m"]
    for side, arm in rj["arms"].items():
        site = spec.site(arm["tool_site"])
        tb = spec.body(arm["tool_body"])
        from .geom import R_from_quat
        R = R_from_quat(site.quat)
        pos = np.asarray(site.pos, float) + R @ np.array([0.0, 0.0, weight["offset_m"]])
        wb = tb.add_body(name=side + "_check_weight", pos=pos.tolist(), quat=list(site.quat))
        wb.mass = 0.0
        wb.ipos = [0.0, 0.0, 0.0]
        wb.inertia = [m * (3 * r * r + h * h) / 12.0, m * (3 * r * r + h * h) / 12.0, m * r * r / 2.0]
        wb.explicitinertial = True
        wb.add_geom(name=side + "_check_weight_vis", type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[r, h / 2, 0],
                    contype=0, conaffinity=0, group=1, rgba=[0.5, 0.5, 0.55, 0.0])
    return spec.compile(), rj


class Plant:
    def __init__(self, bundle_dir, weight=WEIGHT):
        import mujoco
        self.mj = mujoco
        self.bundle_dir = bundle_dir
        self.model, self.rj = bench_model(bundle_dir, weight)
        _, self.dj = load_bundle(bundle_dir)
        self.data = mujoco.MjData(self.model)
        self.drive = DriveBank(self.model, self.rj, self.dj)
        self.joints = list(self.rj["joint_order"])
        self.tick_steps = int(round(self.rj["tick_s"] / self.model.opt.timestep))
        self.weight = dict(weight)
        self.weight_body = {s: self.model.body(s + "_check_weight").id for s in self.rj["arms"]}
        self.weight_inertia = {s: self.model.body_inertia[b].copy() for s, b in self.weight_body.items()}
        self.weight_on = {s: False for s in self.rj["arms"]}
        for s in self.rj["arms"]:
            self._set_weight_mass(s, False)
        self.site = {s: self.model.site(a["tool_site"]).id for s, a in self.rj["arms"].items()}
        self.jid = self.drive.jid
        self.lo = self.model.jnt_range[self.jid, 0].copy()
        self.hi = self.model.jnt_range[self.jid, 1].copy()
        self.geom_link = np.full(self.model.ngeom, -1)
        body_link = {b: v["link_index"] for b, v in self.rj["bodies"].items()}
        for g in range(self.model.ngeom):
            bn = self.model.body(self.model.geom_bodyid[g]).name
            if bn in body_link:
                self.geom_link[g] = body_link[bn]
        # the end effectors' grip drives (the arms whose end effector has fingers): command 0 open .. 1 closed
        self.grip_act, self.grip_ctrl, self.grip_q, self.grip_range = {}, {}, {}, {}
        for s, a in self.rj["arms"].items():
            ee = a["end_effector"]
            if ee.get("actuator"):
                self.grip_act[s] = self.model.actuator(ee["actuator"]).id
                self.grip_ctrl[s] = (float(ee["ctrl_open"]), float(ee["ctrl_closed"]))
                jids = [self.model.joint(f["joint"]).id for f in ee.get("fingers") or []]
                self.grip_q[s] = [int(self.model.jnt_qposadr[j]) for j in jids]
                self.grip_range[s] = [tuple(self.model.jnt_range[j]) for j in jids]
        self.grip_cmd = {s: GRIP_DEFAULT for s in self.rj["arms"]}
        self.t_steps = 0
        self.reset_park()
        self.park_q = self.q()

    # ------------------------------------------------------------------ the grip
    def grip_target(self, side, g=None):
        """The finger angle the grip drive is commanded to for command g (default: the arm's command now)."""
        g = self.grip_cmd[side] if g is None else g
        c0, c1 = self.grip_ctrl[side]
        return c0 + float(g) * (c1 - c0)

    def set_grip(self, side, g):
        """The end effector's command (0 open .. 1 closed): the grip drive's control. An arm without fingers keeps
        the command only."""
        self.grip_cmd[side] = min(1.0, max(0.0, float(g)))
        if side in self.grip_act:
            self.data.ctrl[self.grip_act[side]] = self.grip_target(side)

    def _place_fingers(self):
        """The fingers at the angle their command holds (after a reset of the simulation)."""
        for s, adrs in self.grip_q.items():
            a = self.grip_target(s)
            for adr, (lo, hi) in zip(adrs, self.grip_range[s]):
                self.data.qpos[adr] = min(max(a, lo), hi)
            self.data.ctrl[self.grip_act[s]] = a

    # ------------------------------------------------------------------ state
    def reset_park(self, cool_s=None):
        """The robot at its park posture at rest, every module off. cool_s None: drives as new; else the drives'
        thermal estimates decay for cool_s (the works' homing)."""
        mj = self.mj
        mj.mj_resetData(self.model, self.data)
        for i, j in enumerate(self.joints):
            self.data.qpos[self.drive.qadr[i]] = min(max(float(self.rj["park"][j]), self.lo[i]), self.hi[i])
        if getattr(self, "grip_cmd", None) is not None:
            self._place_fingers()
        if cool_s is None:
            self.drive.reset()
        else:
            self.drive.home(cool_s)
        mj.mj_forward(self.model, self.data)

    def _set_weight_mass(self, side, on):
        b = self.weight_body[side]
        self.model.body_mass[b] = self.weight["mass_kg"] if on else 0.0
        self.model.body_inertia[b] = self.weight_inertia[side] if on else 0.0
        self.weight_on[side] = bool(on)

    def set_weight(self, side, on):
        self._set_weight_mass(side, on)
        self.mj.mj_forward(self.model, self.data)

    def q(self):
        return self.data.qpos[self.drive.qadr].copy()

    def qd(self):
        return self.data.qvel[self.drive.dadr].copy()

    def tool_pose(self, side):
        s = self.site[side]
        T = np.eye(4)
        T[:3, :3] = self.data.site_xmat[s].reshape(3, 3)
        T[:3, 3] = self.data.site_xpos[s]
        return T

    def time_s(self):
        return self.t_steps * float(self.model.opt.timestep)

    def state(self):
        """Everything the plant holds between ticks (the simulation's integration state, the drives, the weights,
        the step count), as plain JSON for a restart."""
        mj = self.mj
        spec = int(mj.mjtState.mjSTATE_INTEGRATION)
        n = mj.mj_stateSize(self.model, spec)
        x = np.zeros(n)
        mj.mj_getState(self.model, self.data, x, spec)
        return {"sim": [float(v) for v in x], "t_steps": int(self.t_steps), "weights": dict(self.weight_on),
                "drive": self.drive.state(), "grip": dict(self.grip_cmd),
                "bias": [float(v) for v in self.model.actuator_biasprm[self.drive.aid, :3].ravel()]}

    def set_state(self, st):
        mj = self.mj
        spec = int(mj.mjtState.mjSTATE_INTEGRATION)
        x = np.asarray(st["sim"], float)
        if x.shape != (mj.mj_stateSize(self.model, spec),) or not np.all(np.isfinite(x)):
            raise ValueError("the plant's saved state does not fit this model")
        for s, on in st["weights"].items():
            self._set_weight_mass(s, bool(on))
        self.drive.set_state(st["drive"])
        self.model.actuator_biasprm[self.drive.aid, :3] = np.asarray(st["bias"], float).reshape(-1, 3)
        mj.mj_setState(self.model, self.data, x, spec)
        for s, g in (st.get("grip") or {}).items():
            if s in self.grip_cmd:
                self.set_grip(s, g)
        self.t_steps = int(st["t_steps"])
        mj.mj_forward(self.model, self.data)

    # ------------------------------------------------------------------ stepping
    def self_contacts(self):
        """[(link a, link b, distance)] of the contacts the model holds now (each a pair of robot links)."""
        out = []
        for i in range(self.data.ncon):
            c = self.data.contact[i]
            la, lb = self.geom_link[c.geom1], self.geom_link[c.geom2]
            if la >= 0 and lb >= 0 and c.dist < 0:
                out.append((int(min(la, lb)), int(max(la, lb)), float(c.dist)))
        return out

    def stop_hits(self):
        """Joints that hit a hard stop now: beyond it and still moving into it (an impact), or pressed into it with
        more than STOP_PRESS_NM (a push). A joint resting on its stop under its own weight is no event."""
        q, qd = self.q(), self.qd()
        below = q < self.lo - STOP_TOL_RAD
        above = q > self.hi + STOP_TOL_RAD
        hit = (below & (qd < -STOP_SPEED_RAD_S)) | (above & (qd > STOP_SPEED_RAD_S))
        ne = self.data.nefc
        if ne:
            typ = self.data.efc_type[:ne]
            rows = np.nonzero(typ == int(self.mj.mjtConstraint.mjCNSTR_LIMIT_JOINT))[0]
            for r in rows:
                jid = int(self.data.efc_id[r])
                k = np.nonzero(self.jid == jid)[0]
                if len(k) and abs(float(self.data.efc_force[r])) > STOP_PRESS_NM:
                    hit[k[0]] = True
        return [self.joints[i] for i in np.nonzero(hit)[0]]

    def step_ticks(self, n, watch=True, on_tick=None):
        """Advance n ticks. Returns a list of events [{"t_s", "kind", "detail"}] (empty when nothing happened);
        the stepping stops at the end of the tick in which the first event happened if `watch`."""
        mj = self.mj
        events = []
        for _ in range(int(n)):
            for _ in range(self.tick_steps):
                newly = self.drive.apply(self.model, self.data)
                mj.mj_step(self.model, self.data)
                self.t_steps += 1
                if not watch:
                    continue
                if len(newly):
                    events.append({"t_s": self.time_s(), "kind": "protection", "detail": [self.joints[i] for i in newly]})
                if self.data.ncon:
                    sc = self.self_contacts()
                    if sc:
                        events.append({"t_s": self.time_s(), "kind": "self_contact", "detail": sc[:4]})
                sh = self.stop_hits()
                if sh:
                    events.append({"t_s": self.time_s(), "kind": "stop", "detail": sh})
            if on_tick is not None:
                on_tick(self)
            if events and watch:
                break
        return events
