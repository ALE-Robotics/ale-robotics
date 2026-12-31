"""The joint modules' drive law, evaluated every physics step.

Each module holds the last frame it received (MIT form: target position p, target speed v, stiffness kp, damping
kd, feed-forward torque t; all in the module's own sense and zero) and computes, every physics step,

    raw    = kp (p - theta) + kd (v - omega) + t           theta = s (q - delta), omega = s qdot
    u      = clamp(raw, -peak, +peak)                      the drive's own torque figure (what it reports)
    tau_q  = s (k u + b)                                    the torque delivered on the joint

with s the module's sense, delta its encoder zero, k its delivered-torque scale and b its torque offset. While the
law is not clamped the delivered torque is affine in q and qdot, so the actuator carries it as an affine bias
(b0, b1, b2) and the integrator treats the damping term implicitly; when clamped the bias is the constant s (k u + b).

Frames arrive as numbers and are reduced the way the module's frame format carries them: each field clipped to its
range and truncated to its code (p 16 bits over +-PMAX, v 12 bits over +-VMAX, t 12 bits over +-TMAX, kp 12 bits
over 0..KPmax, kd 12 bits over 0..KDmax). A module that never received a frame, or that has tripped, delivers no
torque.

Limits the module enforces, whatever the frame asks (the catalogue's figures and protection settings, per joint in
drive.json):
  clamp      u is clipped at the speed-torque envelope E: up to E(max(omega, 0)) in the direction of motion and
             E(max(-omega, 0)) against it, never above the peak torque (E: the knots, piecewise linear)
  thermal    a winding estimate h follows dh/dt = ((u / rated)^2 - h) / tau (h = 1 is the steady state of the rated
             torque held forever); the module trips when h reaches the trip level
  overspeed  the module trips when its speed exceeds the overspeed factor times its no-load speed
A tripped module delivers no torque until it is reset; `home(cool_s)` lets the estimate decay for cool_s and clears
the trip of a module whose estimate is below its reset level. `state()` / `set_state(d)` carry everything the bank
holds between steps (frames, enables, trips, estimates) for a restart.
"""
import math

import numpy as np

BITS = {"p": 16, "v": 12, "t": 12, "kp": 12, "kd": 12}
OVERSPEED = 1.15
RESET_BELOW = 0.9


def _code(x, lo, hi, bits):
    n = (2.0 ** np.asarray(bits, float)) - 1.0
    x = np.minimum(np.maximum(x, lo), hi)
    u = np.floor((x - lo) / (hi - lo) * n)
    return lo + u / n * (hi - lo)


