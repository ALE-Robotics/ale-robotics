"""The installed robot as the reference sees it: kinematics of the true robot model, the drive frames, and a
clearance model of one arm against the station's keep-outs, the riser, the base and the other arm.

Everything here comes from the cell the reference runs in: the robot bundle's own model file (the as-built robot,
base at the robot frame R), its mount in the station frame S, the drive bank of the cell (each module's sense,
encoder zero, delivered-torque scale and offset, register ranges), and the station's own list of its structure (the
safety watch's) as boxes in the compiled station. Joint vectors are per arm, base to tip, in joint coordinates
(radians) unless a name says module coordinates.
"""

import math
import os

import mujoco
import numpy as np

ARMS = ("left", "right")


def _yaw(psi):
    c, s = math.cos(psi), math.sin(psi)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def compile_model(path):
    """The robot model file compiled in this thread alone (the compiler's mesh threads off: the same model)."""
    spec = mujoco.MjSpec.from_file(path)
    spec.compiler.usethread = False
    return spec.compile()


class TrueRobot:
    """Kinematics of the as-built robot (its own model file, compiled alone) placed at its mount in S."""

    def __init__(self, server):
        w = server.world
        info = server.robot_info
        self.server = server
        self.world = w
        self.m = compile_model(os.path.join(server.robot_dir, "robot.xml"))
        self.d = mujoco.MjData(self.m)
        mt = info.mount
        self.R0 = _yaw(math.radians(float(mt["yaw_deg"])))
        self.p0 = np.array([float(v) for v in mt["xyz"]])
        self.joints = {a: list(info.arms[a].joints) for a in ARMS}
        self.qadr = {a: np.array([self.m.jnt_qposadr[self.m.joint(j).id] for j in self.joints[a]]) for a in ARMS}
        self.dadr = {a: np.array([self.m.jnt_dofadr[self.m.joint(j).id] for j in self.joints[a]]) for a in ARMS}
        self.lo = {a: np.array([self.m.jnt_range[self.m.joint(j).id][0] for j in self.joints[a]]) for a in ARMS}
        self.hi = {a: np.array([self.m.jnt_range[self.m.joint(j).id][1] for j in self.joints[a]]) for a in ARMS}
        self.tool = {a: self.m.site(info.arms[a].tool_site).id for a in ARMS}
        self.slice = {a: w.arm_slices[a] for a in ARMS}
        self.park = {a: np.array(info.park[self.slice[a]], float) for a in ARMS}
        self._jp = np.zeros((3, self.m.nv))
        self._jr = np.zeros((3, self.m.nv))
        # the cell's joint addresses of each arm (the true state)
        self.cell_qadr = {a: np.array(w._arm_qadr[self.slice[a]]) for a in ARMS}
        self.cell_dadr = {a: np.array(w._arm_dadr[self.slice[a]]) for a in ARMS}
        # the drive bank in the cell's joint order
        b, ix = w.drives.bank, w.drives.idx
        self.s = {a: b.s[ix][self.slice[a]].copy() for a in ARMS}
        self.delta = {a: b.delta[ix][self.slice[a]].copy() for a in ARMS}
        self.k = {a: b.k[ix][self.slice[a]].copy() for a in ARMS}
        self.b = {a: b.b[ix][self.slice[a]].copy() for a in ARMS}
        self.peak = {a: b.peak[ix][self.slice[a]].copy() for a in ARMS}
        self.rated = {a: b.rated[ix][self.slice[a]].copy() for a in ARMS}
        self.KPM = {a: b.KPM[ix][self.slice[a]].copy() for a in ARMS}
        self.KDM = {a: b.KDM[ix][self.slice[a]].copy() for a in ARMS}
        self.TM = {a: b.TM[ix][self.slice[a]].copy() for a in ARMS}
        self.bank = b
        self.bank_ix = ix

    # ------------------------------------------------------------------ the true state
    def q(self, arm):
        return self.world.data.qpos[self.cell_qadr[arm]].copy()

    def qd(self, arm):
        return self.world.data.qvel[self.cell_dadr[arm]].copy()

    def bias(self, arm):
        """Gravity and velocity-dependent joint torques of the robot at its true state (the cell's own dynamics)."""
        return self.world.data.qfrc_bias[self.cell_dadr[arm]].copy()

    # ------------------------------------------------------------------ kinematics in S
    def _set(self, arm, q):
        self.d.qpos[self.qadr[arm]] = q

    def fk(self, arm, q):
        """Tool site position and rotation in S at joint vector q of that arm."""
        self._set(arm, q)
        mujoco.mj_kinematics(self.m, self.d)
        sid = self.tool[arm]
        p = self.R0 @ self.d.site_xpos[sid] + self.p0
        R = self.R0 @ self.d.site_xmat[sid].reshape(3, 3)
        return p, R

    def jac(self, arm, q):
        """(p, R, Jp, Jr): tool pose in S and its position and rotation Jacobians (3 x n) over the arm's joints."""
        self._set(arm, q)
        mujoco.mj_kinematics(self.m, self.d)
        mujoco.mj_comPos(self.m, self.d)
        sid = self.tool[arm]
        mujoco.mj_jacSite(self.m, self.d, self._jp, self._jr, sid)
        da = self.dadr[arm]
        Jp = self.R0 @ self._jp[:, da]
        Jr = self.R0 @ self._jr[:, da]
        p = self.R0 @ self.d.site_xpos[sid] + self.p0
        R = self.R0 @ self.d.site_xmat[sid].reshape(3, 3)
        return p, R, Jp, Jr

    def ik(self, arm, p_t, d_t, q0, iters=12, margin=0.05, q_nom=None, w_null=0.05, w_rot=0.35, tol_p=5e-4,
           tol_a=math.radians(0.7)):
        """Damped least squares for the tool point at p_t with the tool's z axis along d_t (the turn about that
        axis is free), joints kept `margin` inside their ranges; a posture term pulls toward q_nom in the null space.
        Returns (q, position error m, angle error rad)."""
        lo, hi = self.lo[arm] + margin, self.hi[arm] - margin
        q = np.clip(np.asarray(q0, float).copy(), lo, hi)
        d_t = np.asarray(d_t, float) / max(1e-12, float(np.linalg.norm(d_t)))
        p_t = np.asarray(p_t, float)
        lam2 = 0.02 ** 2
        pe = ae = 1e9
        for _ in range(iters):
            p, R, Jp, Jr = self.jac(arm, q)
            a = R[:, 2]
            ep = p_t - p
            ea = np.cross(a, d_t)
            ca = float(np.clip(a @ d_t, -1.0, 1.0))
            pe, ae = float(np.linalg.norm(ep)), math.acos(ca)
            if pe < tol_p and ae < tol_a:
                break
            if ca < 0.0:
                n = float(np.linalg.norm(ea))
                ea = ea / n * 1.0 if n > 1e-9 else np.cross(a, [0.3, 0.2, 1.0])
            P = np.eye(3) - np.outer(a, a)
            J = np.vstack([Jp, w_rot * (P @ Jr)])
            e = np.concatenate([ep, w_rot * ea])
            JJt = J @ J.T + lam2 * np.eye(6)
            dq = J.T @ np.linalg.solve(JJt, e)
            if q_nom is not None:
                Jpinv = J.T @ np.linalg.inv(JJt)
                N = np.eye(len(q)) - Jpinv @ J
                dq = dq + N @ (w_null * (np.asarray(q_nom) - q))
            nrm = float(np.linalg.norm(dq))
            if nrm > 0.4:
                dq *= 0.4 / nrm
            q = np.clip(q + dq, lo, hi)
        p, R = self.fk(arm, q)
        pe = float(np.linalg.norm(p_t - p))
        ae = math.acos(float(np.clip(R[:, 2] @ d_t, -1.0, 1.0)))
        return q, pe, ae

    def face_ahead(self, arm):
        """How far the end effector's front lies ahead of its tool point along the tool's z axis (m): the largest
        tool-z coordinate of the collision pieces of the tool's body and of the bodies it carries (the fingers at
        the model's own posture, closed), in the robot model."""
        m = self.m
        d = mujoco.MjData(m)
        mujoco.mj_kinematics(m, d)
        sid = self.tool[arm]
        tb = int(m.site_bodyid[sid])
        pt, Rt = d.site_xpos[sid].copy(), d.site_xmat[sid].reshape(3, 3).copy()

        def carried(b):
            while b > 0:
                if b == tb:
                    return True
                b = int(m.body_parentid[b])
            return False
        best = None
        for g in range(m.ngeom):
            if not (m.geom_contype[g] or m.geom_conaffinity[g]) or not carried(int(m.geom_bodyid[g])):
                continue
            P = Clearance._geom_points(m, d, g)
            if P is None:
                continue
            z = float(np.max((P - pt) @ Rt[:, 2]))
            best = z if best is None else max(best, z)
        return 0.0 if best is None else best

    # ------------------------------------------------------------------ the drive frames
    def frame(self, arm, q, qd, tau, kp, kd):
        """The drive frame (module coordinates) that holds q at speed qd with the joint torque tau fed forward and the
        gains kp, kd: p = s (q - zero), v = s qd, t such that the module delivers tau at zero error."""
        s, dl, k, b = self.s[arm], self.delta[arm], self.k[arm], self.b[arm]
        p = s * (np.asarray(q, float) - dl)
        v = s * np.asarray(qd, float)
        t = (s * np.asarray(tau, float) - b) / k
        t = np.clip(t, -self.TM[arm], self.TM[arm])
        kp = np.clip(np.broadcast_to(np.asarray(kp, float), p.shape), 0.0, self.KPM[arm])
        kd = np.clip(np.broadcast_to(np.asarray(kd, float), p.shape), 0.0, self.KDM[arm])
        return {"p": p.tolist(), "v": v.tolist(), "kp": kp.tolist(), "kd": kd.tolist(), "tau": t.tolist()}

    def drive_torque(self, arm):
        """The modules' own torque figures now (module coordinates, the true values), and their thermal estimates."""
        b, ix, sl = self.bank, self.bank_ix, self.slice[arm]
        return b.u[ix][sl].copy(), b.heat[ix][sl].copy()


