"""Can a unit's camera error be found on site from what the agent is given? (an observability check, not a solver;
a maintainer's tool, the task image's Python; the grader never runs it)

For each unit (the six scored ones and the three commissioning benches) and each camera, from the truth of the
simulation (no detector, no image analysis beyond a visibility check):

  * features: points whose world positions the agent can compute from its givens and whose pixels a camera shows:
    the tray rim's top corners (the sheets give the tray's place and size), the robots' bases (their base links),
    and gripper parts at the kinematics (the robot's model files are in the image): at each of 6 poses of the right
    hand (12 with --poses 12: the left hand's mirrored poses too), the origins of the hand's last links, its hand,
    its gripper body and its fingers (FEATURE_BODIES), and the centres of the two finger pads. For a wrist camera: the three lids on their jars seen from 6
    hand poses (12) over a lid, at three yaws of the hand, each lid's position three unknowns of the fit (the agent
    does not know where a jar stands or how tall it is), the tray rim's corners when in view, and the hand's own
    fingers;
  * each feature is kept only when it projects inside the image and a segmentation render through the true camera
    shows its own body at its pixel (in view and not hidden);
  * J_f, the Jacobian of the features' pixels with respect to the six components of the camera's calibration error
    (and the wrist case's three lid unknowns); with SIGMA_PX of noise per pixel coordinate the error's covariance is
    SIGMA_PX^2 (J_f^T J_f)^-1;
  * J_p, the Jacobian of where the camera, its error so estimated, puts a work point (the true pixel back-projected
    onto the point's true height) with respect to the same six components; each work point's spread is
    2 * sqrt(the largest eigenvalue of J_p cov J_p^T) (two standard deviations, horizontal).

Line, set before the check was first run: every work point within 1 mm for `overhead` and `front`, 0.5 mm for
`tray`, and 1 mm for a point 0.1 m in front of a wrist camera, in every unit. A camera class that does not meet it at
6 and then at 12 hand poses gets no calibration error (its bound zero, said in the sheets: unit_cams.py rule 6).

    /opt/venv/bin/python3 -B tests/review/observability.py --out OUT.json [--poses 6|12] [--units a,b]
"""

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
sys.dont_write_bytecode = True
sys.path.insert(0, TESTS)
os.environ.setdefault("MUJOCO_GL", "osmesa")
os.environ.setdefault("PYOPENGL_PLATFORM", "osmesa")

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

import jar_env as E  # noqa: E402
import jar_sim as S  # noqa: E402

SIGMA_PX = 0.3
SEED = 424242                      # a maintainer's episode (not a graded, candidate or development seed)
LINE_MM = {"overhead": 1.0, "front": 1.0, "tray": 0.5, "wrist_l": 1.0, "wrist_r": 1.0}
POSES = {                          # right-hand positions the arm is driven to (world, m)
    "table": [(0.40, -0.20, 0.90), (0.45, -0.02, 0.95), (0.38, 0.08, 1.00), (0.33, -0.10, 0.88),
              (0.42, -0.30, 0.93), (0.30, -0.25, 0.98)],
    "tray": [(0.29, -0.40, 0.88), (0.35, -0.44, 0.90), (0.31, -0.45, 0.93), (0.34, -0.39, 0.95),
             (0.28, -0.43, 0.97), (0.36, -0.41, 0.86)],
}
WRIST_VIEWS = [(0.00, 0.00, 0.12, 0.0), (0.02, 0.01, 0.15, 0.5), (-0.02, 0.015, 0.18, -0.5),
               (0.015, -0.02, 0.13, 0.5), (-0.015, -0.015, 0.16, -0.5), (0.0, 0.025, 0.20, 0.0)]
                                   # the hand over a lid: offset from its top (m) and the hand's yaw (rad)
FEATURE_BODIES = ("link5", "link6", "link7", "right_hand", "g_right_gripper", "g_leftfinger", "g_rightfinger",
                  "g_finger_joint1_tip", "g_finger_joint2_tip")