class DriveBank:
    def __init__(self, model, robot_json, drive_json):
        import mujoco
        self.joints = list(robot_json["joint_order"])
        J = drive_json["joints"]
        self.n = len(self.joints)
        self.jid = np.array([model.joint(j).id for j in self.joints])
        self.qadr = model.jnt_qposadr[self.jid].copy()
        self.dadr = model.jnt_dofadr[self.jid].copy()
        self.aid = np.array([model.actuator(robot_json["joints"][j]["actuator"]).id for j in self.joints])
        f = lambda key: np.array([float(J[j][key]) for j in self.joints])
        self.s = f("sense")
        self.delta = f("zero_offset_rad")
        self.k = f("torque_scale")
        self.b = f("torque_offset_Nm")
        self.peak = f("peak_Nm")
        self.vlim = f("speed_limit_rad_s")
        fr = lambda key: np.array([float(J[j]["frame_ranges"][key]) for j in self.joints])
        self.PM, self.VM, self.TM, self.KPM, self.KDM = fr("p"), fr("v"), fr("t"), fr("kp"), fr("kd")
        self.rated = f("rated_Nm")
        prot = lambda key, dflt: np.array([float((J[j].get("protection") or {}).get(key, J[j].get(key, dflt)))
                                           for j in self.joints])
        self.tau_th = prot("thermal_time_constant_s", 120.0)
        self.trip_level = prot("thermal_trip", 1.0)
        self.overspeed = prot("overspeed_factor", OVERSPEED)
        self.reset_below = prot("reset_below", RESET_BELOW)
        bits = lambda key: np.array([int((J[j].get("frame_bits") or BITS).get(key, BITS[key])) for j in self.joints])
        self.bits = {k: bits(k) for k in BITS}
        groups = {}
        for i, j in enumerate(self.joints):
            env = J[j].get("envelope_rad_s_Nm") or [[0.0, J[j]["peak_Nm"]], [J[j]["speed_limit_rad_s"], 0.0]]
            key = tuple((float(a), float(b)) for a, b in env)
            groups.setdefault(key, []).append(i)
        self.env_groups = []
        for key, idx in groups.items():
            xs = np.array([a for a, _ in key])
            ys = np.array([b for _, b in key])
            slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) if len(xs) > 1 else 0.0
            self.env_groups.append((np.array(idx), xs, ys, slope))
        self.dt = float(model.opt.timestep)
        self.heat = np.zeros(self.n)
        self.reset()
        self._mujoco = mujoco

    def reset(self):
        z = np.zeros(self.n)
        self.p, self.v, self.kp, self.kd, self.t = z.copy(), z.copy(), z.copy(), z.copy(), z.copy()
        self.enabled = np.zeros(self.n, bool)
        self.tripped = np.zeros(self.n, bool)
        self.heat = np.zeros(self.n)
        self.u = np.zeros(self.n)
        self.raw = np.zeros(self.n)

    def set_frames(self, frames):
        """frames: {joint: {"p", "v", "kp", "kd", "t"}} (missing fields 0); a joint left out keeps its frame."""
        for j, fr in frames.items():
            i = self.joints.index(j)
            vals = {k: float(fr.get(k, 0.0)) for k in ("p", "v", "kp", "kd", "t")}
            for k, x in vals.items():
                if not np.isfinite(x):
                    raise ValueError(f"frame of {j}: {k} is not a finite number")
            self.p[i] = _code(vals["p"], -self.PM[i], self.PM[i], self.bits["p"][i])
            self.v[i] = _code(vals["v"], -self.VM[i], self.VM[i], self.bits["v"][i])
            self.t[i] = _code(vals["t"], -self.TM[i], self.TM[i], self.bits["t"][i])
            self.kp[i] = _code(vals["kp"], 0.0, self.KPM[i], self.bits["kp"][i])
            self.kd[i] = _code(vals["kd"], 0.0, self.KDM[i], self.bits["kd"][i])
            self.enabled[i] = True

    def disable(self, joints=None):
        idx = range(self.n) if joints is None else [self.joints.index(j) for j in joints]
        for i in idx:
            self.enabled[i] = False

    def home(self, cool_s):
        """Frames dropped, every module off; the thermal estimate decays for cool_s; trips cleared below RESET_BELOW."""
        z = np.zeros(self.n)
        self.p, self.v, self.kp, self.kd, self.t = z.copy(), z.copy(), z.copy(), z.copy(), z.copy()
        self.enabled[:] = False
        self.heat = self.heat * np.exp(-float(cool_s) / self.tau_th)
        self.tripped = self.tripped & (self.heat >= self.reset_below)
        self.u = z.copy()
        self.raw = z.copy()

    def envelope(self, w):
        """E(w): the torque available at output speed w >= 0 (array), clipped to [0, peak]."""
        out = np.empty(self.n)
        for idx, xs, ys, slope in self.env_groups:
            ww = w[idx]
            e = np.interp(ww, xs, ys)
            e = np.where(ww > xs[-1], ys[-1] + slope * (ww - xs[-1]), e)
            out[idx] = e
        return np.minimum(np.maximum(out, 0.0), self.peak)

    def apply(self, model, data):
        """Write the actuators' bias for the next physics step; returns the indices of modules that tripped now."""
        q = data.qpos[self.qadr]
        qd = data.qvel[self.dadr]
        th = self.s * (q - self.delta)
        om = self.s * qd
        raw = self.kp * (self.p - th) + self.kd * (self.v - om) + self.t
        on = self.enabled & ~self.tripped
        lim_pos = self.envelope(np.maximum(om, 0.0))
        lim_neg = self.envelope(np.maximum(-om, 0.0))
        clamped = (raw > lim_pos) | (raw < -lim_neg)
        u = np.minimum(np.maximum(raw, -lim_neg), lim_pos)
        b0_lin = self.s * self.k * (self.kp * self.p + self.kd * self.v + self.t) + self.k * self.kp * self.delta + self.s * self.b
        b0_clp = self.s * (self.k * u + self.b)
        b0 = np.where(clamped, b0_clp, b0_lin)
        b1 = np.where(clamped, 0.0, -self.k * self.kp)
        b2 = np.where(clamped, 0.0, -self.k * self.kd)
        b0 = np.where(on, b0, 0.0)
        b1 = np.where(on, b1, 0.0)
        b2 = np.where(on, b2, 0.0)
        model.actuator_biasprm[self.aid, 0] = b0
        model.actuator_biasprm[self.aid, 1] = b1
        model.actuator_biasprm[self.aid, 2] = b2
        self.u = np.where(on, u, 0.0)
        self.raw = np.where(on, raw, 0.0)
        r = self.u / self.rated
        self.heat = self.heat + self.dt / self.tau_th * (r * r - self.heat)
        trip = on & ((self.heat >= self.trip_level) | (np.abs(qd) > self.overspeed * self.vlim))
        newly = np.nonzero(trip)[0]
        if len(newly):
            self.tripped[newly] = True
        return newly

    def delivered(self):
        """The torque each module delivers on its joint at the last apply (joint coordinates)."""
        on = self.enabled & ~self.tripped
        return np.where(on, self.s * (self.k * self.u + self.b), 0.0)

    # readings in the module's own form -------------------------------------------------------------------------
    def read_position(self, data):
        th = self.s * (data.qpos[self.qadr] - self.delta)
        return _code(th, -self.PM, self.PM, self.bits["p"])

    def read_speed(self, data):
        return _code(self.s * data.qvel[self.dadr], -self.VM, self.VM, self.bits["v"])

    def read_torque(self, noise):
        """The drive's own torque figure plus its measurement noise (array of the same length), as coded."""
        return _code(self.u + noise, -self.TM, self.TM, self.bits["t"])

    # state for a restart ---------------------------------------------------------------------------------------
    _STATE = ("p", "v", "kp", "kd", "t", "enabled", "tripped", "heat", "u", "raw")

    def state(self):
        return {k: [bool(x) if getattr(self, k).dtype == bool else float(x) for x in getattr(self, k)]
                for k in self._STATE}

    def set_state(self, d):
        for k in self._STATE:
            a = np.asarray(d[k], bool if k in ("enabled", "tripped") else float)
            if a.shape != (self.n,):
                raise ValueError("drive state %s has the wrong length" % k)
            setattr(self, k, a.copy())
