"""Can every work point be located through a wrist camera, whose pose on file is exact? (an observability record, not
a solver; a maintainer's tool, the task image's Python; the grader never runs it)

The fixed cameras' calibration on file is off their true poses (jar_sim.CALIB); the wrist cameras' is exact. This tool
records, from the truth of the simulation (truth projections and renders only, no detector, no image analysis),
whether every work point of observability.py's grid (the jar row, the area in front of it, the tray; each on the plane
of its true height) can be located through a wrist camera held over it:

  * the hand pose: the gripper axis vertical (the reference's top-down form, approach straight down, the fingers at a
    yaw), the wrist camera's centre H above the point (H = 0.15 m, and 0.10 m and 0.20 m), both hands tried. The
    reference has no inverse kinematics of its own: it moves a hand with the arm's operational-space controller
    (jar_sim.Arm.torque: the grip site's Jacobian, the posture HOME_Q in the null space, the joints' limits). The
    same pose is solved here on the unit's model by damped least squares on the grip site's Jacobian from HOME_Q, with
    HOME_Q pulled in the null space and every joint kept inside its limits. Reached = converged, and no arm touching
    the counter, the floor or the other arm (contacts already present at the home pose excepted: the robots' bases
    stand on the counter); contacts with a jar, a lid, a piece or the tray are recorded only (a grid point is a place
    on its plane, not a free-space pose). The fingers open;
  * in view: the point projects at least 1 px inside the image and no robot surface lies in front of it at its pixel
    (a segmentation and a depth render of the robots alone through the true camera);
  * the spread: the point's true pixel back-projected through the observation's pose on file (JarEnv.camera_pose)
    onto the plane of the point's true height; with SIGMA_PX of noise per pixel coordinate, two standard deviations
    of the horizontal position, in mm (and the located point's offset at zero noise beside it);
  * a sample, per unit, in the scene as it stands: a lid on a jar (jar row), a jar's neck with its lid set aside (jar
    row), that lid at the reference's lid spot (the area in front), a piece in the tray. Each target is driven to by
    the reference's own servo in the simulation (Reference.transit_r, or servo_l where only the left hand reaches),
    both hands open; at the state reached: every test point of the target projects inside the image and a
    segmentation render through the true camera shows the target's own body there; the target's visible share (its
    pixels with the robots drawn over its pixels with the robots not drawn); the spread of its centre.

The line, as registered before this tool first ran: "Line: 1 mm or less at two standard deviations for every work
point in every unit, in view. If a point fails at 0.15 m, repeat at 0.10 m and 0.20 m; the line is met if one of the
three heights meets it for every point." All three heights are computed for every point, so the verdict can be read
both as one height for all points and as one height for each point; the summary gives both.

Also recorded, with no line: the tray rim's top corners (the features of observability.py's tray_points) in each fixed
camera, the truth projection against the corner's place in a truth render: a segmentation and a depth render through
the true camera at the image's size and at SUPER times it; among the render's tray pixels within 3 px of the
projection, the one whose rendered surface point lies nearest the corner; its pixel centre against the projection
(px), and that surface point's distance from the corner (mm: 0 when the corner itself is drawn there).

    /opt/venv/bin/python3 -B tests/review/wrist_locating.py --out OUT.json [--units a,b] [--workers 3]
"""

import argparse
import json
import math
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
ORACLE = os.path.join(TASK, "solution", "oracle")
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
sys.dont_write_bytecode = True
for _k, _v in {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "MUJOCO_GL": "osmesa",
               "PYOPENGL_PLATFORM": "osmesa"}.items():
    os.environ.setdefault(_k, _v)