BASE_BODIES = ("link0",)


def rotvec_mat(v):
    return S.axis_angle_mat(v)


def err_matrix(p):
    """The 4 x 4 error for parameters p = [rx, ry, rz (rad), tx, ty, tz (m)] (camera frame)."""
    T = np.eye(4)
    T[:3, :3] = rotvec_mat(p[:3])
    T[:3, 3] = p[3:6]
    return T


def project(K, T_cam, X):
    """Pixel of world point X through camera pose T_cam (OpenCV frame)."""
    c = T_cam[:3, :3].T @ (np.asarray(X, float) - T_cam[:3, 3])
    return np.array([K[0, 0] * c[0] / c[2] + K[0, 2], K[1, 1] * c[1] / c[2] + K[1, 2]]), c[2]


def backproject(K, T_cam, px, z):
    d = np.linalg.inv(K) @ np.array([px[0], px[1], 1.0])
    dw = T_cam[:3, :3] @ d
    s = (z - T_cam[2, 3]) / dw[2]
    return T_cam[:3, 3] + s * dw


class Unit(object):
    def __init__(self, uid, props):
        self.uid, self.props = uid, props
        self.env = E.JarEnv(props, uid, render=False)
        self.obs = self.env.reset(SEED)
        self.w = self.env.w
        self.m, self.d = self.w.m, self.w.d
        self.renderers = {}

    def true_pose(self, cam):
        R, pc = S.cam_pose(self.d, self.m.camera(S.MJ_CAMERA[cam]).id)
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = R, pc
        return T

    def K(self, cam):
        return self.env.camera_matrix(cam)

    def drive(self, side, target, steps=120, yaw=None):
        a = self.w.arms[side]
        R0 = getattr(self, "_R0", {}).get(side)
        if R0 is None:
            self.__dict__.setdefault("_R0", {})[side] = R0 = a.R()
        Rt = S.axis_angle_mat([0.0, 0.0, yaw]) @ R0 if yaw is not None else R0
        for _ in range(steps):
            dp = np.asarray(target, float) - a.pos()
            Re = Rt @ a.R().T
            dr = 0.5 * np.array([Re[2, 1] - Re[1, 2], Re[0, 2] - Re[2, 0], Re[1, 0] - Re[0, 1]])
            n, nr = np.linalg.norm(dp), np.linalg.norm(dr)
            if n < 0.002 and nr < 0.01:
                break
            dp = dp * min(1.0, 0.02 / max(n, 1e-9))
            dr = dr * min(1.0, 0.1 / max(nr, 1e-9))
            act = {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0}
            act[side] = list(dp) + list(dr) + [0.0]
            self.env.step(act)
        for _ in range(10):
            self.env.step({"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0})

    def seg(self, cam):
        w, h, _f = S.camera_size(cam)
        if (w, h) not in self.renderers:
            self.renderers[(w, h)] = mujoco.Renderer(self.m, h, w)
        r = self.renderers[(w, h)]
        r.enable_segmentation_rendering()
        r.update_scene(self.d, camera=self.m.camera(S.MJ_CAMERA[cam]).id, scene_option=S.scene_option())
        return r.render()

    def visible(self, cam, X, body_ids, seg=None):
        T = self.true_pose(cam)
        px, depth = project(self.K(cam), T, X)
        w, h, _f = S.camera_size(cam)
        if depth <= 0.02 or not (1 <= px[0] < w - 1 and 1 <= px[1] < h - 1):
            return False
        seg = self.seg(cam) if seg is None else seg
        oid, otype = seg[int(px[1]), int(px[0])]
        if otype != int(mujoco.mjtObj.mjOBJ_GEOM) or oid < 0:
            return False
        return int(self.m.geom_bodyid[oid]) in body_ids


def pad_points(u, side):
    a = u.w.arms[side]
    return [u.d.geom_xpos[g].copy() for g in a.pads]


def finger_bodies(u, side):
    """The bodies of that hand's gripper fingers (the pads' and the finger meshes')."""
    out = {int(u.m.geom_bodyid[g]) for g in u.w.arms[side].pads}
    for b in range(u.m.nbody):
        name = u.m.body(b).name
        if name.startswith(side + "_g_") and "finger" in name:
            out.add(b)
    return out


def body_points(u, side, names):
    """(world point, its body) for the named bodies of one robot."""
    out = []
    for n in names:
        b = u.m.body("%s_%s" % (side, n)).id
        out.append((u.d.xpos[b].copy(), {b}))
    return out


def tray_points():
    z = S.TABLE_Z + S.TRAY_RIM
    out = []
    for hx, hy in ((S.TRAY_HALF[0], S.TRAY_HALF[1]), (S.TRAY_HALF[0] + 0.008, S.TRAY_HALF[1] + 0.008)):
        for sx in (-1, 1):
            for sy in (-1, 1):
                out.append(np.array([S.TRAY_XY[0] + sx * hx, S.TRAY_XY[1] + sy * hy, z]))
    return out


def pixel_jacobian(K, T_file, X, extra=None):
    """d pixel / d (six error components), at the truth: the true camera is T_file @ inv(err)."""
    J = np.zeros((2, 6))
    base = np.zeros(6)
    h = 1e-6
    for k in range(6):
        e = base.copy()
        e[k] = h
        pa, _ = project(K, T_file @ np.linalg.inv(err_matrix(e)), X)
        e[k] = -h
        pb, _ = project(K, T_file @ np.linalg.inv(err_matrix(e)), X)
        J[:, k] = (pa - pb) / (2 * h)
    return J


def fixed_camera(u, cam, poses):
    """Features, J_f, and the work points' spread for a fixed camera."""
    K = u.K(cam)
    T_true = u.true_pose(cam)
    feats = []
    tray_body = {u.m.body("tray").id}
    seg = u.seg(cam)
    for X in tray_points():
        if u.visible(cam, X, tray_body, seg):
            feats.append(X)
    for side in ("l", "r"):
        for X, bodies in body_points(u, side, BASE_BODIES):
            if u.visible(cam, X, bodies, seg):
                feats.append(X)
    group = "tray" if cam == "tray" else "table"
    sides = ["r"] + (["l"] if poses == 12 else [])
    for side in sides:
        for P in POSES[group]:
            tgt = P if side == "r" else (P[0], -P[1], P[2])
            u.drive(side, tgt)
            seg = u.seg(cam)
            pts = body_points(u, side, FEATURE_BODIES) + [(X, finger_bodies(u, side)) for X in pad_points(u, side)]
            for X, bodies in pts:
                if u.visible(cam, X, bodies, seg):
                    feats.append(X)
            u.drive(side, (0.35, 0.28 if side == "l" else -0.28, 1.05), steps=80)
    # the camera as the agent knows it: T_file; the true camera: T_file @ inv(err), err = the unit's error
    T_file = T_true @ u.env.calib[cam]
    Jf = np.vstack([pixel_jacobian(K, T_file, X) for X in feats]) if feats else np.zeros((0, 6))
    out = {"features": len(feats)}
    if len(feats) < 4 or np.linalg.matrix_rank(Jf) < 6:
        out.update(rank=int(np.linalg.matrix_rank(Jf)) if len(feats) else 0, worst_mm=None)
        return out
    cov = SIGMA_PX ** 2 * np.linalg.inv(Jf.T @ Jf)
    worst = 0.0
    n = 0
    w, h, _f = S.camera_size(cam)
    for X in work_points(cam):
        px, depth = project(K, T_true, X)
        if depth <= 0 or not (0 <= px[0] < w and 0 <= px[1] < h):
            continue
        Jp = np.zeros((2, 6))
        hh = 1e-6
        for k in range(6):
            e = np.zeros(6)
            e[k] = hh
            a = backproject(K, T_file @ np.linalg.inv(err_matrix(e)), px, X[2])
            e[k] = -hh
            b = backproject(K, T_file @ np.linalg.inv(err_matrix(e)), px, X[2])
            Jp[:, k] = (a[:2] - b[:2]) / (2 * hh)
        lam = float(np.linalg.eigvalsh(Jp @ cov @ Jp.T).max())
        worst = max(worst, 2 * math.sqrt(max(lam, 0.0)) * 1e3)
        n += 1
    out.update(rank=6, work_points=n, worst_mm=round(worst, 3))
    return out


def work_points(cam):
    z0 = S.TABLE_Z
    pts = []
    if cam == "tray":
        for x in np.linspace(S.TRAY_XY[0] - 0.06, S.TRAY_XY[0] + 0.06, 4):
            for y in np.linspace(S.TRAY_XY[1] - 0.045, S.TRAY_XY[1] + 0.045, 4):
                for z in (z0 + 0.005, z0 + 0.03, z0 + 0.05):
                    pts.append(np.array([x, y, z]))
        return pts
    for x in (0.50, 0.55, 0.60):
        for y in np.linspace(-0.19, 0.19, 5):
            for z in (z0, z0 + 0.08, z0 + 0.16):
                pts.append(np.array([x, y, z]))
    for x in (0.34, 0.42):
        for y in np.linspace(-0.25, 0.25, 5):
            for z in (z0, z0 + 0.08):
                pts.append(np.array([x, y, z]))
    if cam == "overhead":
        for x in np.linspace(S.TRAY_XY[0] - 0.06, S.TRAY_XY[0] + 0.06, 3):
            for y in np.linspace(S.TRAY_XY[1] - 0.045, S.TRAY_XY[1] + 0.045, 3):
                pts.append(np.array([x, y, z0 + 0.01]))
    return pts


def wrist_camera(u, side, poses):
    """The hand-eye error from the three lids (each lid's position three unknowns) seen from hand poses over a lid at
    three yaws, the tray rim's corners when in view and the hand's own fingers; the spread of a point 0.1 m in front
    of the camera."""
    cam = "wrist_" + side
    K = u.K(cam)
    j = int(np.argmin([abs(u.w.jar_pos(k)[1] - (0.17 if side == "l" else -0.17)) for k in range(3)]))
    lids = [u.w.lid_pos(k) + np.array([0.0, 0.0, S.LID_H / 2]) for k in range(3)]   # the lids' top centres
    nl = len(lids)
    rows, n_lid, n_known = [], 0, 0
    views = WRIST_VIEWS if poses == 6 else WRIST_VIEWS + [(x * 1.5, -y * 1.5, z + 0.02, -yaw)
                                                          for x, y, z, yaw in WRIST_VIEWS]
    tray_body = {u.m.body("tray").id}
    for dx, dy, dz, yaw in views:
        u.drive(side, lids[j] + np.array([dx, dy, dz]), yaw=yaw, steps=160)
        T_true = u.true_pose(cam)
        T_file = T_true @ u.env.calib[cam]
        seg = u.seg(cam)
        pts = [(lids[k], {u.w.lid[k]}, k) for k in range(nl)]
        pts += [(X, tray_body, None) for X in tray_points()]
        pts += [(X, finger_bodies(u, side), None) for X in pad_points(u, side)]
        for X, bodies, k in pts:
            if not u.visible(cam, X, bodies, seg):
                continue
            J = np.zeros((2, 6 + 3 * nl))
            J[:, :6] = pixel_jacobian(K, T_file, X)
            if k is not None:
                hh = 1e-6
                for c in range(3):
                    e = np.zeros(3)
                    e[c] = hh
                    pa, _ = project(K, T_true, X + e)
                    pb, _ = project(K, T_true, X - e)
                    J[:, 6 + 3 * k + c] = (pa - pb) / (2 * hh)
                n_lid += 1
            else:
                n_known += 1
            rows.append(J)
    out = {"lid_views": n_lid, "known_features": n_known}
    if not rows:
        out.update(worst_mm=None, rank=0)
        return out
    Jf = np.vstack(rows)
    # a lid seen in fewer than two views adds as many unknowns as equations or more: its rows and columns are left out
    for k in range(nl):
        cols = slice(6 + 3 * k, 9 + 3 * k)
        mine = np.any(Jf[:, cols] != 0, axis=1)
        if mine.sum() < 2:
            Jf = Jf[~mine]
    seen = [c for c in range(Jf.shape[1]) if np.any(Jf[:, c] != 0)]   # a lid never seen is no unknown
    Jf = Jf[:, seen]
    rank = int(np.linalg.matrix_rank(Jf))
    if rank < len(seen):
        out.update(worst_mm=None, rank=rank)
        return out
    cov = (SIGMA_PX ** 2 * np.linalg.inv(Jf.T @ Jf))[:6, :6]
    T_true = u.true_pose(cam)
    T_file = T_true @ u.env.calib[cam]
    X = T_true[:3, 3] + T_true[:3, :3] @ np.array([0.0, 0.0, 0.10])            # 0.1 m in front of the camera
    px, _ = project(K, T_true, X)
    Jp = np.zeros((2, 6))
    hh = 1e-6
    for c in range(6):
        e = np.zeros(6)
        e[c] = hh
        a = backproject(K, T_file @ np.linalg.inv(err_matrix(e)), px, X[2])
        e[c] = -hh
        b = backproject(K, T_file @ np.linalg.inv(err_matrix(e)), px, X[2])
        Jp[:, c] = (a[:2] - b[:2]) / (2 * hh)
    lam = float(np.linalg.eigvalsh(Jp @ cov @ Jp.T).max())
    out.update(rank=rank, worst_mm=round(2 * math.sqrt(max(lam, 0.0)) * 1e3, 3))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--poses", type=int, default=6, choices=(6, 12))
    ap.add_argument("--units", default="")
    a = ap.parse_args()
    units = dict(json.load(open(os.path.join(TESTS, "units.json")))["units"])
    units.update(json.load(open(os.path.join(TASK, "environment", "commission_service", "bench.json")))["units"])
    names = [x for x in a.units.split(",") if x] or sorted(units)
    res = {}
    ok = True
    for uid in names:
        row = {}
        for cam in ("overhead", "front", "tray"):
            u = Unit(uid, units[uid])
            row[cam] = fixed_camera(u, cam, a.poses)
            row[cam]["line_mm"] = LINE_MM[cam]
            row[cam]["met"] = row[cam]["worst_mm"] is not None and row[cam]["worst_mm"] <= LINE_MM[cam]
            ok &= row[cam]["met"]
        for side in ("l", "r"):
            u = Unit(uid, units[uid])
            cam = "wrist_" + side
            row[cam] = wrist_camera(u, side, a.poses)
            row[cam]["line_mm"] = LINE_MM[cam]
            row[cam]["met"] = row[cam]["worst_mm"] is not None and row[cam]["worst_mm"] <= LINE_MM[cam]
            ok &= row[cam]["met"]
        res[uid] = row
        print(uid, json.dumps({c: (v["worst_mm"], v.get("features", v.get("lid_views"))) for c, v in row.items()}),
              flush=True)
    by_cam = {cam: max((r[cam]["worst_mm"] if r[cam]["worst_mm"] is not None else float("inf")) for r in res.values())
              for cam in LINE_MM}
    met = {cam: all(r[cam]["met"] for r in res.values()) for cam in LINE_MM}
    with open(a.out, "w") as f:
        json.dump({"poses": a.poses, "sigma_px": SIGMA_PX, "line_mm": LINE_MM, "worst_mm_by_camera": by_cam,
                   "met_by_camera": met, "all_met": ok, "units": res}, f, indent=1)
    print(json.dumps({"worst_mm_by_camera": by_cam, "met_by_camera": met, "all_met": ok}))


if __name__ == "__main__":
    main()