class ClearanceError(RuntimeError):
    """A keep-out the clearance model needs is not in the station's list of structure."""


# the keep-outs next to which the reference works: each must be in the station's structure list
NEEDED_KEEP_OUTS = ("head_camera_housing", "head_camera_rod", "robot_riser", "belt_rail_near_up",
                    "belt_rail_near_down", "belt_lip_near_up", "belt_lip_near_down", "belt_rail_far")


def station_keep_outs(server):
    """[(name, centre, half size, rotation)] of every part of the station's own structure list (the safety watch's
    ``structure``: every station part a robot contact with is a structure contact), each as its bounding box in S.
    Raises ClearanceError when a part of NEEDED_KEEP_OUTS is not in that list."""
    w = server.world
    watch = getattr(server, "watch", None)
    mask = getattr(watch, "structure", None)
    if mask is None:
        raise ClearanceError("the station has no structure list")
    m, d = w.model, w.data
    out = []
    for g in np.flatnonzero(np.asarray(mask, bool)):
        g = int(g)
        R = d.geom_xmat[g].reshape(3, 3).copy()
        aabb = np.asarray(m.geom_aabb[g], float)
        c = d.geom_xpos[g] + R @ aabb[:3]
        out.append((m.geom(g).name, c, aabb[3:].copy(), R))
    names = {o[0] for o in out}
    missing = [n for n in NEEDED_KEEP_OUTS if n not in names]
    if missing:
        raise ClearanceError("keep-outs missing from the station's structure list: %s" % ", ".join(missing))
    return out


