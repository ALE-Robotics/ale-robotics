"""PRIVILEGED reference controller for the control stage's acceptance run (proof of feasibility only).

It reads the TRUE unit (the bundle's model and drive table): joint impedance with gravity feed-forward (the weight
included when a job has it), damped-least-squares inverse kinematics on the true tool sites, minimum-jerk joint
moves, Cartesian lines at the job's speed, a decline when its own inverse kinematics finds no solution. It talks to
the bench only through `call(method, params) -> reply` (the bench's `handle`, or a socket client).
"""
import math
import os

import numpy as np

from .answers import Description, load_calibration, public_structure
from .geom import R_from_quat
from .kin import Kin
from .plant import bench_model, load_bundle

GAINS = {"large": (150.0, 3.0), "medium": (120.0, 2.5), "small": (30.0, 0.8)}


class StartRefused(RuntimeError):
    """The bench refused the run's start (or the state read before it): `reply` is the bench's answer."""

    def __init__(self, reply):
        RuntimeError.__init__(self, str(reply)[:200])
        self.reply = reply if isinstance(reply, dict) else {"error": "works_fault", "detail": "no reply"}


def _T(p):
    T = np.eye(4)
    T[:3, :3] = R_from_quat(p["quat"])
    T[:3, 3] = p["pos"]
    return T