for _p in (TESTS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

import episode as EP  # noqa: E402
import jar_env as E  # noqa: E402
import jar_sim as S  # noqa: E402
import observability as OB  # noqa: E402

sys.path.append(ORACLE)                  # the reference (its jar_sim, jar_env and episode are the copies above, byte
import reference as REF  # noqa: E402    # for byte)

SIGMA_PX = 0.3
LINE_MM = 1.0
HEIGHTS = (0.15, 0.10, 0.20)
YAWS = (0.0, math.pi / 2, -math.pi / 2, math.pi, math.pi / 4, -math.pi / 4, 3 * math.pi / 4, -3 * math.pi / 4)
IK_ITERS, IK_TOL_P, IK_TOL_R, IK_DAMP, NULL_GAIN = 300, 1e-4, 1e-4, 1e-4, 0.1
SUPER = 4
GEOM = int(mujoco.mjtObj.mjOBJ_GEOM)
SIDES = ("r", "l")


def tmat(R, p):
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = np.asarray(R, float).reshape(3, 3), p
    return T


def region_of(X):
    if abs(X[0] - S.TRAY_XY[0]) <= 0.07 and abs(X[1] - S.TRAY_XY[1]) <= 0.06:
        return "tray"
    return "jar_row" if X[0] >= 0.49 else "front"


def work_points():
    """observability.py's work points of the three fixed cameras, once each."""
    pts, seen = [], set()
    for cam in ("overhead", "front", "tray"):
        for X in OB.work_points(cam):
            key = tuple(np.round(X, 6))
            if key not in seen:
                seen.add(key)
                pts.append(np.asarray(X, float))
    return pts


def options():
    full = S.scene_option()
    robots = mujoco.MjvOption()
    robots.sitegroup[:] = 0
    robots.geomgroup[:] = 0
    robots.geomgroup[1] = 1                   # the robots' visual meshes only (the counter's parts are group 0)
    norobots = mujoco.MjvOption()
    norobots.sitegroup[:] = 0
    norobots.geomgroup[:] = 1
    norobots.geomgroup[1] = 0
    norobots.geomgroup[S.HIDDEN_GROUP] = 0
    return full, robots, norobots


def spread_mm(K, T_file, px, z):
    """Two standard deviations (mm) of the horizontal position of the point at pixel px back-projected through T_file
    onto the plane z, with SIGMA_PX per pixel coordinate; and the located point at zero noise."""
    J = np.zeros((2, 2))
    h = 1e-3
    for k in range(2):
        e = np.zeros(2)
        e[k] = h
        a = OB.backproject(K, T_file, px + e, z)[:2]
        b = OB.backproject(K, T_file, px - e, z)[:2]
        J[:, k] = (a - b) / (2 * h)
    lam = float(np.linalg.eigvalsh(SIGMA_PX ** 2 * J @ J.T).max())
    return 2 * math.sqrt(max(lam, 0.0)) * 1e3, OB.backproject(K, T_file, px, z)


class Unit(object):
    def __init__(self, uid, props):
        self.uid = uid
        self.env = E.JarEnv(props, uid, render=False)
        self.ep = EP.Episode(self.env, OB.SEED)
        self.ep.reset()
        self.w = self.env.w
        self.m, self.d = self.w.m, self.w.d
        self.ref = REF.Reference(self.ep)
        self.dk = mujoco.MjData(self.m)
        self.home = self.d.qpos.copy()
        self.full, self.robots, self.norobots = options()
        self.rend = {}
        self.tray = self.m.body("tray").id
        self.cid = {cam: self.m.camera(S.MJ_CAMERA[cam]).id for cam in S.MJ_CAMERA}
        self.dk.qpos[:] = self.home
        mujoco.mj_fwdPosition(self.m, self.dk)
        self.Tsc = {}
        for s in SIDES:                       # the wrist camera's pose in its grip site's frame (rigid on the hand)
            a = self.w.arms[s]
            Ts = tmat(self.dk.site_xmat[a.site], self.dk.site_xpos[a.site])
            R, p = S.cam_pose(self.dk, self.cid["wrist_" + s])
            self.Tsc[s] = np.linalg.inv(Ts) @ tmat(R, p)
        self.baseline = set(self.contacts(self.dk))
        self.jp, self.jr = np.zeros((3, self.m.nv)), np.zeros((3, self.m.nv))

    # --- names and contacts ---------------------------------------------------------------------
    def part(self, g):
        b = int(self.m.geom_bodyid[g])
        return self.m.geom(g).name if b == 0 else self.m.body(b).name

    @staticmethod
    def arm_of(name):
        return name[0] if name[:2] in ("l_", "r_") else None

    def contacts(self, d):
        out = []
        n = int(d.ncon)
        if n == 0:
            return out
        con = d.contact
        g = getattr(con, "geom", None)
        if g is not None and np.size(g) >= 2 * n:
            G = np.asarray(g).reshape(-1, 2)[:n]
        else:
            G = np.stack([np.asarray(con.geom1).reshape(-1)[:n], np.asarray(con.geom2).reshape(-1)[:n]], axis=1)
        for g1, g2 in G:
            a, b = self.part(int(g1)), self.part(int(g2))
            if self.arm_of(a) or self.arm_of(b):
                out.append(tuple(sorted((a, b))))
        return out

    def classify(self, side, pairs):
        block, scene, own = set(), set(), set()
        for pr in pairs:
            if pr in self.baseline:
                continue
            arms = [self.arm_of(x) for x in pr]
            if side not in arms:
                continue
            other = pr[1] if arms[0] == side else pr[0]
            oa = self.arm_of(other)
            if oa == side:
                own.add(pr)
            elif oa is not None or other in ("table", "floor"):
                block.add(pr)
            else:
                scene.add(pr)
        return sorted(block), sorted(scene), sorted(own)

    # --- renders ----------------------------------------------------------------------------------
    def renderer(self, w, h, kind):
        key = (w, h, kind)
        if key not in self.rend:
            if w > self.m.vis.global_.offwidth or h > self.m.vis.global_.offheight:
                self.m.vis.global_.offwidth = max(w, self.m.vis.global_.offwidth)
                self.m.vis.global_.offheight = max(h, self.m.vis.global_.offheight)
            r = mujoco.Renderer(self.m, h, w)
            if kind == "seg":
                r.enable_segmentation_rendering()
            else:
                r.enable_depth_rendering()
            self.rend[key] = r
        return self.rend[key]

    def render(self, d, cam, opt, kind, scale=1):
        w, h, _f = S.camera_size(cam)
        r = self.renderer(w * scale, h * scale, kind)
        r.update_scene(d, camera=self.cid[cam], scene_option=opt)
        return r.render()

    def bodies(self, seg):
        """The body shown at every pixel of a segmentation render (-1: none)."""
        oid, oty = seg[..., 0], seg[..., 1]
        return np.where((oty == GEOM) & (oid >= 0), self.m.geom_bodyid[np.clip(oid, 0, None)], -1)

    def body_at(self, seg, px):
        oid, otype = seg[int(px[1]), int(px[0])]
        if otype != GEOM or oid < 0:
            return -1
        return int(self.m.geom_bodyid[oid])

    def close(self):
        for r in self.rend.values():
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass

    # --- the hand pose ----------------------------------------------------------------------------
    def hand_R(self, side, yaw):
        return self.ref.grasp_R(side, np.array([0.0, 0.0, -1.0]), np.array([math.cos(yaw), math.sin(yaw), 0.0]))

    def solve(self, side, R_t, cam_at):
        """Joint angles that put the wrist camera of `side` at cam_at with the grip site at orientation R_t (the other
        arm and the scene as at reset); None if not reached. Leaves self.dk at the pose."""
        m, dk, a = self.m, self.dk, self.w.arms[side]
        p_t = np.asarray(cam_at, float) - R_t @ self.Tsc[side][:3, 3]
        dk.qpos[:] = self.home
        dk.qpos[a.gq[0]], dk.qpos[a.gq[1]] = 0.04, -0.04
        q = S.HOME_Q.copy()
        ok = False
        for it in range(IK_ITERS):
            dk.qpos[a.jq] = q
            mujoco.mj_kinematics(m, dk)
            mujoco.mj_comPos(m, dk)
            ep = p_t - dk.site_xpos[a.site]
            er = REF.rotvec(R_t @ dk.site_xmat[a.site].reshape(3, 3).T)
            if np.linalg.norm(ep) < IK_TOL_P and np.linalg.norm(er) < IK_TOL_R:
                ok = True
                break
            mujoco.mj_jacSite(m, dk, self.jp, self.jr, a.site)
            J = np.vstack([self.jp, self.jr])[:, a.jv]
            npn, nrn = np.linalg.norm(ep), np.linalg.norm(er)
            e = np.concatenate([ep * min(1.0, 0.05 / max(npn, 1e-12)), er * min(1.0, 0.2 / max(nrn, 1e-12))])
            dq = J.T @ np.linalg.solve(J @ J.T + IK_DAMP * np.eye(6), e)
            if it < IK_ITERS - 100:                # the posture pull, then plain Gauss-Newton steps to converge
                N = np.eye(7) - np.linalg.pinv(J) @ J
                dq += N @ (NULL_GAIN * (S.HOME_Q - q))
            q = np.clip(q + dq, a.q_lo, a.q_hi)
        dk.qpos[a.jq] = q
        mujoco.mj_fwdPosition(m, dk)
        if not ok:
            return None
        block, scene, own = self.classify(side, self.contacts(dk))
        margin = float(min(np.min(q - a.q_lo), np.min(a.q_hi - q)))
        return {"q": q, "block": block, "scene": scene, "own": own, "limit_margin_rad": round(margin, 4)}

    def pose_for(self, side, X, h):
        """The first yaw (YAWS order) at which `side` reaches with its camera h above X: (yaw, R_t, solution), or
        None."""
        cam_at = np.asarray(X, float) + [0.0, 0.0, h]
        self.why = []
        for yaw in YAWS:
            R_t = self.hand_R(side, yaw)
            sol = self.solve(side, R_t, cam_at)
            if sol is not None and not sol["block"]:
                return yaw, R_t, sol
            self.why.append("not converged" if sol is None
                            else "touches " + ", ".join("-".join(c) for c in sol["block"]))
        return None

    # --- the grid ---------------------------------------------------------------------------------
    def grid(self, pts):
        rows = []
        for X in pts:
            row = {"x": [round(float(v), 4) for v in X], "region": region_of(X), "h": {}}
            for h in HEIGHTS:
                per = {}
                for side in SIDES:
                    cam = "wrist_" + side
                    try:
                        got = self.pose_for(side, X, h)
                        if got is None:
                            per[side] = {"reached": False, "why": sorted(set(self.why))[:4]}
                            continue
                        yaw, R_t, sol = got
                        dk = self.dk
                        R, p = S.cam_pose(dk, self.cid[cam])
                        T_true = tmat(R, p)
                        T_file = self.env.camera_pose(cam, dk)
                        K = self.env.camera_matrix(cam)
                        W, H, _f = S.camera_size(cam)
                        px, z = OB.project(K, T_true, X)
                        inside = bool(z > 0.02 and 1 <= px[0] < W - 1 and 1 <= px[1] < H - 1)
                        hidden = None
                        if inside:
                            seg = self.render(dk, cam, self.robots, "seg")
                            dep = self.render(dk, cam, self.robots, "depth")
                            hidden = bool(self.body_at(seg, px) >= 0 and dep[int(px[1]), int(px[0])] < z - 1e-3)
                        sp, Xl = spread_mm(K, T_file, px, X[2])
                        per[side] = {"reached": True, "yaw": round(yaw, 4), "inside": inside, "hidden_by_hand": hidden,
                                     "in_view": bool(inside and not hidden), "spread_mm": round(sp, 4),
                                     "offset_at_zero_noise_mm": round(float(np.linalg.norm(Xl[:2] - X[:2])) * 1e3, 6),
                                     "camera_off_target_mm": round(float(np.linalg.norm(p - (X + [0, 0, h]))) * 1e3, 4),
                                     "px": [round(float(v), 2) for v in px], "depth_m": round(float(z), 4),
                                     "limit_margin_rad": sol["limit_margin_rad"],
                                     "scene_contacts": ["-".join(c) for c in sol["scene"]],
                                     "own_contacts": ["-".join(c) for c in sol["own"]]}
                    except Exception as exc:  # noqa: BLE001 - recorded; an error is not a pass
                        per[side] = {"reached": False, "error": "{}: {}".format(type(exc).__name__, str(exc)[:200])}
                met = any(v.get("reached") and v.get("in_view") and v.get("spread_mm", 1e9) <= LINE_MM
                          for v in per.values())
                best = min((v["spread_mm"] for v in per.values() if v.get("reached") and v.get("in_view")),
                           default=None)
                row["h"]["%.2f" % h] = {"met": bool(met), "best_spread_mm": best, "hands": per}
            rows.append(row)
        return rows

    # --- the corners (no line) --------------------------------------------------------------------
    def corners(self):
        d = self.d
        out = {}
        corners = OB.tray_points()
        for cam in ("overhead", "front", "tray"):
            R, p = S.cam_pose(d, self.cid[cam])
            T_true = tmat(R, p)
            K = self.env.camera_matrix(cam)
            W, H, _f = S.camera_size(cam)
            seg1 = self.render(d, cam, self.full, "seg")
            res = []
            for k, X in enumerate(corners):
                px, z = OB.project(K, T_true, X)
                rec = {"corner": ("inner" if k < 4 else "outer") + str(k % 4), "px": [round(float(v), 3) for v in px]}
                inside = bool(z > 0.02 and 1 <= px[0] < W - 1 and 1 <= px[1] < H - 1)
                rec["visible"] = bool(inside and self.body_at(seg1, px) == self.tray)
                res.append(rec)
            for s in (1, SUPER):
                seg = self.render(d, cam, self.full, "seg", scale=s)
                dep = self.render(d, cam, self.full, "depth", scale=s)
                Ks = K.copy()
                Ks[:2, :] *= s
                Kinv = np.linalg.inv(Ks)
                for rec, X in zip(res, corners):
                    if not rec["visible"]:
                        continue
                    px = np.array(rec["px"], float)
                    c = T_true[:3, :3].T @ (X - T_true[:3, 3])
                    ps = np.array([K[0, 0] * c[0] / c[2] + K[0, 2], K[1, 1] * c[1] / c[2] + K[1, 2]]) * s
                    r = 3 * s
                    i0, i1 = max(0, int(math.floor(ps[0] - r))), min(W * s - 1, int(math.ceil(ps[0] + r)))
                    j0, j1 = max(0, int(math.floor(ps[1] - r))), min(H * s - 1, int(math.ceil(ps[1] + r)))
                    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
                    oid, oty = seg[j0:j1 + 1, i0:i1 + 1, 0], seg[j0:j1 + 1, i0:i1 + 1, 1]
                    body = np.where((oty == GEOM) & (oid >= 0), self.m.geom_bodyid[np.clip(oid, 0, None)], -1)
                    mask = body == self.tray
                    if not mask.any():
                        rec["s%d" % s] = None
                        continue
                    u, v = ii[mask] + 0.5, jj[mask] + 0.5
                    zz = dep[j0:j1 + 1, i0:i1 + 1][mask].astype(float)
                    rays = Kinv @ np.vstack([u, v, np.ones_like(u)])
                    P = (T_true[:3, :3] @ (rays * zz)).T + T_true[:3, 3]
                    dist = np.linalg.norm(P - X, axis=1)
                    b = int(np.argmin(dist))
                    place = np.array([u[b], v[b]]) / s
                    own = dep[min(int(ps[1]), H * s - 1), min(int(ps[0]), W * s - 1)]
                    rec["s%d" % s] = {"place_px": [round(float(x), 3) for x in place],
                                      "residual_px": round(float(np.linalg.norm(place - px)), 4),
                                      "residual_xy_px": [round(float(x), 4) for x in place - px],
                                      "surface_gap_mm": round(float(dist[b]) * 1e3, 4),
                                      "depth_at_projection_minus_corner_mm": round((float(own) - float(c[2])) * 1e3, 4)}
            out[cam] = res
        return out

    # --- the sample in the scene ------------------------------------------------------------------
    def set_lid_aside(self, j):
        """The lid of jar j set free and stood at the reference's lid spot (truth: a state set for the record)."""
        w, m, d = self.w, self.m, self.d
        w._release(j)
        m.geom_group[w.g_lid[j]] = S.HIDDEN_GROUP      # the threaded lid's (invisible) shape: drawn by no camera
        q, v = w.lidf_q[j], w.lidf_v[j]
        spot = (REF.LID_SPOT_X, w.jar_start[j][1] + REF.LID_SPOT_DY)
        d.qpos[q:q + 7] = [spot[0], spot[1], S.TABLE_Z + S.LID_H / 2 + 0.0005, 1, 0, 0, 0]
        d.qvel[v:v + 6] = 0
        mujoco.mj_forward(m, d)
        for _ in range(10):
            self.ref.tick(self.ref.R.pos(), self.ref.R.R(), -1)

    def lid_target(self, body, r):
        top = self.d.xpos[body] + [0.0, 0.0, S.LID_H / 2]
        pts = [top] + [top + [0.7 * r * math.cos(a), 0.7 * r * math.sin(a), 0.0]
                       for a in np.arange(8) * math.pi / 4]
        return top, pts, int(body)

    def neck_target(self, j):
        w = self.w
        jar = w.unit["jars"][j]
        top = w.neck_top(j)
        rr = jar["lid_r"] - 0.006
        pts = [top + [rr * math.cos(a), rr * math.sin(a), 0.0] for a in np.arange(8) * math.pi / 4]
        return top, pts, int(w.jar[j])

    def piece_target(self, i):
        w, d = self.w, self.d
        b = w.pieces[i]
        half = S.KINDS[w.episode["pieces"][i]["kind"]]["half"]
        Rb = d.xmat[b].reshape(3, 3)
        top = d.xpos[b] + [0.0, 0.0, half[2]]
        pts = [top] + [top + Rb @ np.array(o) for o in ((0.6 * half[0], 0, 0), (-0.6 * half[0], 0, 0),
                                                        (0, 0.6 * half[1], 0), (0, -0.6 * half[1], 0))]
        return top, pts, int(b)

    def drive(self, side, R_t, cam_at):
        """The reference's servo to the pose that puts the camera at cam_at (the kinematic solve's grip-site pose)."""
        ref = self.ref
        p_site = np.asarray(cam_at, float) - R_t @ self.Tsc[side][:3, 3]
        if side == "r":
            ref.transit_r(p_site[:2], p_site[2], R_t, -1)
            ref.servo_r(p_site, R_t, -1, speed=0.01, tol=0.001, max_steps=80)
            for _ in range(5):
                ref.tick(p_site, R_t, -1)
        else:
            ref.servo_l(p_site + [0.0, 0.0, 0.15], R_t, -1, max_steps=150)
            ref.servo_l(p_site, R_t, -1, speed=0.01, tol=0.001, max_steps=120)
        return p_site

    def back_off(self, side):
        ref = self.ref
        if side == "r":
            ref.servo_r(ref.R.pos() + [0.0, 0.0, 0.10], ref.R.R(), -1, max_steps=40)
        else:
            ref.servo_l(ref.L.pos() + [0.0, 0.0, 0.15], ref.L.R(), -1, max_steps=60)
            ref.hold = None

    def sample_one(self, name, target):
        rec = {"target": name, "tries": []}
        for h in HEIGHTS:
            X, pts, body = target()
            got, side = None, None
            for s in SIDES:                        # the right hand (the reference's working hand) first
                got = self.pose_for(s, X, h)
                if got is not None:
                    side = s
                    break
            if got is None:
                rec["tries"].append({"h": h, "reached": False})
                continue
            yaw, R_t, _sol = got
            cam = "wrist_" + side
            t0 = self.w.t
            self.drive(side, R_t, X + [0.0, 0.0, h])
            X, pts, body = target()                # where the target stands now
            d = self.d
            R, p = S.cam_pose(d, self.cid[cam])
            T_true = tmat(R, p)
            T_file = self.env.camera_pose(cam)
            K = self.env.camera_matrix(cam)
            W, H, _f = S.camera_size(cam)
            hand = self.w.arms[side]
            seg = self.render(d, cam, self.full, "seg")
            seg0 = self.render(d, cam, self.norobots, "seg")
            bodies, bodies0 = self.bodies(seg), self.bodies(seg0)
            n_full, n_bare = int((bodies == body).sum()), int((bodies0 == body).sum())
            views = []
            for P in pts:
                pp, z = OB.project(K, T_true, P)
                inside = bool(z > 0.02 and 1 <= pp[0] < W - 1 and 1 <= pp[1] < H - 1)
                views.append(bool(inside and bodies[int(pp[1]), int(pp[0])] == body))
            px, _z = OB.project(K, T_true, X)
            sp, Xl = spread_mm(K, T_file, px, X[2])
            err_R = math.degrees(np.linalg.norm(REF.rotvec(R_t @ hand.R().T)))
            ok = bool(all(views) and sp <= LINE_MM)
            rec["tries"].append({"h": h, "reached": True, "hand": side, "yaw": round(yaw, 4),
                                 "servo_steps": int(self.w.t - t0),
                                 "camera_off_commanded_mm": round(float(np.linalg.norm(p - (X + [0, 0, h]))) * 1e3, 2),
                                 "hand_angle_off_deg": round(err_R, 3),
                                 "test_points_in_view": "%d of %d" % (sum(views), len(views)),
                                 "visible_share": round(n_full / n_bare, 4) if n_bare else None,
                                 "target_pixels": [n_full, n_bare],
                                 "centre_px": [round(float(v), 1) for v in px],
                                 "spread_mm": round(sp, 4),
                                 "offset_at_zero_noise_mm": round(float(np.linalg.norm(Xl[:2] - X[:2])) * 1e3, 4),
                                 "met": ok})
            self.back_off(side)
            if ok:
                break
        rec["met"] = any(t.get("met") for t in rec["tries"])
        return rec

    def sample(self):
        w = self.w
        jy = [float(w.jar_pos(k)[1]) for k in range(w.nj)]
        j_right = int(np.argmin([abs(y + 0.17) for y in jy]))
        j_mid = int(np.argmin([abs(y) for y in jy]))
        out = []
        lr = lambda j: w.unit["jars"][j]["lid_r"]          # noqa: E731
        out.append(self.sample_one("jar row: the lid on the jar at the right place",
                                   lambda: self.lid_target(w.lid[j_right], lr(j_right))))
        self.set_lid_aside(j_mid)
        out.append(self.sample_one("jar row: the middle jar's neck, its lid set aside",
                                   lambda: self.neck_target(j_mid)))
        out.append(self.sample_one("front: that lid at the reference's lid spot",
                                   lambda: self.lid_target(w.lidf[j_mid], lr(j_mid))))
        i_star = int(np.argmin([np.linalg.norm(self.d.xpos[b][:2] - S.TRAY_XY) for b in w.pieces]))
        out.append(self.sample_one("tray: the piece nearest the tray's centre", lambda: self.piece_target(i_star)))
        return out


def run_unit(args):
    uid, props = args
    t0 = time.time()
    u = Unit(uid, props)
    try:
        res = {"baseline_contacts": ["-".join(c) for c in sorted(u.baseline)]}
        res["corners"] = u.corners()
        res["grid"] = u.grid(work_points())
        res["sample"] = u.sample()
    finally:
        u.close()
    res["seconds"] = round(time.time() - t0, 1)
    return uid, res


def summarise(units):
    s = {"line_mm": LINE_MM, "sigma_px": SIGMA_PX, "heights_m": list(HEIGHTS)}
    per_h = {}
    for h in HEIGHTS:
        key = "%.2f" % h
        rows = [(uid, r) for uid, u in units.items() for r in u["grid"]]
        fails = [(uid, r["x"], r["region"]) for uid, r in rows if not r["h"][key]["met"]]
        worst = {}
        for uid, r in rows:
            b = r["h"][key]["best_spread_mm"]
            reg = r["region"]
            if b is not None:
                worst[reg] = max(worst.get(reg, 0.0), b)
        reach = {side: sum(1 for _u, r in rows if r["h"][key]["hands"][side].get("reached")) for side in SIDES}
        errors = sum(1 for _u, r in rows for v in r["h"][key]["hands"].values() if "error" in v)
        per_h[key] = {"points": len(rows), "met": len(rows) - len(fails), "not_met": [list(f) for f in fails[:40]],
                      "n_not_met": len(fails), "worst_best_spread_mm_by_region": worst,
                      "reached_by_hand": reach, "errors": errors}
    s["by_height"] = per_h
    every_point = all(any(r["h"]["%.2f" % h]["met"] for h in HEIGHTS) for u in units.values() for r in u["grid"])
    one_height = [("%.2f" % h) for h in HEIGHTS if per_h["%.2f" % h]["n_not_met"] == 0]
    samples = [t for u in units.values() for t in u["sample"]]
    s["sample_met"] = "%d of %d" % (sum(1 for t in samples if t["met"]), len(samples))
    s["grid_met_one_height_for_all_points"] = one_height
    s["grid_met_some_height_for_each_point"] = bool(every_point)
    s["all_met_one_height_reading"] = bool(one_height) and all(t["met"] for t in samples)
    s["all_met_each_point_reading"] = bool(every_point) and all(t["met"] for t in samples)
    cr = {}
    for u in units.values():
        for cam, res in u["corners"].items():
            for rec in res:
                if not rec["visible"]:
                    continue
                for sc in ("s1", "s%d" % SUPER):
                    v = rec.get(sc)
                    if v:
                        cr.setdefault(cam, {}).setdefault(sc, []).append((v["residual_px"], v["surface_gap_mm"]))
    s["corners"] = {cam: {sc: {"n": len(v), "residual_px_median": round(float(np.median([x[0] for x in v])), 4),
                               "residual_px_max": round(float(max(x[0] for x in v)), 4),
                               "surface_gap_mm_max": round(float(max(x[1] for x in v)), 4)}
                          for sc, v in d.items()} for cam, d in cr.items()}
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--units", default="")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    units = dict(json.load(open(os.path.join(TESTS, "units.json")))["units"])
    units.update(json.load(open(BENCH))["units"])
    names = [x for x in a.units.split(",") if x] or sorted(units)
    jobs = [(uid, units[uid]) for uid in names]
    res = {}
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(max(1, min(a.workers, len(jobs))), maxtasksperchild=1) as pool:
        for uid, r in pool.imap_unordered(run_unit, jobs):
            res[uid] = r
            g = r["grid"]
            print(uid, json.dumps({"met_0.15": sum(1 for x in g if x["h"]["0.15"]["met"]), "points": len(g),
                                   "sample": [t["met"] for t in r["sample"]], "seconds": r["seconds"]}), flush=True)
    summary = summarise(res)
    with open(a.out, "w") as f:
        json.dump({"summary": summary, "units": res}, f, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