class Clearance:
    """Point samples of each arm's collision pieces (body frames of the robot model) against boxes and points.

    Boxes: every part of the station's structure list (``station_keep_outs``: the head camera's housing and rod, the
    riser, the conveyor's rails, lips, shell and legs, the station's hardware). Points: the other arm at its posture
    and the base unit."""

    def __init__(self, robot, voxel=0.012, max_per_body=400):
        self.r = robot
        m = robot.m
        w = robot.world
        info = robot.server.robot_info
        self.body_pts = {}
        d = mujoco.MjData(m)
        mujoco.mj_kinematics(m, d)
        arm_bodies = {}
        for a in ARMS:
            root = m.body(info.arms[a].root).id
            bodies = [b for b in range(m.nbody) if self._under(m, b, root)]
            arm_bodies[a] = bodies
        self.arm_bodies = arm_bodies
        allarm = set(arm_bodies["left"]) | set(arm_bodies["right"])
        self.base_bodies = [b for b in range(1, m.nbody) if b not in allarm]
        rng = np.random.default_rng(0)
        for b in range(1, m.nbody):
            pts = []
            for g in range(m.ngeom):
                if m.geom_bodyid[g] != b or not (m.geom_contype[g] or m.geom_conaffinity[g]):
                    continue
                P = self._geom_points(m, d, g)
                if P is None:
                    continue
                Rb = d.xmat[b].reshape(3, 3)
                pts.append((P - d.xpos[b]) @ Rb)
            if not pts:
                continue
            P = np.vstack(pts)
            key = np.floor(P / voxel).astype(np.int64)
            _, first = np.unique(key, axis=0, return_index=True)
            P = P[np.sort(first)]
            if len(P) > max_per_body:
                P = P[rng.choice(len(P), max_per_body, replace=False)]
            self.body_pts[b] = P
        self.boxes = station_keep_outs(robot.server)
        self.box_names = [b[0] for b in self.boxes]
        self._bc = np.array([b[1] for b in self.boxes], float)          # (B, 3) centres
        self._bh = np.array([b[2] for b in self.boxes], float)          # (B, 3) half sizes
        self._bR = np.array([b[3] for b in self.boxes], float)          # (B, 3, 3) rotations
        self._d = mujoco.MjData(m)

    @staticmethod
    def _under(m, b, root):
        while b > 0:
            if b == root:
                return True
            b = m.body_parentid[b]
        return False

    @staticmethod
    def _geom_points(m, d, g):
        t = m.geom_type[g]
        Rg = d.geom_xmat[g].reshape(3, 3)
        pg = d.geom_xpos[g]
        if t == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            a, n = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
            V = m.mesh_vert[a:a + n]
            return V @ Rg.T + pg
        if t == mujoco.mjtGeom.mjGEOM_BOX:
            h = m.geom_size[g]
            c = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float) * h
            return c @ Rg.T + pg
        r = float(m.geom_rbound[g])
        return pg[None] + r * np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1.0]])

    def points(self, arm, q, other=None):
        """World points (S) of an arm's collision samples at joint vector q (the other arm at `other` or park)."""
        m, d = self.r.m, self._d
        d.qpos[self.r.qadr[arm]] = q
        o = "right" if arm == "left" else "left"
        d.qpos[self.r.qadr[o]] = self.r.park[o] if other is None else other
        mujoco.mj_kinematics(m, d)
        out = []
        for b in self.arm_bodies[arm]:
            P = self.body_pts.get(b)
            if P is None:
                continue
            out.append(P @ d.xmat[b].reshape(3, 3).T + d.xpos[b])
        W = np.vstack(out)
        return W @ self.r.R0.T + self.r.p0

    def fixed_points(self, arm, other=None):
        """World points of the other arm (at `other` or park) and of the base unit, except the base bodies that carry
        the arm's first link."""
        m, d = self.r.m, self._d
        o = "right" if arm == "left" else "left"
        d.qpos[self.r.qadr[o]] = self.r.park[o] if other is None else other
        mujoco.mj_kinematics(m, d)
        out = []
        for b in self.arm_bodies[o]:
            P = self.body_pts.get(b)
            if P is not None:
                out.append(P @ d.xmat[b].reshape(3, 3).T + d.xpos[b])
        W = np.vstack(out)
        return W @ self.r.R0.T + self.r.p0

    def box_distance(self, W):
        """{box name: smallest distance of the points W to that box} (negative inside)."""
        L = np.einsum("nbi,bij->nbj", np.asarray(W, float)[:, None, :] - self._bc[None], self._bR)
        q = np.abs(L) - self._bh[None]
        dist = np.linalg.norm(np.maximum(q, 0.0), axis=2) + np.minimum(np.max(q, axis=2), 0.0)
        mins = dist.min(axis=0)
        return {name: float(v) for name, v in zip(self.box_names, mins)}


