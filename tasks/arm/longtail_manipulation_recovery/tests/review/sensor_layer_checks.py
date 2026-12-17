#!/usr/bin/env python3
"""Checks of the robot's sensor layer (kitchen_sim.SensorLayer) against the numbers the instruction states. A
maintainers' build step, run in the verifier image (numpy, mujoco); it writes numbers only, no image.

    /opt/venv/bin/python3 -s -B sensor_layer_checks.py --out checks.json                       # synthetic checks only
    /opt/venv/bin/python3 -s -B sensor_layer_checks.py --out checks.json --state <hidden id> [--main-tests DIR]

Synthetic (no kitchen): a plane at any tilt has no outline pixel at 0.3, 1 and 3 m; a depth step of twice the pixel's
footprint is an outline, one of half the footprint is not; a 20-degree crease is not; depth noise is 0.5 % of the
distance (within 5 % of that); 1 % of the pixels have no reading (within 0.2 points); about half of the outline pixels
have none; the range rule; colour noise of 2 levels and wrist noise of 0.3 N / 0.03 N m; the unit draws (camera
mounts, base offset, odometry scale) stay inside their tolerances over 1,000 seeds and fill them; same seed, same
bytes; a frame's bytes do not depend on what was asked for before.

With --state (a kitchen of the hidden set, each in its own process): the layer touches no physics (the physical state
after the prefix replay and over 60 steps of base and arm motion is identical with and without a seed); the pose of
each camera on file relative to the reported base is the same for every seed and equals the drawn mount; the base
estimate stays inside the documented bounds; and, with --main-tests, the wire without a seed is byte for byte that of
the kitchen_sim.py in DIR (the version before the layer).
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)


def load_ks(tests_dir, name="kitchen_sim"):
    spec = importlib.util.spec_from_file_location(name, os.path.join(tests_dir, "kitchen_sim.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def plane_depth(np, f, size, dist, normal):
    """Depth along the optical axis of a plane through (0, 0, dist) with the given normal, pinhole camera f, size."""
    c = (size - 1) / 2.0
    v, u = np.mgrid[0:size, 0:size].astype(np.float64)
    rays = np.stack([(u - c) / f, (v - c) / f, np.ones_like(u)], axis=-1)
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    t = (n[2] * dist) / (rays @ n)
    return t.astype(np.float32)                       # the renderer delivers float32 metres


def synthetic(K, np):
    out = {}
    fails = []
    size = K.IMG_SIZE
    focal = {"agent": 0.0, "wrist": 0.0}
    # focal lengths from the cameras' fovy as robosuite computes them: f = (size / 2) / tan(fovy / 2)
    focal["wrist"] = (size / 2.0) / math.tan(math.radians(75.0) / 2.0)
    focal["agent"] = (size / 2.0) / math.tan(math.radians(60.0) / 2.0)
    # 1. planes at any tilt: no outline
    worst = 0
    for f in focal.values():
        for dist in (0.3, 1.0, 3.0):
            for tilt in (0, 15, 30, 45):
                for axis in ((1, 0), (0, 1), (1, 1)):
                    a = math.radians(tilt)
                    n = np.array([axis[0] * math.sin(a), axis[1] * math.sin(a), -math.cos(a)]) * -1.0
                    n[2] = abs(n[2])
                    d = plane_depth(np, f, size, dist, n)
                    if not np.all(d > 0):
                        continue
                    worst = max(worst, int(K.depth_outline(d, f).sum()))
    out["plane_outline_pixels_max"] = worst
    if worst:
        fails.append("a plane has outline pixels")
    # 2. steps of 2x and 0.5x the footprint
    step_rows = {}
    for label, f in focal.items():
        for dist in (0.3, 1.0, 3.0):
            for k in (2.0, 0.5):
                d = np.full((size, size), dist, np.float64)
                d[:, size // 2:] = dist + k * dist / f
                o = K.depth_outline(d.astype(np.float32), f)
                hit = bool(o[1:-1, size // 2 - 1:size // 2 + 1].all())
                none = not o.any()
                step_rows["{}_{}m_{}x".format(label, dist, k)] = int(o.sum())
                if k == 2.0 and not hit:
                    fails.append("a step of twice the footprint is not an outline ({}, {} m)".format(label, dist))
                if k == 0.5 and not none:
                    fails.append("a step of half the footprint is an outline ({}, {} m)".format(label, dist))
    out["step_outline_pixels"] = step_rows
    # 3. a 20-degree crease seen face-on: no outline; a 90-degree one (for information)
    crease = {}
    for label, f in focal.items():
        for dist in (0.3, 1.0, 3.0):
            for angle in (20.0, 90.0):
                h = math.radians(angle / 2.0)
                left = plane_depth(np, f, size, dist, [math.sin(h), 0.0, math.cos(h)])
                right = plane_depth(np, f, size, dist, [-math.sin(h), 0.0, math.cos(h)])
                d = np.where(np.arange(size)[None, :] < size // 2, left, right).astype(np.float32)
                if not np.all(d > 0):
                    continue
                crease["{}_{}m_{}deg".format(label, dist, int(angle))] = int(K.depth_outline(d, f).sum())
                if angle == 20.0 and K.depth_outline(d, f).any():
                    fails.append("a 20-degree crease is an outline ({}, {} m)".format(label, dist))
    out["crease_outline_pixels"] = crease
    # 4-6. noise, dropout, range (a fronto-parallel plane; many frames)
    unit = K.SensorLayer(12345, {c: (focal["wrist"] if c == K.WRIST_CAMERA else focal["agent"]) for c in K.CAMERA_KEYS})
    cam = "robot0_agentview_left"
    rel, missing, total = [], 0, 0
    for t in range(20):
        d = np.full((size, size), 1.0, np.float32)
        mm = unit.depth(d, cam, t)
        ok = mm > 0
        missing += int((~ok).sum())
        total += mm.size
        rel.append(mm[ok].astype(np.float64) / 1000.0 - 1.0)
    rel = np.concatenate(rel)
    out["depth_noise_rel_sigma"] = float(rel.std())
    out["depth_noise_rel_mean"] = float(rel.mean())
    out["depth_missing_fraction"] = missing / total
    if not 0.005 * 0.95 <= rel.std() <= 0.005 * 1.05:
        fails.append("depth noise is not 0.5 % within 5 %")
    if abs(rel.mean()) > 2e-4:
        fails.append("depth noise is biased")
    if not 0.008 <= missing / total <= 0.012:
        fails.append("the missing fraction is not 1 % within 0.2 points")
    # outline dropout: a step image; the outline pixels without a reading
    d = np.full((size, size), 1.0, np.float32)
    d[:, size // 2:] = 1.5
    o = K.depth_outline(d, unit.focal_px[cam])
    gone = []
    for t in range(40):
        mm = unit.depth(d, cam, t)
        gone.append(float((mm[o] == 0).mean()))
    out["outline_missing_fraction"] = float(np.mean(gone))
    if not 0.45 <= np.mean(gone) <= 0.56:
        fails.append("outline pixels are not missing about half of the time")
    ranges = {}
    for c, (near, far) in K.DEPTH_RANGE_M.items():
        for dist, want in ((near * 0.95, False), (near * 1.05, True), (far * 0.97, True), (far * 1.05, False)):
            mm = unit.depth(np.full((size, size), dist, np.float32), c, 0)
            frac = float((mm > 0).mean())
            ranges["{}_{:.3f}m".format(c, dist)] = frac
            if (frac > 0.9) != want:
                fails.append("range rule broken for {} at {:.3f} m".format(c, dist))
    out["range_read_fraction"] = ranges
    # colour and wrist noise
    grey = np.full((size, size, 3), 128, np.uint8)
    col = np.concatenate([unit.colour(grey, cam, t).astype(np.float64).ravel() - 128.0 for t in range(5)])
    out["colour_sigma_levels"] = float(col.std())
    if not 1.9 <= col.std() <= 2.1:
        fails.append("colour noise is not 2 levels")
    ft = np.array([unit.wrench([0.0] * 6, t) for t in range(4000)])
    out["wrist_sigma"] = [float(x) for x in ft.std(axis=0)]
    if not (np.all(np.abs(ft.std(axis=0)[:3] / 0.3 - 1) < 0.05) and np.all(np.abs(ft.std(axis=0)[3:] / 0.03 - 1) < 0.05)):
        fails.append("wrist noise is not 0.3 N / 0.03 N m")
    # 7. unit draws over 1,000 seeds
    shifts = {c: [] for c in K.CAMERA_KEYS}
    turns = {c: [] for c in K.CAMERA_KEYS}
    base, odo = [], []
    rng = np.random.default_rng(7)
    for seed in rng.integers(0, 2 ** 63, 1000, dtype=np.int64):
        u = K.SensorLayer(int(seed) * 2 + 1, unit.focal_px)
        for c in K.CAMERA_KEYS:
            shifts[c].append(u.mount[c][0])
            turns[c].append(u.mount[c][1])
        base.append(u.base_offset)
        odo.append(u.odometry_scale)
    draws = {}
    for c in K.CAMERA_KEYS:
        tol_m, tol_r = K.MOUNT_TOL[c]
        s_ = np.abs(np.array(shifts[c]))
        r_ = np.abs(np.array(turns[c]))
        draws[c] = {"shift_max_m": float(s_.max()), "turn_max_deg": math.degrees(float(r_.max())),
                    "shift_tol_m": tol_m, "turn_tol_deg": math.degrees(tol_r)}
        if s_.max() > tol_m or r_.max() > tol_r or s_.max() < 0.98 * tol_m or r_.max() < 0.98 * tol_r:
            fails.append("mount draws of {} do not fill their tolerance".format(c))
    b = np.abs(np.array(base))
    o_ = np.abs(np.array(odo))
    draws["base_offset_max"] = [float(b[:, 0].max()), float(b[:, 1].max()), math.degrees(float(b[:, 2].max()))]
    draws["odometry_scale_max"] = [float(x) for x in o_.max(axis=0)]
    if (b[:, :2].max() > K.BASE_OFFSET_XY_M or b[:, 2].max() > K.BASE_OFFSET_YAW_RAD or o_.max() > K.ODOMETRY_SCALE
            or b[:, :2].max() < 0.98 * K.BASE_OFFSET_XY_M or o_.max() < 0.98 * K.ODOMETRY_SCALE):
        fails.append("base or odometry draws outside or not filling their tolerance")
    out["unit_draws_1000_seeds"] = draws
    # 8-9. same seed same bytes; frames independent of earlier requests
    d = np.full((size, size), 0.8, np.float32)
    a1 = unit.depth(d, cam, 5).tobytes()
    unit.depth(d, "robot0_agentview_right", 5)
    unit.colour(grey, cam, 4)
    a2 = unit.depth(d, cam, 5).tobytes()
    twin = K.SensorLayer(12345, unit.focal_px)
    a3 = twin.depth(d, cam, 5).tobytes()
    other = K.SensorLayer(12346, unit.focal_px).depth(d, cam, 5).tobytes()
    out["same_seed_same_bytes"] = a1 == a3
    out["independent_of_earlier_requests"] = a1 == a2
    out["other_seed_other_bytes"] = a1 != other
    if not (a1 == a2 == a3 and a1 != other):
        fails.append("streams are not fixed by (seed, kind, step, camera)")
    return out, fails


# ------------------------------------------------------------------------------------------------ with a kitchen
def _hidden_state(tests_dir, sid):
    hidden = os.path.join(tests_dir, "hidden")
    spec = json.load(open(os.path.join(hidden, "states.json")))
    st = next(s for s in spec["states"] if s["id"] == sid)
    return hidden, st


def _actions(np, n):
    """A fixed action list with base, torso and arm motion (exercises the odometry), gripper open."""
    rng = np.random.default_rng(2026)
    acts = []
    for t in range(n):
        a = np.zeros(12)
        a[0:3] = rng.uniform(-0.3, 0.3, 3)
        a[6] = -1.0
        a[7:10] = [0.6, 0.3, 0.4] if t < n // 2 else [-0.5, 0.2, -0.3]
        a[11] = 1.0
        acts.append(a)
    return acts


def child(args):
    """One kitchen in this process: prints one JSON line with digests and (for the seeded run) wire facts."""
    import numpy as np
    K = load_ks(args.tests_dir if args.mode != "main" else args.main_tests)
    hidden, st = _hidden_state(args.tests_dir, args.state)
    real = sys.stdout
    sys.stdout = open(os.devnull, "w")
    prefix = np.load(os.path.join(hidden, st["prefix"]))["action"]
    kw = {} if args.mode != "seeded" else {"sensor_seed": int(args.seed)}
    k = K.Kitchen(st["task"], int(st["seed"]), st["split"], prefix=prefix, **kw)
    ref = np.load(os.path.join(hidden, st["qpos"]))
    err = float(np.max(np.abs(np.asarray(k.raw.sim.data.qpos, float) - ref["qpos"])))
    k.set_integration_state(ref["integration"])
    if hasattr(k, "start_sensors"):
        k.start_sensors()
    wire = hashlib.sha256()
    digests = []
    est_err = []
    first = K.wire_observation(k, 0, 15)
    wire.update(json.dumps(first, sort_keys=True).encode())
    for t, a in enumerate(_actions(np, 60), start=1):
        k.step(a)
        obs = K.wire_observation(k, t, 15 if t % 20 == 0 else (1 if t % 7 == 0 else 0))
        wire.update(json.dumps(obs, sort_keys=True).encode())
        digests.append(k.physical_digest()[0])
        if args.mode == "seeded":
            bx, by, byaw = K._planar_base(k.obs)
            ex, ey, eyaw = k.sensors.estimate
            est_err.append([ex - bx, ey - by, math.degrees(math.atan2(math.sin(eyaw - byaw), math.cos(eyaw - byaw)))])
    res = {"mode": args.mode, "prefix_max_err": err, "physical": hashlib.sha256("".join(digests).encode()).hexdigest(),
           "wire": wire.hexdigest()}
    if args.mode == "seeded":
        e = np.array(est_err)
        res["base_estimate_error_max"] = [float(np.abs(e[:, 0]).max()), float(np.abs(e[:, 1]).max()),
                                          float(np.abs(e[:, 2]).max())]
        res["depth_zero_fraction_t0"] = {}
        for c in K.CAMERA_KEYS:
            dm = first["images"][c]["depth_mm"]
            arr = np.frombuffer(__import__("base64").b64decode(dm["b64"]), np.uint16)
            res["depth_zero_fraction_t0"][c] = float((arr == 0).mean())
        res["pose_relations"] = pose_relations(K, k, np)
    k.close()
    print(json.dumps(res), file=real, flush=True)


def pose_relations(K, k, np):
    """For 50 more units on this kitchen (the model's camera mounts edited in place and put back; review only): the
    reported pose of each camera relative to the reported base, against the drawn camera relative to the true base."""
    import mujoco
    m, d = k.raw.sim.model._model, k.raw.sim.data._data
    obs = k.obs
    inst_pos, inst_quat = np.array(m.cam_pos), np.array(m.cam_quat)
    drawn_pos, drawn_quat = inst_pos.copy(), inst_quat.copy()
    for c in K.CAMERA_KEYS:                       # this kitchen's own unit is installed: local drawn = installed * D^-1
        cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, c)
        rot = np.zeros(9)
        mujoco.mju_quat2Mat(rot, inst_quat[cid])
        local = K._pose(rot.reshape(3, 3), inst_pos[cid]) @ k.sensors._mount_inv[c]
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, local[:3, :3].reshape(-1))
        drawn_pos[cid], drawn_quat[cid] = local[:3, 3], q
    m.cam_pos[:], m.cam_quat[:] = drawn_pos, drawn_quat
    mujoco.mj_camlight(m, d)
    base_true = K._pose(K._quat_xyzw_to_mat(obs["robot0_base_quat"]), np.asarray(obs["robot0_base_pos"], float))
    drawn = {c: np.asarray(K.camera_pose_world(k.raw, c), float) for c in K.CAMERA_KEYS}
    want = {c: np.linalg.inv(base_true) @ drawn[c] for c in K.CAMERA_KEYS}
    worst, moved = 0.0, []
    for seed in range(1, 51):
        m.cam_pos[:], m.cam_quat[:] = drawn_pos, drawn_quat
        u = K.SensorLayer(seed * 7919 + 13, k.sensors.focal_px)
        u.install(k.raw)
        mujoco.mj_camlight(m, d)
        u.start(obs)
        corr = u.correction(obs)
        pos, rv = u.base_report(obs)
        base_rep = K._pose(K._rotvec_to_mat(rv), np.asarray(pos, float))
        for c in K.CAMERA_KEYS:
            rep = np.asarray(u.camera_pose_report(k.raw, obs, c, corr), float)
            worst = max(worst, float(np.abs(np.linalg.inv(base_rep) @ rep - want[c]).max()))
            inst = np.asarray(K.camera_pose_world(k.raw, c), float)
            moved.append(float(np.linalg.norm(inst[:3, 3] - drawn[c][:3, 3])))
    m.cam_pos[:], m.cam_quat[:] = inst_pos, inst_quat
    mujoco.mj_camlight(m, d)
    return {"seeds": 50, "reported_cam_rel_reported_base_max_dev": worst,
            "installed_minus_drawn_position_m_min_max": [min(moved), max(moved)]}


def with_kitchen(args, np):
    fails = []
    runs = {}
    modes = ["exact", "seeded"] + (["main"] if args.main_tests else [])
    for mode in modes:
        cmd = [sys.executable, "-s", "-B", os.path.abspath(__file__), "--child", mode, "--state", args.state,
               "--tests-dir", args.tests_dir, "--seed", str(args.seed)]
        if args.main_tests:
            cmd += ["--main-tests", args.main_tests]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
        if r.returncode or not lines:
            fails.append("{} run failed: {}".format(mode, r.stderr[-600:]))
            continue
        runs[mode] = json.loads(lines[-1])
    if "exact" in runs and "seeded" in runs:
        if runs["exact"]["physical"] != runs["seeded"]["physical"]:
            fails.append("the sensor layer changed the physics")
        for mode in runs:
            if runs[mode]["prefix_max_err"] != 0.0:
                fails.append("{}: prefix error {}".format(mode, runs[mode]["prefix_max_err"]))
        pr = runs["seeded"].get("pose_relations", {})
        # the wire's base rotation vector is float32 (as without the layer), so the relation holds to about 1e-7
        if pr.get("reported_cam_rel_reported_base_max_dev", 1.0) > 1e-6:
            fails.append("the reported camera pose relative to the reported base depends on the unit")
        e = runs["seeded"].get("base_estimate_error_max", [1, 1, 99])
        if e[0] > 0.0501 + 0.02 or e[1] > 0.0501 + 0.02 or e[2] > 2.01 + 1.0:
            fails.append("the base estimate left its bounds")
    if "main" in runs and "exact" in runs:
        if runs["main"]["wire"] != runs["exact"]["wire"]:
            fails.append("the wire without a seed is not the earlier version's")
        if runs["main"]["physical"] != runs["exact"]["physical"]:
            fails.append("the physics differs from the earlier version")
    return {"state": args.state, "runs": runs}, fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--state", default=None)
    ap.add_argument("--tests-dir", default=TESTS)
    ap.add_argument("--main-tests", default=None)
    ap.add_argument("--seed", type=int, default=0x5EED5EED5EED5EED)
    ap.add_argument("--child", default=None)
    args = ap.parse_args()
    if args.child:
        args.mode = args.child
        return child(args)
    import numpy as np
    K = load_ks(args.tests_dir)
    report, fails = synthetic(K, np)
    if args.state:
        kreport, kfails = with_kitchen(args, np)
        report["kitchen"] = kreport
        fails += kfails
    report["failures"] = fails
    report["pass"] = not fails
    text = json.dumps(report, indent=1, sort_keys=True)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
    print(text)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
