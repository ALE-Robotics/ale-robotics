#!/usr/bin/env python3
"""Observability of the graded quantities under the sensor layer, per hidden state with its own robot unit. A
maintainers' review step, run as root in the verifier image; it reads the simulator's truth through segmentation
renders and writes numbers only (no image, no pose) to a JSON record.

    /opt/venv/bin/python3 -s -B observability.py --out OBSERVABILITY.json [--states h06,h07] [--tests-dir DIR]

Per state, at the restored failure state with the state's sensor unit installed (the cameras where the unit has them):
  O1  the object covers at least 40 pixels in at least one camera at t = 0; else after the scripted hand-back of the
      selection rule (12 steps gripper open, then up to 60 steps moving the hand 0.12 m up and 0.15 m back toward the
      base), counted again;
  O2  a wrist-camera view of the object from 0.30 m (the wrist camera's intrinsics and the sensor layer's depth), from
      straight above or, where that view is blocked, from 30 or 45 degrees toward the robot's base: at least 30
      object pixels with a reading in each of 10 frames, and the mean of their readings within 3 mm of the mean true
      depth of the same pixels; one of the three views suffices;
  O3  the pan (PickPlaceCounterToStove) covers at least 150 pixels, or the coffee machine (CoffeeSetupMug) at least
      400, in one agent camera at t = 0;
  O4  (CoffeeSetupMug, a record without a line) the horizontal distance from the machine's receptacle site to the
      centroid of the machine's lowest visible horizontal surface (its drip tray), seen by the two agent cameras at
      t = 0, by the wrist camera from 0.40 m above it (where the dispenser head hides the tray, this view finds the
      machine's top instead: read it with the reported height), and by the wrist camera from the front (0.35 m from
      the site toward the robot's base and 0.20 m above it, looking at the site).
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
AGENT_CAMS = ("robot0_agentview_left", "robot0_agentview_right")
O1_PIX, O2_PIX, O2_MM, O3_PAN, O3_MACHINE = 40, 30, 3.0, 150, 400


def subtree(m, root):
    out = set()
    for b in range(m.nbody):
        a = b
        while True:
            if a == root:
                out.add(b)
                break
            if a == 0:
                break
            a = int(m.body_parentid[a])
    return out


def geoms_of(m, bodies):
    return {g for g in range(m.ngeom) if int(m.geom_bodyid[g]) in bodies}


def render_seg(K, kitchen, cam, np):
    """(geom id image, true depth in metres) of camera `cam`, rows flipped as the wire's images."""
    import mujoco
    sim = kitchen.raw.sim
    seg, depth = sim.render(camera_name=cam, width=K.IMG_SIZE, height=K.IMG_SIZE, depth=True, segmentation=True)
    seg = seg[::-1]
    gid = np.where(seg[..., 0] == int(mujoco.mjtObj.mjOBJ_GEOM), seg[..., 1], -1)
    near, far = kitchen.depth_range()
    d = depth[::-1].astype(np.float64)
    return gid, near / (1.0 - d * (1.0 - near / far))


def count(gid, geoms, np):
    return int(np.isin(gid, list(geoms)).sum()) if geoms else 0


def aabb_center(m, d, geoms, np):
    pts = []
    for g in geoms:
        c = np.asarray(m.geom_aabb[g][:3], float)
        pts.append(np.asarray(d.geom_xpos[g], float) + np.asarray(d.geom_xmat[g], float).reshape(3, 3) @ c)
    return np.mean(pts, axis=0)


def place_camera(kitchen, cam, eye, target, up_hint, np):
    """Move camera `cam` (review only) so that it sits at `eye` and looks at `target`."""
    import mujoco
    m, d = kitchen.raw.sim.model._model, kitchen.raw.sim.data._data
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, cam)
    back = np.asarray(eye, float) - np.asarray(target, float)
    z = back / np.linalg.norm(back)                    # MuJoCo cameras look along -z
    up = np.asarray(up_hint, float)
    y = up - z * float(up @ z)
    if np.linalg.norm(y) < 1e-6:
        y = np.array([1.0, 0.0, 0.0]) - z * z[0]
    y /= np.linalg.norm(y)
    x = np.cross(y, z)
    rot_w = np.stack([x, y, z], axis=1)
    b = int(m.cam_bodyid[cid])
    rb = np.asarray(d.xmat[b], float).reshape(3, 3)
    pb = np.asarray(d.xpos[b], float)
    local_r = rb.T @ rot_w
    local_p = rb.T @ (np.asarray(eye, float) - pb)
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, local_r.reshape(-1))
    m.cam_pos[cid] = local_p
    m.cam_quat[cid] = q
    mujoco.mj_camlight(m, d)