class MoveGuard:
    """The clearance check of every move of either arm: before a tick's command is sent, each arm's next commanded
    posture is checked on the clearance model against the station's keep-out boxes (``Clearance.boxes``) and against
    the other arm where that arm really is (its measured posture) and where it is being sent (its command this tick).

    A move is allowed when its posture keeps both margins, or when it does not bring the arm closer than it already is
    (so an arm that is already inside a margin may always move away). A move that is not allowed is not sent: the arm
    holds its present command for that tick. Point samples are coarser than the clearance model's (one per ``voxel``)
    so that the check is cheap enough for every tick."""

    def __init__(self, clearance, margin_box=0.015, margin_arm=0.03, voxel=0.02, max_per_body=160):
        self.c = clearance
        self.r = clearance.r
        self.margin_box = float(margin_box)
        self.margin_arm = float(margin_arm)
        rng = np.random.default_rng(1)
        self.pts = {}
        for b, P in clearance.body_pts.items():
            key = np.floor(P / voxel).astype(np.int64)
            _, first = np.unique(key, axis=0, return_index=True)
            Q = P[np.sort(first)]
            if len(Q) > max_per_body:
                Q = Q[rng.choice(len(Q), max_per_body, replace=False)]
            self.pts[b] = Q
        self._d = mujoco.MjData(self.r.m)
        self._cache = {}
        self.stats = {a: {"checks": 0, "held": 0, "min_box_m": 9.0, "min_arm_m": 9.0, "min_box_name": None}
                      for a in ARMS}

    def points(self, arm, q):
        """World points (S) of an arm's coarse samples at joint vector q."""
        key = (arm, np.asarray(q, float).round(5).tobytes())
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        m, d = self.r.m, self._d
        d.qpos[self.r.qadr[arm]] = q
        mujoco.mj_kinematics(m, d)
        out = [self.pts[b] @ d.xmat[b].reshape(3, 3).T + d.xpos[b] for b in self.c.arm_bodies[arm] if b in self.pts]
        W = np.vstack(out) @ self.r.R0.T + self.r.p0
        if len(self._cache) > 16:
            self._cache.clear()
        self._cache[key] = W
        return W

    @staticmethod
    def _arm_distance(A, B, limit):
        """Smallest distance between two point sets (exact below `limit`; `limit` or more otherwise)."""
        lo = np.maximum(A.min(axis=0), B.min(axis=0))
        hi = np.minimum(A.max(axis=0), B.max(axis=0))
        gap = float(np.linalg.norm(np.maximum(lo - hi, 0.0)))
        if gap >= limit:
            return gap
        from scipy.spatial import cKDTree
        return float(cKDTree(B).query(A, distance_upper_bound=limit)[0].min())

    def slack(self, arm, q, others):
        """(slack, box distance, box name, arm distance): the smaller of the two distances less their margins, for the
        arm at q against the boxes and the other arm at each posture of `others`."""
        W = self.points(arm, q)
        bd = self.c.box_distance(W)
        name = min(bd, key=bd.get) if bd else None
        dbox = bd[name] if name else 9.0
        o = "right" if arm == "left" else "left"
        darm = 9.0
        for qo in others:
            if qo is None:
                continue
            darm = min(darm, self._arm_distance(W, self.points(o, qo), self.margin_arm + 0.05))
        return min(dbox - self.margin_box, darm - self.margin_arm), dbox, name, darm

    def allow(self, arm, q_now, q_next, others):
        """Whether the move of `arm` from command q_now to q_next is allowed (see the class text)."""
        st = self.stats[arm]
        st["checks"] += 1
        s_next, dbox, name, darm = self.slack(arm, q_next, others)
        ok = s_next >= 0.0 or s_next >= self.slack(arm, q_now, others)[0] - 1e-5
        if not ok:
            st["held"] += 1
            return False
        if dbox < st["min_box_m"]:                  # the smallest distances of the postures that were sent
            st["min_box_m"], st["min_box_name"] = round(dbox, 4), name
        st["min_arm_m"] = min(st["min_arm_m"], round(darm, 4))
        return True