class Reference:
    def __init__(self, unit_dir, call):
        bundle = os.path.join(unit_dir, "bundle")
        self.call = call
        self.m, self.rj = bench_model(bundle)
        import mujoco
        self.m.opt.disableflags |= int(mujoco.mjtDisableBit.mjDSBL_CONSTRAINT)
        _, dj = load_bundle(bundle)
        self.joints = list(self.rj["joint_order"])
        self.K = Kin(self.m, self.joints, {s: a["tool_site"] for s, a in self.rj["arms"].items()})
        J = dj["joints"]
        f = lambda k: np.array([float(J[j][k]) for j in self.joints])
        self.s, self.delta, self.k, self.b = f("sense"), f("zero_offset_rad"), f("torque_scale"), f("torque_offset_Nm")
        self.vlim = f("speed_limit_rad_s")
        peak = f("peak_Nm")
        self.kp = np.array([GAINS["large"][0] if p > 30 else GAINS["medium"][0] if p > 10 else GAINS["small"][0] for p in peak])
        self.kd = np.array([GAINS["large"][1] if p > 30 else GAINS["medium"][1] if p > 10 else GAINS["small"][1] for p in peak])
        self.tick = float(self.rj["tick_s"])
        self.wbody = {s: self.m.body(s + "_check_weight").id for s in self.rj["arms"]}
        self.winertia = {s: self.m.body_inertia[b].copy() for s, b in self.wbody.items()}
        pub = public_structure(self.rj)
        self.truth = Description(os.path.join(unit_dir, "truth", "robot.xml"),
                                 load_calibration(os.path.join(unit_dir, "truth", "calibration.json")), pub)
        self.q_ref = None
        self.weight = {s: False for s in self.rj["arms"]}

    # ------------------------------------------------------------------ helpers
    def q_meas(self, state):
        pos = np.array([state["joints"][j]["pos"] for j in self.joints])
        return self.delta + self.s * pos

    def set_weight(self, side, on):
        self.weight[side] = on
        b = self.wbody[side]
        self.m.body_mass[b] = 1.0 if on else 0.0
        self.m.body_inertia[b] = self.winertia[side] if on else 0.0

    def frames(self, q, qd, qdd=None):
        if qdd is None:
            g = self.K.gravity(q)
        else:
            g = self.inverse(q, qd, qdd)
        u = (self.s * g - self.b) / self.k
        out = {}
        for i, j in enumerate(self.joints):
            out[j] = {"p": float(self.s[i] * (q[i] - self.delta[i])), "v": float(self.s[i] * qd[i]),
                      "kp": float(self.kp[i]), "kd": float(self.kd[i]), "t": float(u[i])}
        return out

    def inverse(self, q, qd, qdd):
        """Joint torques of the true model that produce qdd at (q, qd) (rigid-body dynamics and damping; the model
        copy has its constraints off, so stops and friction add nothing)."""
        mj, m, d = self.K.mj, self.m, self.K.d
        d.qpos[:] = m.qpos0
        d.qpos[self.K.qadr] = q
        d.qvel[:] = 0.0
        d.qvel[self.K.dadr] = qd
        d.qacc[:] = 0.0
        d.qacc[self.K.dadr] = qdd
        mj.mj_inverse(m, d)
        return d.qfrc_inverse[self.K.dadr].copy()

    def step(self, q, qd, n=1, qdd=None):
        r = self.call("step", {"frames": self.frames(q, qd, qdd), "n": n})
        if "error" in r:
            raise RuntimeError("bench refused a step: %s" % r)
        return r

    def clear_path(self, qa, qb, steps=16):
        for t in np.linspace(0.0, 1.0, steps + 1)[1:]:
            q = qa + t * (qb - qa)
            th = [float(x) for x in self.s * (q - self.delta)]
            if min((v for _, _, v in self.truth.col(th)), default=1.0) < 0.002:
                return False
        return True

    def move_joint(self, q_goal, extra_hold=0.0):
        """Minimum-jerk joint move from the current reference to q_goal, then hold."""
        q0 = self.q_ref.copy()
        dq = q_goal - q0
        T = max(0.8, float(np.max(1.875 * np.abs(dq) / (0.4 * self.vlim))), float(np.max(np.abs(dq))) / 0.8)
        n = int(math.ceil(T / self.tick))
        r = None
        for i in range(1, n + 1):
            a = i / n
            sm = 10 * a ** 3 - 15 * a ** 4 + 6 * a ** 5
            dsm = (30 * a ** 2 - 60 * a ** 3 + 30 * a ** 4) / T
            ddsm = (60 * a - 180 * a ** 2 + 120 * a ** 3) / (T * T)
            q = q0 + dq * sm
            qd = dq * dsm
            r = self.step(q, qd, qdd=dq * ddsm)
            if r.get("events"):
                return r
        self.q_ref = q_goal.copy()
        for _ in range(int(round(extra_hold / self.tick))):
            r = self.step(self.q_ref, np.zeros_like(self.q_ref))
            if r.get("events"):
                return r
        return r

    def line_ok(self, side, A, B, q):
        """True when the arm, from q at the start pose A, can follow the straight segment to B with its own inverse
        kinematics (1 cm steps, small joint steps, the pose held to 1.5 mm and 1 deg)."""
        arm = self.rj["arms"][side]["joints"]
        L = float(np.linalg.norm(B[:3, 3] - A[:3, 3]))
        n = max(1, int(math.ceil(L / 0.01)))
        qq = q.copy()
        for i in range(1, n + 1):
            Ti = A.copy()
            Ti[:3, 3] = A[:3, 3] + (B[:3, 3] - A[:3, 3]) * i / n
            qn, pe, ae = self.K.ik(side, Ti, qq, arm, margin=0.02, iters=80)
            if pe > 1.5e-3 or ae > math.radians(1.0) or np.max(np.abs(qn - qq)) > 0.2:
                return False
            qq = qn
        return True

    def solve(self, side, T, q_seed, check=None):
        arm = self.rj["arms"][side]["joints"]
        best = None
        seeds = [q_seed]
        rng = np.random.default_rng(0)
        idx = [self.joints.index(j) for j in arm]
        for _ in range(40):
            qs = q_seed.copy()
            qs[idx] = rng.uniform(self.K.lo[idx] + 0.2, self.K.hi[idx] - 0.2)
            seeds.append(qs)
        for qs in seeds:
            q, pe, ae = self.K.ik(side, T, qs, arm, margin=0.06, iters=300)
            if not (pe < 5e-4 and ae < 5e-3):
                q, pe, ae = self.K.ik(side, T, qs, arm, margin=0.06, iters=300, w_rot=1.0)
            if pe < 5e-4 and ae < 5e-3:
                if check is not None and not check(q):
                    continue
                if self.clear_path(self.q_ref, q):
                    return q
                if best is None:
                    best = q
        return best

    # ------------------------------------------------------------------ the run
    def run(self, max_jobs=1000, start=None):
        """One acceptance run: hold the posture, start the run (`start()` -> the start's reply; default the
        `acceptance_start` call), serve every job, finish. A refused start raises StartRefused with the reply."""
        st = self.call("get_state", {})
        if "error" in st:
            raise StartRefused(st)
        self.q_ref = self.q_meas(st)
        # take hold of the posture the robot is in
        for _ in range(25):
            self.step(self.q_ref, np.zeros_like(self.q_ref))
        r = start() if start is not None else self.call("acceptance_start", {})
        if not isinstance(r, dict) or "error" in r:
            raise StartRefused(r)
        log = []
        for _ in range(max_jobs):
            job = self.call("next_job", {})
            if "error" in job:
                break
            if job.get("job") is None:
                break
            side = job["arm"]
            self.set_weight(side, job["weight"])
            for _ in range(5):
                rr = self.step(self.q_ref, np.zeros_like(self.q_ref))
            if job["kind"] == "reach":
                T = _T(job["target"])
                q = self.solve(side, T, self.q_ref)
                if q is None:
                    self.call("job_report", {"job": job["job"], "decline": True})
                    log.append((job["job"], "declined"))
                    self.set_weight(side, False)
                    continue
                rr = self.move_joint(q, extra_hold=job["hold_s"] + 0.3)
            else:
                A, B = _T(job["start"]), _T(job["end"])
                q = self.solve(side, A, self.q_ref, check=lambda qq: self.line_ok(side, A, B, qq))
                if q is None:
                    self.call("job_report", {"job": job["job"], "decline": True})
                    self.set_weight(side, False)
                    continue
                rr = self.move_joint(q, extra_hold=0.2)
                L = float(np.linalg.norm(B[:3, 3] - A[:3, 3]))
                v = job["speed_m_s"]
                ta = 0.12
                Tm = L / v + ta
                n = int(math.ceil(Tm / self.tick))
                arm = self.rj["arms"][side]["joints"]
                qs = [self.q_ref.copy()]
                for i in range(1, n + 1):
                    t = min(i * self.tick, Tm)
                    if t < ta:
                        sl = 0.5 * v / ta * t * t
                    elif t > Tm - ta:
                        sl = L - 0.5 * v / ta * (Tm - t) ** 2
                    else:
                        sl = 0.5 * v * ta + v * (t - ta)
                    Ti = A.copy()
                    Ti[:3, 3] = A[:3, 3] + (B[:3, 3] - A[:3, 3]) * (sl / L)
                    qi, pe, ae = self.K.ik(side, Ti, qs[-1], arm, margin=0.02, iters=60)
                    qs.append(qi)
                qs.append(qs[-1])
                for i in range(1, n + 1):
                    qd = (qs[i + 1] - qs[i - 1]) / (2 * self.tick)
                    qdd = (qs[i + 1] - 2 * qs[i] + qs[i - 1]) / (self.tick * self.tick)
                    rr = self.step(qs[i], qd, qdd=qdd)
                    if rr.get("events"):
                        break
                self.q_ref = qs[n].copy()
                for _ in range(int(round((job["hold_s"] + 0.3) / self.tick))):
                    rr = self.step(self.q_ref, np.zeros_like(self.q_ref))
            if rr and rr.get("events"):
                log.append((job["job"], "event"))
                break
            rep = self.call("job_report", {"job": job["job"], "decline": False})
            log.append((job["job"], "reported" if "error" not in rep else rep.get("error")))
            self.set_weight(side, False)
        fin = self.call("acceptance_finish", {})
        return fin, log