def camera_world(kitchen, cam, np):
    import mujoco
    m, d = kitchen.raw.sim.model._model, kitchen.raw.sim.data._data
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, cam)
    return np.asarray(d.cam_xpos[cid], float), np.asarray(d.cam_xmat[cid], float).reshape(3, 3)


def back_project(K, kitchen, cam, depth, mask, np):
    """World points of the masked pixels (true depth; the true pose of the rendering camera)."""
    f = K.camera_intrinsics(kitchen.raw, cam)
    fx, fy, cx, cy = f[0][0], f[1][1], f[0][2], f[1][2]
    v, u = np.nonzero(mask)
    z = depth[v, u]
    pts_cv = np.stack([(u - cx) * z / fx, (v - cy) * z / fy, z], axis=1)
    pos, rot = camera_world(kitchen, cam, np)
    pts_mj = pts_cv * np.array([1.0, -1.0, -1.0])
    return pos + pts_mj @ rot.T


def surface_normals_up(K, kitchen, cam, depth, np):
    """Per pixel: the z component of the surface normal from neighbouring pixels (true depth)."""
    f = K.camera_intrinsics(kitchen.raw, cam)
    fx, fy, cx, cy = f[0][0], f[1][1], f[0][2], f[1][2]
    h, w = depth.shape
    v, u = np.mgrid[0:h, 0:w]
    pts = np.stack([(u - cx) * depth / fx, (v - cy) * depth / fy, depth], axis=-1) * np.array([1.0, -1.0, -1.0])
    pos, rot = camera_world(kitchen, cam, np)
    world = pts @ rot.T
    du = np.zeros_like(world)
    dv = np.zeros_like(world)
    du[:, 1:-1] = world[:, 2:] - world[:, :-2]
    dv[1:-1, :] = world[2:, :] - world[:-2, :]
    n = np.cross(du, dv)
    norm = np.linalg.norm(n, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        nz = np.abs(n[..., 2]) / norm
    return np.nan_to_num(nz)


def tray_centroid(K, kitchen, cams, machine, np):
    pts = []
    for cam in cams:
        gid, depth = render_seg(K, kitchen, cam, np)
        mask = np.isin(gid, list(machine)) & (surface_normals_up(K, kitchen, cam, depth, np) > 0.95)
        mask[0, :] = mask[-1, :] = mask[:, 0] = mask[:, -1] = False
        if mask.any():
            pts.append(back_project(K, kitchen, cam, depth, mask, np))
    if not pts:
        return None
    pts = np.concatenate(pts)
    zmin = float(np.percentile(pts[:, 2], 2))
    band = pts[pts[:, 2] <= zmin + 0.02]
    return {"centroid_xy": band[:, :2].mean(axis=0), "z": float(np.median(band[:, 2])), "points": int(len(band))}


def hand_back(kitchen, np):
    """The selection rule's scripted retract: 12 steps gripper open, then up to 60 steps toward 0.12 m up and 0.15 m
    back (base frame), gripper unchanged (open)."""
    a = np.zeros(12)
    a[6], a[11] = -1.0, -1.0
    for _ in range(12):
        kitchen.step(a)
    start = np.asarray(kitchen.obs["robot0_base_to_eef_pos"], float)
    goal = start + np.array([-0.15, 0.0, 0.12])
    for _ in range(60):
        err = goal - np.asarray(kitchen.obs["robot0_base_to_eef_pos"], float)
        if np.linalg.norm(err) < 0.01:
            break
        b = a.copy()
        b[0:3] = np.clip(err / 0.05 * 2.0, -1.0, 1.0)
        kitchen.step(b)


def one_state(K, st, hidden, np, exact=False):
    import mujoco
    real = sys.stdout
    sys.stdout = open(os.devnull, "w")
    try:
        prefix = np.load(os.path.join(hidden, st["prefix"]))["action"]
        kitchen = K.Kitchen(st["task"], int(st["seed"]), st["split"], prefix=prefix,
                            sensor_seed=None if exact else int(st["sensor_seed"]))
        ref = np.load(os.path.join(hidden, st["qpos"]))
        kitchen.set_integration_state(ref["integration"])
        kitchen.start_sensors()
    finally:
        sys.stdout = real
    raw = kitchen.raw
    m, d = raw.sim.model._model, raw.sim.data._data
    # the unit's depth model; with --exact the cameras stay where they are drawn (review: is a finding the layer's?)
    layer = kitchen.sensors or K.SensorLayer(int(st["sensor_seed"]), {c: K.camera_intrinsics(raw, c)[0][0]
                                                                     for c in K.CAMERA_KEYS})
    obj = geoms_of(m, subtree(m, int(raw.obj_body_id["obj"])))
    res = {"id": st["id"], "task": st["task"], "obj_geoms": len(obj), "cameras": "drawn" if exact else "installed"}
    # O3 target pixels and O4 at t = 0 (before anything moves)
    target = set()
    if st["task"] == "PickPlaceCounterToStove":
        key = "container" if "container" in raw.obj_body_id else next(k for k in raw.obj_body_id if k != "obj")
        target = geoms_of(m, subtree(m, int(raw.obj_body_id[key])))
        res["target"] = "pan ({})".format(key)
    elif st["task"] == "CoffeeSetupMug":
        name = next(n for n, role in st["roles"].items() if role == "target")
        fx = raw.fixtures[name]
        prefix_name = fx.naming_prefix
        bodies = {b for b in range(m.nbody) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "").startswith(prefix_name)}
        target = geoms_of(m, bodies)
        res["target"] = "coffee machine"
    counts0 = {}
    for cam in K.CAMERA_KEYS:
        gid, _depth = render_seg(K, kitchen, cam, np)
        counts0[cam] = {"object": count(gid, obj, np), "target": count(gid, target, np)}
    res["t0_pixels"] = counts0
    if target:
        best = max(counts0[c]["target"] for c in AGENT_CAMS)
        need = O3_PAN if st["task"] == "PickPlaceCounterToStove" else O3_MACHINE
        res["O3"] = {"pixels_best_agent_camera": best, "need": need, "pass": best >= need}
    if st["task"] == "CoffeeSetupMug":
        sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, fx.naming_prefix + "receptacle_place_site")
        site = np.asarray(d.site_xpos[sid], float)
        o4 = {}
        tc = tray_centroid(K, kitchen, AGENT_CAMS, target, np)
        if tc is not None:
            o4["agent_cameras"] = {"site_to_tray_centroid_xy_m": float(np.linalg.norm(tc["centroid_xy"] - site[:2])),
                                   "site_height_above_tray_m": float(site[2] - tc["z"]), "tray_points": tc["points"]}
        wrist = K.WRIST_CAMERA
        saved = (np.array(m.cam_pos), np.array(m.cam_quat))
        z_guess = tc["z"] if tc is not None else site[2]
        place_camera(kitchen, wrist, [site[0], site[1], z_guess + 0.40], [site[0], site[1], z_guess],
                     np.asarray(kitchen.obs["robot0_base_pos"], float) - site, np)
        tw = tray_centroid(K, kitchen, (wrist,), target, np)
        m.cam_pos[:], m.cam_quat[:] = saved
        mujoco.mj_camlight(m, d)
        if tw is not None:
            o4["wrist_from_0.40m"] = {"site_to_tray_centroid_xy_m": float(np.linalg.norm(tw["centroid_xy"] - site[:2])),
                                      "site_height_above_tray_m": float(site[2] - tw["z"]), "tray_points": tw["points"]}
        front = np.asarray(kitchen.obs["robot0_base_pos"], float)[:2] - site[:2]
        front = front / (np.linalg.norm(front) or 1.0)
        place_camera(kitchen, wrist, [site[0] + 0.35 * front[0], site[1] + 0.35 * front[1], site[2] + 0.20], site,
                     [0.0, 0.0, 1.0], np)
        tf = tray_centroid(K, kitchen, (wrist,), target, np)
        m.cam_pos[:], m.cam_quat[:] = saved
        mujoco.mj_camlight(m, d)
        if tf is not None:
            o4["wrist_front"] = {"site_to_tray_centroid_xy_m": float(np.linalg.norm(tf["centroid_xy"] - site[:2])),
                                 "site_height_above_tray_m": float(site[2] - tf["z"]), "tray_points": tf["points"]}
        res["O4"] = o4
    # O2: wrist views of the object from 0.30 m
    centre = aabb_center(m, d, obj, np)
    base = np.asarray(kitchen.obs["robot0_base_pos"], float)
    toward = base[:2] - centre[:2]
    toward = toward / (np.linalg.norm(toward) or 1.0)
    wrist = K.WRIST_CAMERA
    saved = (np.array(m.cam_pos), np.array(m.cam_quat))
    views = []
    for tilt in (0.0, 30.0, 45.0):
        t = math.radians(tilt)
        direction = np.array([toward[0] * math.sin(t), toward[1] * math.sin(t), math.cos(t)])
        eye = centre + 0.30 * direction
        place_camera(kitchen, wrist, eye, centre, [toward[0], toward[1], 0.0], np)
        gid, depth = render_seg(K, kitchen, wrist, np)
        mask = np.isin(gid, list(obj))
        per_frame, errs = [], []
        for frame in range(10):
            mm = layer.depth(depth, wrist, 100000 + frame)
            ok = mask & (mm > 0)
            per_frame.append(int(ok.sum()))
            if ok.any():
                errs.append(abs(float(mm[ok].mean()) - float(depth[ok].mean() * 1000.0)))
        good = min(per_frame) >= O2_PIX and errs and max(errs) <= O2_MM
        views.append({"tilt_deg": tilt, "object_pixels": int(mask.sum()), "min_read_pixels": min(per_frame),
                      "max_mean_error_mm": max(errs) if errs else None, "pass": bool(good)})
        if good:
            break
    m.cam_pos[:], m.cam_quat[:] = saved
    mujoco.mj_camlight(m, d)
    res["O2"] = {"views": views, "pass": any(v["pass"] for v in views)}
    # O1 (last: the hand-back moves the robot)
    best0 = max(c["object"] for c in counts0.values())
    o1 = {"pixels_t0_best_camera": best0, "pass_t0": best0 >= O1_PIX}
    if best0 < O1_PIX:
        hand_back(kitchen, np)
        after = {}
        for cam in K.CAMERA_KEYS:
            gid, _depth = render_seg(K, kitchen, cam, np)
            after[cam] = count(gid, obj, np)
        o1["pixels_after_hand_back"] = after
        o1["pass_after_hand_back"] = max(after.values()) >= O1_PIX
    o1["pass"] = o1["pass_t0"] or o1.get("pass_after_hand_back", False)
    res["O1"] = o1
    res["pass"] = all(res[k]["pass"] for k in ("O1", "O2", "O3") if k in res)
    kitchen.close()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--states", default="")
    ap.add_argument("--tests-dir", default=TESTS)
    ap.add_argument("--seeds", default=None, help="json {state id: sensor seed} for states.json without seeds (review)")
    ap.add_argument("--exact", action="store_true", help="cameras as drawn (no mount offsets): is a finding the layer's?")
    a = ap.parse_args()
    import numpy as np
    sys.path.insert(0, a.tests_dir)
    import kitchen_sim as K
    hidden = os.path.join(a.tests_dir, "hidden")
    spec = json.load(open(os.path.join(hidden, "states.json")))
    extra = json.load(open(a.seeds))["seeds"] if a.seeds else {}
    wanted = set(a.states.split(",")) if a.states else None
    out = {"rule": {"O1_pixels": O1_PIX, "O2_pixels": O2_PIX, "O2_mm": O2_MM, "O3_pan": O3_PAN, "O3_machine": O3_MACHINE},
           "states": []}
    for st in spec["states"]:
        if wanted and st["id"] not in wanted:
            continue
        st = dict(st)
        if "sensor_seed" not in st:
            st["sensor_seed"] = int(extra[st["id"]])
        try:
            res = one_state(K, st, hidden, np, exact=a.exact)
        except Exception as exc:  # noqa: BLE001
            import traceback
            res = {"id": st["id"], "task": st["task"], "error": traceback.format_exc()[-1500:], "pass": False}
        out["states"].append(res)
        print(json.dumps({k: res.get(k) for k in ("id", "task", "pass")}), flush=True)
        with open(a.out, "w") as f:
            json.dump(out, f, indent=1, default=float)
    out["all_pass"] = all(s["pass"] for s in out["states"])
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, default=float)


if __name__ == "__main__":
    main()
